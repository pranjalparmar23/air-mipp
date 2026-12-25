"""CandidateGraph with a profile the candidate typed (Phase 9, task 10, step 2).

What is pinned here:
  - The ATS result says which basis it used: "declared" for a typed profile, "resume" for
    anything else (a parsed resume has no `source` key).
  - The skill gap and the learning plan read a declared profile exactly as they read a
    resume: they get its skills, and their results have the same shape as before.

The agents are replaced by recorders, so there is no model, no database and no ChromaDB.
"""

import pytest

from app.graphs.candidate_graph import CandidateGraph

DECLARED_PROFILE = {
    "skills": ["Triage", "Patient care"],
    "experience_years": 0.0,
    "source": "declared",
}
RESUME = {"skills": ["Triage", "Patient care"], "experience_years": 3}
JD = {"title": "Staff Nurse", "skills_required": ["Triage", "BLS", "Wound care"]}


class FakeATS:
    def __init__(self, result=None):
        self.result = result if result is not None else {"ats_score": 61}
        self.calls = []

    async def analyze(self, resume_data, jd_data, **kwargs):
        self.calls.append((resume_data, jd_data, kwargs))
        return self.result


class FakeSkillGap:
    def __init__(self):
        self.calls = []

    async def analyze(self, resume_skills, jd_skills, **kwargs):
        self.calls.append((resume_skills, jd_skills, kwargs))
        return {
            "missing_skills": ["BLS", "Wound care"],
            "matching_skills": ["Triage"],
            "gap_percentage": 66.7,
            "priority_missing": ["BLS"],
        }


class FakeRoadmap:
    def __init__(self):
        self.calls = []

    async def generate(self, skills, target_role, **kwargs):
        self.calls.append({"skills": skills, "target_role": target_role, **kwargs})
        return {
            "weeks": [{"week": 1, "topic": "BLS"}],
            "summary": "s",
            "total_hours": 6,
        }


@pytest.fixture
def graph(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    g = CandidateGraph()
    g.ats = FakeATS()
    g.skill_gap = FakeSkillGap()
    g.roadmap = FakeRoadmap()
    return g


async def ats(graph, resume):
    return await graph.run_ats_check(resume_data=resume, jd_data=JD, user_id="u1")


class TestTheAtsBasis:
    @pytest.mark.asyncio
    async def test_a_declared_profile(self, graph):
        assert (await ats(graph, DECLARED_PROFILE))["basis"] == "declared"

    @pytest.mark.asyncio
    async def test_a_resume(self, graph):
        assert (await ats(graph, RESUME))["basis"] == "resume"

    @pytest.mark.parametrize(
        "resume",
        [
            {"skills": ["A"], "source": "resume"},
            {"skills": ["A"], "source": "Declared"},
            {"skills": ["A"], "source": None},
            {"skills": ["A"], "source": ["declared"]},
            {},
        ],
    )
    @pytest.mark.asyncio
    async def test_anything_else_is_a_resume(self, graph, resume):
        assert (await ats(graph, resume))["basis"] == "resume"

    @pytest.mark.asyncio
    async def test_the_agent_gets_the_profile_and_the_jd_unchanged(self, graph):
        await ats(graph, DECLARED_PROFILE)

        ((resume, jd, kwargs),) = graph.ats.calls
        assert resume is DECLARED_PROFILE and jd is JD
        assert kwargs == {}

    @pytest.mark.asyncio
    async def test_the_other_fields_are_unchanged(self, graph):
        graph.ats = FakeATS(
            {
                "ats_score": 77,
                "matching_keywords": ["Triage"],
                "missing_keywords": ["BLS"],
                "formatting_issues": [],
                "recommendations": ["Get BLS"],
                "summary": "ok",
            }
        )

        result = await ats(graph, DECLARED_PROFILE)

        assert result == {
            "basis": "declared",
            "ats_score": 77,
            "matching_keywords": ["Triage"],
            "missing_keywords": ["BLS"],
            "formatting_issues": [],
            "recommendations": ["Get BLS"],
            "summary": "ok",
        }

    @pytest.mark.asyncio
    async def test_a_failed_analysis_still_has_a_basis(self, graph):
        graph.ats = FakeATS({"_parse_error": True})

        result = await ats(graph, DECLARED_PROFILE)

        assert result["basis"] == "declared"
        assert result["ats_score"] == 0


class TestTheSkillGapIsUnchanged:
    @pytest.mark.asyncio
    async def test_it_gets_the_typed_skills(self, graph):
        await graph.run_skill_gap(
            resume_data=DECLARED_PROFILE, jd_data=JD, user_id="u1"
        )

        ((resume_skills, jd_skills, _),) = graph.skill_gap.calls
        assert resume_skills == ["Triage", "Patient care"]
        assert jd_skills == ["Triage", "BLS", "Wound care"]

    @pytest.mark.asyncio
    async def test_the_answer_is_the_same_for_a_profile_and_a_resume(self, graph):
        declared = await graph.run_skill_gap(
            resume_data=DECLARED_PROFILE, jd_data=JD, user_id="u1"
        )
        resume = await graph.run_skill_gap(resume_data=RESUME, jd_data=JD, user_id="u1")

        assert declared == resume
        assert set(declared) == {"missing_skills", "matching_skills", "gap_percentage"}


class TestTheLearningPlanIsUnchanged:
    @pytest.mark.asyncio
    async def test_it_gets_the_typed_skills_and_teaches_the_gap(self, graph):
        result = await graph.run_learning_plan(
            resume_data=DECLARED_PROFILE, jd_data=JD, user_id="u1"
        )

        ((resume_skills, _, _),) = graph.skill_gap.calls
        assert resume_skills == ["Triage", "Patient care"]
        assert graph.roadmap.calls[0]["skills"] == ["BLS"]
        assert result["target_role"] == "Staff Nurse"
        assert result["role_family"] == "healthcare"

    @pytest.mark.asyncio
    async def test_the_answer_is_the_same_for_a_profile_and_a_resume(self, graph):
        declared = await graph.run_learning_plan(
            resume_data=DECLARED_PROFILE, jd_data=JD, user_id="u1"
        )
        resume = await graph.run_learning_plan(
            resume_data=RESUME, jd_data=JD, user_id="u1"
        )

        assert declared == resume
        assert "basis" not in declared  # only the ATS result has one

    @pytest.mark.asyncio
    async def test_the_settings_still_reach_the_roadmap(self, graph):
        await graph.run_learning_plan(
            resume_data=DECLARED_PROFILE,
            jd_data=JD,
            user_id="u1",
            hours_per_week=6,
            free_only=False,
        )

        call = graph.roadmap.calls[0]
        assert call["hours_per_week"] == 6 and call["free_only"] is False


class TestAProfileWithNoSkillsKey:
    @pytest.mark.asyncio
    async def test_the_gap_is_asked_with_an_empty_list(self, graph):
        await graph.run_skill_gap(
            resume_data={"source": "declared"}, jd_data=JD, user_id="u1"
        )

        assert graph.skill_gap.calls[0][0] == []
