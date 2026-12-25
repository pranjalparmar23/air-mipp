"""CandidateGraph.run_learning_plan (Phase 9, task 9, step 4).

What is pinned here:
  - The role family comes from the JD's title through the registry. A title that matches
    nothing gives `general`, and the roadmap agent is still told (it adds no hint then).
  - `hours_per_week` and `free_only` reach the roadmap agent unchanged.
  - The result carries the new fields: role_family, total_weeks (counted from the weeks),
    total_hours, hours_per_week, free_only. A plan that failed says 0 weeks.
  - The skills the plan teaches are still the gap's priority skills, or the first five
    missing ones.

The skill-gap and roadmap agents are replaced by recorders, so there is no model, no
database and no ChromaDB.
"""

import pytest

from app.graphs.candidate_graph import CandidateGraph
from app.registry import FALLBACK_FAMILY, list_families


class FakeSkillGap:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def analyze(self, resume_skills, jd_skills, **kwargs):
        self.calls.append((resume_skills, jd_skills, kwargs))
        return self.result


class FakeRoadmap:
    def __init__(self, plan=None):
        self.plan = plan if plan is not None else {}
        self.calls = []

    async def generate(self, skills, target_role, **kwargs):
        self.calls.append({"skills": skills, "target_role": target_role, **kwargs})
        return self.plan


def make_graph(gap=None, plan=None) -> CandidateGraph:
    graph = CandidateGraph()
    graph.skill_gap = FakeSkillGap(
        gap if gap is not None else {"priority_missing": ["Excel"]}
    )
    graph.roadmap = FakeRoadmap(plan)
    return graph


async def plan_for(graph, title="Staff Nurse", **options):
    return await graph.run_learning_plan(
        resume_data={"skills": ["Care"]},
        jd_data={"title": title, "skills_required": ["Excel"]},
        user_id="u1",
        **options,
    )


class TestRoleFamily:
    @pytest.mark.parametrize(
        "title, family",
        [
            ("Staff Nurse", "healthcare"),
            ("Senior Backend Engineer", "software-engineering"),
            ("Marketing Manager", "marketing"),
            ("Accountant", "finance"),
        ],
    )
    @pytest.mark.asyncio
    async def test_the_title_picks_the_family(self, title, family):
        graph = make_graph()

        result = await plan_for(graph, title=title)

        assert graph.roadmap.calls[0]["role_family"] == family
        assert result["role_family"] == family

    @pytest.mark.parametrize("title", ["", None, "Chief Happiness Wizard"])
    @pytest.mark.asyncio
    async def test_a_title_that_matches_nothing_is_general(self, title):
        graph = make_graph()

        result = await plan_for(graph, title=title)

        assert FALLBACK_FAMILY == "general"
        assert graph.roadmap.calls[0]["role_family"] == "general"
        assert result["role_family"] == "general"

    @pytest.mark.asyncio
    async def test_a_jd_with_no_title_key_is_general(self):
        graph = make_graph()

        result = await graph.run_learning_plan(resume_data={}, jd_data={}, user_id="u1")

        assert result["role_family"] == "general"
        assert result["target_role"] == "target role"

    @pytest.mark.asyncio
    async def test_every_family_id_is_one_the_roadmap_agent_accepts(self):
        """The id sent is a registry id, so the agent finds its hint."""
        from app.llm.prompts.family_hint import family_hint

        for family in list_families():
            graph = make_graph()
            await plan_for(graph, title=family.example_roles[0])
            sent = graph.roadmap.calls[0]["role_family"]
            assert sent == family.id or sent == "general"
            if sent != "general":
                assert family_hint(sent)


class TestSettingsReachTheAgent:
    @pytest.mark.asyncio
    async def test_the_defaults(self):
        graph = make_graph()

        await plan_for(graph)

        call = graph.roadmap.calls[0]
        assert call["hours_per_week"] is None
        assert call["free_only"] is True

    @pytest.mark.asyncio
    async def test_the_settings_are_passed_on(self):
        graph = make_graph()

        await plan_for(graph, hours_per_week=6, free_only=False)

        call = graph.roadmap.calls[0]
        assert call["hours_per_week"] == 6
        assert call["free_only"] is False

    @pytest.mark.asyncio
    async def test_the_target_role_is_the_jd_title(self):
        graph = make_graph()

        await plan_for(graph, title="Staff Nurse")

        assert graph.roadmap.calls[0]["target_role"] == "Staff Nurse"


class TestSkillsTaught:
    @pytest.mark.asyncio
    async def test_the_priority_skills_are_used(self):
        graph = make_graph(
            gap={"priority_missing": ["A", "B"], "missing_skills": ["A", "B", "C"]}
        )

        await plan_for(graph)

        assert graph.roadmap.calls[0]["skills"] == ["A", "B"]

    @pytest.mark.asyncio
    async def test_without_priority_skills_the_first_five_missing_are_used(self):
        missing = [f"S{n}" for n in range(8)]
        graph = make_graph(gap={"missing_skills": missing})

        await plan_for(graph)

        assert graph.roadmap.calls[0]["skills"] == missing[:5]

    @pytest.mark.asyncio
    async def test_the_gap_is_computed_from_the_resume_and_the_jd(self):
        graph = make_graph()

        await plan_for(graph)

        assert graph.skill_gap.calls == [(["Care"], ["Excel"], {})]


class TestResultShape:
    @pytest.mark.asyncio
    async def test_the_fields_come_from_the_plan(self):
        plan = {
            "weeks": [{"week": 1, "topic": "A"}, {"week": 2, "topic": "B"}],
            "total_weeks": 99,
            "total_hours": 14,
            "hours_per_week": 8,
            "free_only": False,
            "summary": "S",
            "sources": [{"title": "T"}],
            "notice": "N",
        }
        graph = make_graph(plan=plan)

        result = await plan_for(graph, hours_per_week=8, free_only=False)

        assert result == {
            "target_role": "Staff Nurse",
            "role_family": "healthcare",
            "total_weeks": 2,  # counted from the weeks, not taken from the plan
            "total_hours": 14,
            "hours_per_week": 8,
            "free_only": False,
            "weeks": plan["weeks"],
            "summary": "S",
            "sources": [{"title": "T"}],
            "notice": "N",
        }

    @pytest.mark.asyncio
    async def test_a_plan_that_failed_has_no_weeks_and_zero_hours(self):
        # What RoadmapAgent returns when the model call fails: total_weeks says 4, but
        # there are no weeks. The result must not repeat the 4.
        failed = {
            "total_weeks": 4,
            "weeks": [],
            "summary": "Roadmap unavailable — please try again",
            "_parse_error": True,
        }
        graph = make_graph(plan=failed)

        result = await plan_for(graph, hours_per_week=10)

        assert result["total_weeks"] == 0
        assert result["total_hours"] == 0
        assert result["weeks"] == []
        assert "_parse_error" not in result

    @pytest.mark.asyncio
    async def test_an_empty_plan_object_gets_safe_defaults(self):
        graph = make_graph(plan={})

        result = await plan_for(graph, hours_per_week=10, free_only=False)

        assert result["total_weeks"] == 0
        assert result["total_hours"] == 0
        assert result["hours_per_week"] is None
        assert result["free_only"] is False  # falls back to what was asked for
        assert result["sources"] == []
        assert result["notice"] is None
