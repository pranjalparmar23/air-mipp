"""CandidateGraph counts a resume's certificates as skills (Phase 9, task 11, step 3, candidate side).

A JD for a nurse or an accountant asks for "RN licence", "BLS" or "CPA" as required skills,
and the resume lists them under `certifications`, not `skills`. Before this change the
skill-gap agent was told only about `skills`, so those requirements showed as missing, and
a resume with licences and no skills was called "no skills at all" without any model call.

What is pinned here:
  - `candidate_skills`: skills first and unchanged, then the certificates; a certificate
    that repeats a skill (any case or spacing) is left out; odd input never raises.
  - The three places that tell the skill-gap agent about the candidate use it: the graph
    node, `run_skill_gap` and `run_learning_plan`.
  - A resume with licences and no skills reaches the model (end to end, with the real
    skill-gap agent and a fake chain).

The agents are replaced by recorders or a fake chain, so there is no model, no database
and no ChromaDB.
"""

import pytest

from app.agents.candidate.skill_gap_agent import SkillGapAgent
from app.graphs.candidate_graph import CandidateGraph, candidate_skills
from tests.unit.agents._fakes import FakeChain, FakeMsg

JD = {"title": "Staff Nurse", "skills_required": ["RN licence", "BLS", "Triage"]}


class FakeSkillGap:
    def __init__(self):
        self.calls = []

    async def analyze(self, resume_skills, jd_skills, **kwargs):
        self.calls.append((resume_skills, jd_skills, kwargs))
        return {"missing_skills": ["Triage"], "priority_missing": ["Triage"]}


class FakeRoadmap:
    async def generate(self, skills, target_role, **kwargs):
        return {"weeks": []}


def make_graph() -> CandidateGraph:
    graph = CandidateGraph()
    graph.skill_gap = FakeSkillGap()
    graph.roadmap = FakeRoadmap()
    return graph


# ── the helper ───────────────────────────────────────────────────────────────


class TestCandidateSkills:
    def test_skills_come_first_then_certificates(self):
        resume = {
            "skills": ["Triage", "Patient care"],
            "certifications": ["Registered Nurse (RN) licence", "BLS"],
        }
        assert candidate_skills(resume) == [
            "Triage",
            "Patient care",
            "Registered Nurse (RN) licence",
            "BLS",
        ]

    def test_no_certificates_gives_the_skills_unchanged(self):
        skills = ["Triage", "Patient care"]
        assert candidate_skills({"skills": skills}) == skills
        assert candidate_skills({"skills": skills, "certifications": []}) == skills
        assert candidate_skills({"skills": skills, "certifications": None}) == skills

    def test_it_does_not_change_the_resume_it_was_given(self):
        resume = {"skills": ["Triage"], "certifications": ["BLS"]}
        candidate_skills(resume)
        assert resume == {"skills": ["Triage"], "certifications": ["BLS"]}

    def test_the_skills_list_in_the_result_is_a_copy(self):
        skills = ["Triage"]
        result = candidate_skills({"skills": skills, "certifications": ["BLS"]})
        result.append("x")
        assert skills == ["Triage"]

    def test_only_certificates_still_gives_a_list(self):
        assert candidate_skills({"certifications": ["BLS"]}) == ["BLS"]

    @pytest.mark.parametrize("certificate", ["bls", "BLS", "  Bls  ", "BLS\n"])
    def test_a_certificate_that_repeats_a_skill_is_left_out(self, certificate):
        resume = {"skills": ["BLS"], "certifications": [certificate]}
        assert candidate_skills(resume) == ["BLS"]

    def test_a_certificate_listed_twice_counts_once(self):
        resume = {"skills": [], "certifications": ["BLS", "bls", "BLS "]}
        assert candidate_skills(resume) == ["BLS"]

    def test_a_certificate_is_trimmed(self):
        assert candidate_skills({"certifications": ["  BLS  "]}) == ["BLS"]

    def test_the_skills_keep_their_own_content_and_order(self):
        # Not de-duplicated or trimmed here: the skill-gap agent does its own cleaning.
        resume = {"skills": ["B", " a ", "B", None, 5], "certifications": ["c"]}
        assert candidate_skills(resume) == ["B", " a ", "B", None, 5, "c"]

    @pytest.mark.parametrize(
        "certifications",
        [None, "BLS", 5, {"name": "BLS"}, ["", "   ", None, 5, ["BLS"], {"a": 1}]],
    )
    def test_odd_certifications_are_ignored(self, certifications):
        result = candidate_skills(
            {"skills": ["Triage"], "certifications": certifications}
        )
        assert result == ["Triage"]

    @pytest.mark.parametrize("skills", [None, "Triage", 5, {"a": 1}])
    def test_odd_skills_are_ignored_but_certificates_still_count(self, skills):
        result = candidate_skills({"skills": skills, "certifications": ["BLS"]})
        assert result == ["BLS"]

    @pytest.mark.parametrize("resume", [None, "text", 5, [], {}])
    def test_odd_resume_gives_an_empty_list(self, resume):
        assert candidate_skills(resume) == []

    def test_a_text_certificate_list_is_not_split_into_letters(self):
        assert candidate_skills({"certifications": "BLS"}) == []


# ── the three places that use it ────────────────────────────────────────────


RESUME = {
    "skills": ["Triage"],
    "certifications": ["Registered Nurse (RN) licence", "BLS"],
}
TOLD = ["Triage", "Registered Nurse (RN) licence", "BLS"]


class TestCallSites:
    @pytest.mark.asyncio
    async def test_run_skill_gap_tells_the_agent_about_the_certificates(self):
        graph = make_graph()

        await graph.run_skill_gap(resume_data=RESUME, jd_data=JD, user_id="u1")

        assert graph.skill_gap.calls[0][0] == TOLD
        assert graph.skill_gap.calls[0][1] == JD["skills_required"]

    @pytest.mark.asyncio
    async def test_run_learning_plan_tells_the_agent_about_the_certificates(self):
        graph = make_graph()

        await graph.run_learning_plan(resume_data=RESUME, jd_data=JD, user_id="u1")

        assert graph.skill_gap.calls[0][0] == TOLD

    @pytest.mark.asyncio
    async def test_the_graph_node_tells_the_agent_about_the_certificates(self):
        graph = make_graph()

        update = await graph._skill_gap_analysis({"resume_data": RESUME, "jd_data": JD})

        assert graph.skill_gap.calls[0][0] == TOLD
        assert update["skill_gap"] == ["Triage"]

    @pytest.mark.asyncio
    async def test_the_graph_node_copes_with_no_resume_or_jd(self):
        graph = make_graph()

        await graph._skill_gap_analysis({})

        assert graph.skill_gap.calls[0][:2] == ([], [])

    @pytest.mark.asyncio
    async def test_a_resume_without_certificates_is_unchanged(self):
        graph = make_graph()

        await graph.run_skill_gap(
            resume_data={"skills": ["Triage"]}, jd_data=JD, user_id="u1"
        )

        assert graph.skill_gap.calls[0][0] == ["Triage"]

    @pytest.mark.asyncio
    async def test_the_result_shape_is_unchanged(self):
        graph = make_graph()

        result = await graph.run_skill_gap(resume_data=RESUME, jd_data=JD, user_id="u1")

        assert set(result) == {"missing_skills", "matching_skills", "gap_percentage"}


# ── with the real skill-gap agent ───────────────────────────────────────────


class TestWithTheRealSkillGapAgent:
    @pytest.mark.asyncio
    async def test_licences_and_no_skills_reach_the_model(self):
        graph = CandidateGraph()
        graph.skill_gap = SkillGapAgent()
        fake = FakeChain(
            response=FakeMsg(
                '{"matching_skills": ["RN licence", "BLS"], '
                '"missing_skills": ["Triage"], "priority_missing": ["Triage"]}'
            )
        )
        graph.skill_gap.chain = fake

        result = await graph.run_skill_gap(
            resume_data={
                "skills": [],
                "certifications": ["Registered Nurse (RN) licence", "BLS"],
            },
            jd_data=JD,
            user_id="u1",
        )

        # Before the change this was answered in code ("no skills: everything missing")
        # and the model was never asked.
        assert len(fake.calls) == 1
        assert "Registered Nurse (RN) licence" in fake.calls[0]["candidate_skills"]
        assert result["matching_skills"] == ["RN licence", "BLS"]
        assert result["missing_skills"] == ["Triage"]
        assert result["gap_percentage"] == 33.3

    @pytest.mark.asyncio
    async def test_no_skills_and_no_certificates_is_still_everything_missing(self):
        graph = CandidateGraph()
        graph.skill_gap = SkillGapAgent()
        fake = FakeChain(response=FakeMsg("{}"))
        graph.skill_gap.chain = fake

        result = await graph.run_skill_gap(
            resume_data={"skills": [], "certifications": []}, jd_data=JD, user_id="u1"
        )

        assert fake.calls == []
        assert result["missing_skills"] == JD["skills_required"]
        assert result["gap_percentage"] == 100.0
