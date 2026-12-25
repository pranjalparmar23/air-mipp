"""Tests for the weights of MatchingAgent (Phase 9, task 11, step 2).

`test_matching_agent.py` holds the original exact-value tests of the agent. This file
adds the tests for the weights: the defaults, a family's own weights, a missing signal
being dropped and the rest rescaled, and the weights carried in each result. The
embedding model is replaced with a fake, so no model is loaded.
"""

import pytest

from app.agents.recruiter.matching_agent import WEIGHTS, MatchingAgent
from app.registry import DEFAULT_MATCHING_WEIGHTS, matching_weights

pytestmark = pytest.mark.unit

NON_TECHNICAL = matching_weights("healthcare").as_dict()


class FakeEmbedder:
    """The JD gets [1, 0]. A resume whose text holds "CLOSE" gets [1, 0] (similarity
    100 after stretching), any other resume gets [0, 1] (similarity 0)."""

    @staticmethod
    def embed_batch(texts):
        return [[1.0, 0.0]] + [
            [1.0, 0.0] if "CLOSE" in text else [0.0, 1.0] for text in texts[1:]
        ]


class BrokenEmbedder:
    @staticmethod
    def embed_batch(texts):
        raise RuntimeError("no model")


@pytest.fixture
def agent():
    matcher = MatchingAgent()
    matcher.embedder = FakeEmbedder
    return matcher


@pytest.fixture
def agent_no_semantic():
    matcher = MatchingAgent()
    matcher.embedder = BrokenEmbedder
    return matcher


def jd(**extra):
    return {"title": "Role", "skills_required": ["A", "B"], **extra}


def resume(skills=("A", "B"), years=None, close=True, **extra):
    data = {
        "skills": list(skills),
        "summary": "CLOSE fit" if close else "far away",
        **extra,
    }
    if years is not None:
        data["experience_years"] = years
    return data


# ── the default weights ──────────────────────────────────────────────────────


class TestDefaultWeights:
    def test_the_constant_is_the_registry_default(self):
        assert WEIGHTS == DEFAULT_MATCHING_WEIGHTS.as_dict()
        assert WEIGHTS == {"skills": 0.5, "experience": 0.2, "semantic": 0.3}

    async def test_three_signals_are_combined_with_the_default_weights(self, agent):
        # skills 100, experience 0 (0 of 2 years), semantic 100
        result = await agent.compute_match(resume(years=0), jd(experience_years_min=2))

        assert result["skill_match"] == 100.0
        assert result["experience_match"] == 0.0
        assert result["semantic_match"] == 100.0
        assert result["match_score"] == 80.0  # 0.5*100 + 0.2*0 + 0.3*100
        assert result["weights"] == {"skills": 0.5, "experience": 0.2, "semantic": 0.3}

    async def test_no_family_and_a_technical_family_score_the_same(self, agent):
        base = await agent.compute_match(resume(years=0), jd(experience_years_min=2))
        technical = await agent.compute_match(
            resume(years=0), jd(experience_years_min=2), role_family="data"
        )
        assert technical == base

    @pytest.mark.parametrize("family", [None, "", "general", "astronaut"])
    async def test_no_known_family_means_default_weights(self, agent, family):
        result = await agent.compute_match(
            resume(years=0), jd(experience_years_min=2), role_family=family
        )
        assert result["weights"] == WEIGHTS
        assert result["match_score"] == 80.0


# ── the weights of a family ──────────────────────────────────────────────────


class TestFamilyWeights:
    async def test_a_non_technical_family_scores_with_its_own_weights(self, agent):
        result = await agent.compute_match(
            resume(years=0),
            jd(experience_years_min=2),
            role_family="healthcare",
        )

        assert result["match_score"] == 70.0  # 0.45*100 + 0.30*0 + 0.25*100
        assert result["weights"] == NON_TECHNICAL

    async def test_the_parts_of_the_score_do_not_change_with_the_family(self, agent):
        default = await agent.compute_match(resume(years=0), jd(experience_years_min=2))
        family = await agent.compute_match(
            resume(years=0), jd(experience_years_min=2), role_family="sales"
        )
        for key in ("skill_match", "experience_match", "semantic_match"):
            assert family[key] == default[key]
        assert family["matching_skills"] == default["matching_skills"]
        assert family["missing_skills"] == default["missing_skills"]

    async def test_experience_counts_for_more_in_a_non_technical_family(self, agent):
        # skills 0, experience 100, semantic 0
        candidate = resume(skills=(), years=5, close=False)
        job = jd(experience_years_min=5)

        default = await agent.compute_match(candidate, job)
        family = await agent.compute_match(candidate, job, role_family="education")

        assert default["match_score"] == 20.0  # 0.2 * 100
        assert family["match_score"] == 30.0  # 0.3 * 100

    async def test_skills_count_for_less_in_a_non_technical_family(self, agent):
        # skills 100, experience 0, semantic 0
        candidate = resume(years=0, close=False)
        job = jd(experience_years_min=5)

        default = await agent.compute_match(candidate, job)
        family = await agent.compute_match(candidate, job, role_family="support")

        assert default["match_score"] == 50.0
        assert family["match_score"] == 45.0

    async def test_a_missing_signal_is_dropped_and_the_family_weights_renormalised(
        self, agent_no_semantic
    ):
        result = await agent_no_semantic.compute_match(
            resume(skills=("A",), years=1),  # skills 50, experience 50 of 2 years
            jd(experience_years_min=2),
            role_family="healthcare",
        )

        assert result["semantic_available"] is False
        assert result["match_score"] == 50.0  # (0.45*50 + 0.30*50) / 0.75
        assert (
            result["weights"] == NON_TECHNICAL
        )  # the weights it was given, not rescaled

    async def test_renormalisation_changes_the_score_when_the_signals_differ(
        self, agent_no_semantic
    ):
        # skills 100, experience 0
        candidate = resume(years=0)
        job = jd(experience_years_min=2)

        default = await agent_no_semantic.compute_match(candidate, job)
        family = await agent_no_semantic.compute_match(
            candidate, job, role_family="healthcare"
        )

        assert default["match_score"] == 71.4  # (0.5*100) / 0.7
        assert family["match_score"] == 60.0  # (0.45*100) / 0.75

    async def test_one_signal_alone_is_its_own_score_whatever_the_weights(
        self, agent_no_semantic
    ):
        result = await agent_no_semantic.compute_match(
            resume(skills=("A",)), jd(), role_family="healthcare"
        )
        assert result["match_score"] == 50.0

    async def test_every_resume_in_a_batch_uses_the_same_weights(self, agent):
        results = await agent.compute_matches(
            [resume(years=0), resume(years=0, close=False)],
            jd(experience_years_min=2),
            role_family="healthcare",
        )

        assert [r["weights"] for r in results] == [NON_TECHNICAL, NON_TECHNICAL]
        assert [r["match_score"] for r in results] == [70.0, 45.0]

    async def test_results_in_a_batch_do_not_share_one_weights_dict(self, agent):
        results = await agent.compute_matches(
            [resume(), resume()], jd(), role_family="healthcare"
        )
        results[0]["weights"]["skills"] = 0.0

        assert results[1]["weights"]["skills"] == 0.45

    async def test_the_result_has_its_own_copy_of_the_weights(self, agent):
        result = await agent.compute_match(resume(), jd(), role_family="healthcare")
        result["weights"]["skills"] = 0.0

        assert matching_weights("healthcare").skills == 0.45
        again = await agent.compute_match(resume(), jd(), role_family="healthcare")
        assert again["weights"]["skills"] == 0.45


# ── the rest of the score, as it has always been ─────────────────────────────


class TestSkills:
    async def test_matching_ignores_case_aliases_plurals_and_brackets(self, agent):
        result = await agent.compute_match(
            resume(skills=("k8s", "Python (3.11)", "Dashboards")),
            jd(skills_required=["Kubernetes", "python", "Dashboard"]),
        )
        assert result["missing_skills"] == []
        assert result["skill_match"] == 100.0

    async def test_a_more_specific_skill_satisfies_a_general_one_not_the_reverse(
        self, agent
    ):
        specific = await agent.compute_match(
            resume(skills=("AWS Lambda",)), jd(skills_required=["AWS"])
        )
        general = await agent.compute_match(
            resume(skills=("AWS",)), jd(skills_required=["AWS Lambda"])
        )
        assert specific["missing_skills"] == []
        assert general["missing_skills"] == ["AWS Lambda"]

    async def test_project_tech_stacks_count_as_skills(self, agent):
        result = await agent.compute_match(
            resume(skills=(), projects=[{"tech_stack": ["Docker"]}]),
            jd(skills_required=["Docker"]),
        )
        assert result["matching_skills"] == ["Docker"]

    async def test_required_skills_are_most_of_the_score_preferred_the_rest(
        self, agent
    ):
        full_required_no_preferred = await agent.compute_match(
            resume(skills=("A",)),
            jd(skills_required=["A"], skills_preferred=["B"]),
        )
        assert full_required_no_preferred["skill_match"] == 80.0
        assert full_required_no_preferred["matching_preferred"] == []

    async def test_a_jd_with_no_skills_has_no_skill_signal(self, agent_no_semantic):
        result = await agent_no_semantic.compute_match(
            resume(years=4), {"title": "Role", "experience_years_min": 2}
        )
        assert result["skill_match"] is None
        assert result["match_score"] == 100.0  # only experience, capped at 100


class TestExperience:
    @pytest.mark.parametrize(
        "years, minimum, expected",
        [(1, 2, 50.0), (2, 2, 100.0), (10, 2, 100.0), (0, 2, 0.0)],
    )
    async def test_candidate_years_against_the_minimum(
        self, agent, years, minimum, expected
    ):
        result = await agent.compute_match(
            resume(years=years), jd(experience_years_min=minimum)
        )
        assert result["experience_match"] == expected

    @pytest.mark.parametrize("minimum", [None, 0, -1, "none"])
    async def test_no_usable_minimum_means_no_experience_signal(self, agent, minimum):
        result = await agent.compute_match(
            resume(years=3), jd(experience_years_min=minimum)
        )
        assert result["experience_match"] is None

    async def test_years_written_as_text_are_read(self, agent):
        result = await agent.compute_match(
            resume(years="3+ years"), jd(experience_years_min=6)
        )
        assert result["experience_match"] == 50.0


class TestNeverRaises:
    async def test_no_resumes_gives_no_results(self, agent):
        assert await agent.compute_matches([], jd()) == []
        assert await agent.compute_matches(None, jd()) == []

    async def test_junk_input_is_scored_as_empty(self, agent):
        results = await agent.compute_matches(["junk", None, 5], "not a dict")

        assert len(results) == 3
        assert all(r["match_score"] == 0.0 for r in results)
        assert all("Not enough information" in r["summary"] for r in results)

    async def test_an_empty_jd_has_nothing_to_measure(self, agent):
        result = await agent.compute_match(resume(), {}, role_family="healthcare")
        assert result["match_score"] == 0.0
        assert result["weights"] == NON_TECHNICAL

    async def test_the_order_of_the_results_follows_the_input(self, agent):
        results = await agent.compute_matches(
            [resume(skills=()), resume(skills=("A", "B")), resume(skills=("A",))],
            jd(),
        )
        assert [r["skill_match"] for r in results] == [0.0, 100.0, 50.0]
