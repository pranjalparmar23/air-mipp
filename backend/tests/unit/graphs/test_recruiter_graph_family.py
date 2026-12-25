"""The recruiter graph carries the JD's role family (Phase 9, task 11, steps 1 and 4).

The service, matcher and ranker are replaced with fakes; only the family wiring is tested.
Step 4 added: the weights in the ranking result, and the family reaching the question
agent and the recommendation agent.
"""

import pytest

from app.agents.recruiter.matching_agent import MatchingAgent
from app.database.schemas import CandidateRankingResponse
from app.graphs.recruiter_graph import RecruiterGraph
from app.registry import DEFAULT_MATCHING_WEIGHTS, list_families, matching_weights


class FakeService:
    def __init__(self, jd):
        self.jd = jd
        self.pool = []

    async def get_jd_data(self, jd_id, user_id):
        return self.jd

    async def load_candidate_pool(self):
        return self.pool

    async def load_candidate(self, candidate_id):
        return {"candidate_id": candidate_id, "resume_data": {}}


class FakeMatcher:
    def __init__(self):
        self.calls: list[tuple[str, str | None]] = []

    async def compute_matches(self, resumes, jd, *, role_family=None):
        self.calls.append(("many", role_family))
        return [{"match_score": 50.0} for _ in resumes]

    async def compute_match(self, resume, jd, *, role_family=None):
        self.calls.append(("one", role_family))
        return {"match_score": 50.0}


def make_graph(monkeypatch, jd):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    graph = RecruiterGraph()
    graph.service = FakeService(jd)
    graph.matcher = FakeMatcher()
    return graph


def jd_with(**extra):
    return {
        "jd_id": "j1",
        "title": "Staff Nurse",
        "parsed_data": {"skills_required": ["Triage"]},
        **extra,
    }


class TestRankingResult:
    async def test_the_family_of_the_jd_is_in_the_result(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="healthcare"))
        graph.service.pool = [{"candidate_id": "c1", "resume_data": {}}]

        result = await graph.run_full_pipeline("j1", "u1")

        assert result["role_family"] == "healthcare"
        assert result["total_candidates"] == 1

    async def test_it_is_there_when_nobody_is_in_the_pool(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="sales"))

        result = await graph.run_full_pipeline("j1", "u1")

        assert result["role_family"] == "sales"
        assert result["total_candidates"] == 0
        assert result["ranked_candidates"] == []

    @pytest.mark.parametrize("missing", [None, ""])
    async def test_no_family_from_the_service_is_general(self, monkeypatch, missing):
        graph = make_graph(monkeypatch, jd_with(role_family=missing))

        assert (await graph.run_full_pipeline("j1", "u1"))["role_family"] == "general"

    async def test_a_service_that_gives_no_family_key_is_general(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with())

        assert (await graph.run_full_pipeline("j1", "u1"))["role_family"] == "general"

    async def test_the_rest_of_the_result_is_unchanged(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="healthcare"))
        graph.service.pool = [{"candidate_id": "c1", "resume_data": {}, "name": "Asha"}]

        result = await graph.run_full_pipeline("j1", "u1", top_n=5)

        assert set(result) == {
            "jd_id",
            "jd_title",
            "role_family",
            "weights",
            "total_candidates",
            "ranked_candidates",
        }
        assert result["jd_title"] == "Staff Nurse"
        assert result["ranked_candidates"][0]["candidate_id"] == "c1"
        assert result["ranked_candidates"][0]["rank"] == 1


class TestFamilyReachesTheMatcher:
    async def test_ranking_scores_with_the_family_of_the_jd(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="healthcare"))
        graph.service.pool = [{"candidate_id": "c1", "resume_data": {}}]

        await graph.run_full_pipeline("j1", "u1")

        assert graph.matcher.calls == [("many", "healthcare")]

    async def test_one_candidate_is_scored_with_the_family_of_the_jd(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="sales"))

        jd, candidate, match = await graph._pair("j1", "c1", "u1")

        assert graph.matcher.calls == [("one", "sales")]
        assert jd["role_family"] == "sales"
        assert match == {"match_score": 50.0}

    async def test_a_jd_with_no_family_scores_with_none_or_general(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with())
        graph.service.pool = [{"candidate_id": "c1", "resume_data": {}}]

        await graph.run_full_pipeline("j1", "u1")

        assert graph.matcher.calls == [("many", "general")]


class TestWeightsInTheResult:
    DEFAULT = {"skills": 0.5, "experience": 0.2, "semantic": 0.3}
    NON_TECHNICAL = {"skills": 0.45, "experience": 0.3, "semantic": 0.25}

    @pytest.mark.parametrize(
        "family, expected",
        [
            ("healthcare", NON_TECHNICAL),
            ("sales", NON_TECHNICAL),
            ("software-engineering", DEFAULT),
            ("data", DEFAULT),
            ("general", DEFAULT),
        ],
    )
    async def test_the_weights_are_those_of_the_family(
        self, monkeypatch, family, expected
    ):
        graph = make_graph(monkeypatch, jd_with(role_family=family))

        result = await graph.run_full_pipeline("j1", "u1")

        assert result["weights"] == expected

    async def test_every_family_gives_the_weights_the_registry_gives(self, monkeypatch):
        for family in list_families():
            graph = make_graph(monkeypatch, jd_with(role_family=family.id))

            result = await graph.run_full_pipeline("j1", "u1")

            assert result["weights"] == matching_weights(family.id).as_dict()

    async def test_a_jd_with_no_family_gets_the_default_weights(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with())

        result = await graph.run_full_pipeline("j1", "u1")

        assert result["weights"] == DEFAULT_MATCHING_WEIGHTS.as_dict()

    async def test_an_unknown_family_gets_the_default_weights(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="no-such-family"))

        result = await graph.run_full_pipeline("j1", "u1")

        assert result["weights"] == DEFAULT_MATCHING_WEIGHTS.as_dict()

    async def test_they_are_there_when_nobody_is_in_the_pool(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="healthcare"))

        result = await graph.run_full_pipeline("j1", "u1")

        assert result["weights"] == self.NON_TECHNICAL
        assert result["total_candidates"] == 0

    async def test_the_result_can_be_given_back_as_the_response(self, monkeypatch):
        # An empty pool, because the fake matcher's rows are too bare for the schema;
        # the rows themselves are covered in test_recruiter_graph.py.
        graph = make_graph(monkeypatch, jd_with(role_family="healthcare"))

        result = await graph.run_full_pipeline("j1", "u1")
        response = CandidateRankingResponse(**result)

        assert response.role_family == "healthcare"
        assert response.weights is not None
        assert response.weights.model_dump() == self.NON_TECHNICAL

    async def test_changing_the_result_does_not_change_the_registry(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="healthcare"))

        result = await graph.run_full_pipeline("j1", "u1")
        result["weights"]["skills"] = 0.99

        assert matching_weights("healthcare").as_dict() == self.NON_TECHNICAL


class FakeEmbedder:
    def embed_batch(self, texts):
        return [[1.0, 0.0]] * len(texts)


class TestWeightsAgreeWithTheMatcher:
    @pytest.mark.parametrize(
        "family", ["healthcare", "software-engineering", "general"]
    )
    async def test_the_response_weights_are_the_ones_the_real_matcher_used(
        self, monkeypatch, family
    ):
        graph = make_graph(monkeypatch, jd_with(role_family=family))
        graph.matcher = MatchingAgent()
        graph.matcher.embedder = FakeEmbedder()

        result = await graph.run_full_pipeline("j1", "u1")
        _, _, match = await graph._pair("j1", "c1", "u1")

        assert match["weights"] == result["weights"]


class FakeQuestions:
    def __init__(self):
        self.calls: list[tuple] = []

    async def generate(self, jd, resume, gaps, **kwargs):
        self.calls.append((jd, resume, gaps, kwargs))
        return {"questions": [{"question": "Q?"}]}


class FakeRecommender:
    def __init__(self):
        self.calls: list[tuple] = []

    async def recommend(self, resume, match, interview, **kwargs):
        self.calls.append((resume, match, interview, kwargs))
        return {"recommendation": "CONSIDER"}


class TestFamilyReachesQuestionsAndRecommendation:
    async def test_questions_are_asked_with_the_family_of_the_jd(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="healthcare"))
        graph.question_gen = FakeQuestions()

        await graph.generate_questions("j1", "c1", "u1")

        assert graph.question_gen.calls[0][3] == {"role_family": "healthcare"}

    async def test_the_recommendation_is_asked_with_the_family_of_the_jd(
        self, monkeypatch
    ):
        graph = make_graph(monkeypatch, jd_with(role_family="sales"))
        graph.recommender = FakeRecommender()

        await graph.get_recommendation("j1", "c1", "u1")

        assert graph.recommender.calls[0][3]["role_family"] == "sales"

    async def test_the_jd_data_still_reaches_the_recommendation(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="sales"))
        graph.recommender = FakeRecommender()

        await graph.get_recommendation("j1", "c1", "u1")

        assert graph.recommender.calls[0][3]["jd_data"] == {
            "skills_required": ["Triage"]
        }

    async def test_a_jd_with_no_family_key_is_asked_with_none(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with())
        graph.question_gen = FakeQuestions()
        graph.recommender = FakeRecommender()

        await graph.generate_questions("j1", "c1", "u1")
        await graph.get_recommendation("j1", "c1", "u1")

        assert graph.question_gen.calls[0][3] == {"role_family": None}
        assert graph.recommender.calls[0][3]["role_family"] is None

    async def test_the_responses_keep_their_shape(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="healthcare"))
        graph.question_gen = FakeQuestions()
        graph.recommender = FakeRecommender()

        questions = await graph.generate_questions("j1", "c1", "u1")
        recommendation = await graph.get_recommendation("j1", "c1", "u1")

        assert set(questions) == {"jd_id", "candidate_id", "questions", "parse_error"}
        assert set(recommendation) == {"jd_id", "candidate_id", "recommendation"}
