"""The seven agents accept an optional `role_family` (Phase 9, task 3, step 3; tasks 9 and 11).

What is pinned here:
  - With no family, an unknown one or `general`, each agent runs the chain it always
    had (`agent.chain`), with the same input as before.
  - With a known family, the agent runs a different chain whose prompt carries the
    family's hint in front of the inputs, and `agent.chain` is not used.
  - The family chain is built once per family and reused.
  - The ATS agent now sends certifications, and sends the JD's responsibilities and
    qualifications only when the JD lists no required skills.
"""

import json

import pytest
from langchain_core.runnables import RunnableLambda

from app.agents.candidate.ats_agent import ATSAgent
from app.agents.candidate.resume_parser import ResumeParserAgent
from app.agents.candidate.roadmap_agent import RoadmapAgent
from app.agents.candidate.skill_gap_agent import SkillGapAgent
from app.agents.recruiter.jd_analyzer import JDAnalyzerAgent
from app.agents.recruiter.question_agent import QuestionGenerationAgent
from app.agents.recruiter.recommendation_agent import HiringRecommendationAgent
from app.rag.retriever import SearchResult
from app.registry import list_families
from tests.unit.agents._fakes import FakeChain, FakeMsg

_FAMILIES = list_families()
NON_TECH = next(f for f in _FAMILIES if f.track == "non_technical")
TECH = next(f for f in _FAMILIES if f.track == "technical")


class _NoMatches:
    """A retriever that finds nothing, so the roadmap agent never reaches ChromaDB."""

    def search(self, query, collection, **options):
        return SearchResult(collection=collection, candidates=0, below_cutoff=0)


def _roadmap_agent() -> RoadmapAgent:
    agent = RoadmapAgent()
    agent.retriever = _NoMatches()
    return agent


# Each case: how to build the agent and how to call it with a family (or none).
CASES = {
    "resume": (
        ResumeParserAgent,
        lambda a, **kw: a.parse("Some resume text", **kw),
    ),
    "ats": (
        ATSAgent,
        lambda a, **kw: a.analyze({"skills": ["x"]}, {"title": "t"}, **kw),
    ),
    "skill_gap": (
        SkillGapAgent,
        lambda a, **kw: a.analyze(["Excel"], ["Budgeting"], **kw),
    ),
    "roadmap": (
        _roadmap_agent,
        lambda a, **kw: a.generate(["Budgeting"], "Accountant", **kw),
    ),
    "jd": (
        JDAnalyzerAgent,
        lambda a, **kw: a.analyze("Some job description", **kw),
    ),
    "question": (
        QuestionGenerationAgent,
        lambda a, **kw: a.generate({"title": "t"}, {"skills": ["x"]}, ["g"], **kw),
    ),
    "recommendation": (
        HiringRecommendationAgent,
        lambda a, **kw: a.recommend(
            {"skills": ["x"]}, {"match_score": 60.0}, 7.0, jd_data={"title": "t"}, **kw
        ),
    ),
}


def _capture_llm(agent) -> list[str]:
    """Replace the agent's model with one that records the prompt text it is given."""
    seen: list[str] = []

    def fake(prompt_value):
        seen.append(prompt_value.to_string())
        return FakeMsg("{}")

    agent.llm = RunnableLambda(fake)
    return seen


@pytest.fixture(params=sorted(CASES))
def case(request):
    factory, call = CASES[request.param]
    return factory(), call


class TestWithoutFamily:
    @pytest.mark.parametrize("family", [None, "", "general", "no-such-family"])
    @pytest.mark.asyncio
    async def test_uses_the_original_chain(self, case, family):
        agent, call = case
        fake = FakeChain(response=FakeMsg("{}"))
        agent.chain = fake
        seen = _capture_llm(agent)

        await call(agent, role_family=family)

        assert len(fake.calls) == 1
        assert seen == []  # the family chain (and its model) was never built

    @pytest.mark.asyncio
    async def test_default_is_no_family(self, case):
        agent, call = case
        fake = FakeChain(response=FakeMsg("{}"))
        agent.chain = fake

        await call(agent)

        assert len(fake.calls) == 1


class TestWithFamily:
    @pytest.mark.asyncio
    async def test_runs_a_different_chain_with_the_hint(self, case):
        agent, call = case
        fake = FakeChain(response=FakeMsg("{}"))
        agent.chain = fake
        seen = _capture_llm(agent)

        await call(agent, role_family=NON_TECH.id)

        assert fake.calls == []  # the original chain was not used
        assert len(seen) == 1
        text = seen[0]
        assert "## Role context" in text
        assert NON_TECH.label in text
        # The hint comes before the inputs.
        assert text.index("## Role context") < text.index(agent._HINT_BEFORE.strip())

    @pytest.mark.asyncio
    async def test_hint_follows_the_family(self, case):
        agent, call = case
        seen = _capture_llm(agent)

        await call(agent, role_family=TECH.id)
        await call(agent, role_family=NON_TECH.id)

        assert TECH.label in seen[0] and NON_TECH.label not in seen[0]
        assert NON_TECH.label in seen[1] and TECH.label not in seen[1]

    def test_chain_is_built_once_per_family(self, case):
        agent, _ = case
        first = agent._chain_for(NON_TECH.id)
        assert agent._chain_for(NON_TECH.id) is first
        assert agent._chain_for(TECH.id) is not first
        assert agent._chain_for(None) is agent.chain

    def test_chains_are_not_shared_between_agents(self):
        a, b = ATSAgent(), ATSAgent()
        assert a._chain_for(NON_TECH.id) is not b._chain_for(NON_TECH.id)

    @pytest.mark.asyncio
    async def test_empty_input_never_reaches_a_chain(self):
        agent = ResumeParserAgent()
        seen = _capture_llm(agent)
        result = await agent.parse("   ", role_family=NON_TECH.id)
        assert result["_parse_error"] is True
        assert seen == []

    @pytest.mark.asyncio
    async def test_skill_gap_empty_jd_result_is_unchanged(self):
        # Decision D5: this result is not changed by this task.
        agent = SkillGapAgent()
        seen = _capture_llm(agent)
        result = await agent.analyze(["Excel"], [], role_family=NON_TECH.id)
        assert result["gap_percentage"] == 0.0
        assert result["notes"] == "No required skills specified in the JD."
        assert seen == []


# ── ATS input ─────────────────────────────────────────────────────────


def _sent(fake: FakeChain) -> tuple[dict, dict]:
    call = fake.calls[0]
    return json.loads(call["resume"]), json.loads(call["job_description"])


@pytest.fixture
def ats():
    agent = ATSAgent()
    agent.chain = FakeChain(response=FakeMsg('{"ats_score": 50}'))
    return agent


class TestAtsSendsCertifications:
    @pytest.mark.asyncio
    async def test_certifications_are_sent(self, ats):
        resume = {"skills": ["Wound care"], "certifications": ["RN licence", "BLS"]}
        await ats.analyze(resume, {"title": "Staff Nurse"})
        sent_resume, _ = _sent(ats.chain)
        assert sent_resume["certifications"] == ["RN licence", "BLS"]

    @pytest.mark.asyncio
    async def test_missing_certifications_become_an_empty_list(self, ats):
        await ats.analyze({"skills": ["Python"]}, {"title": "Engineer"})
        sent_resume, _ = _sent(ats.chain)
        assert sent_resume["certifications"] == []

    @pytest.mark.parametrize("bad", [None, "RN", {"a": 1}, 5])
    @pytest.mark.asyncio
    async def test_non_list_certifications_are_dropped(self, ats, bad):
        await ats.analyze({"skills": ["x"], "certifications": bad}, {"title": "t"})
        sent_resume, _ = _sent(ats.chain)
        assert sent_resume["certifications"] == []

    @pytest.mark.asyncio
    async def test_only_strings_are_kept_and_the_list_is_capped(self, ats):
        certs = [" AWS SAA ", "", None, 3, {"n": "x"}] + [
            f"Cert {i}" for i in range(20)
        ]
        await ats.analyze({"skills": ["x"], "certifications": certs}, {"title": "t"})
        sent_resume, _ = _sent(ats.chain)
        assert sent_resume["certifications"][0] == "AWS SAA"
        assert len(sent_resume["certifications"]) == 10
        assert all(isinstance(c, str) and c for c in sent_resume["certifications"])

    @pytest.mark.asyncio
    async def test_other_resume_fields_are_unchanged(self, ats):
        resume = {
            "skills": ["Python"],
            "experience_years": 3,
            "experience": [{"role": "Dev", "company": "Co", "highlights": ["a"]}],
            "education": [{"degree": "BSc"}],
            "projects": [{"name": "P", "tech_stack": ["Go"], "description": "dropped"}],
            "name": "Dropped Name",
            "email": "dropped@example.com",
        }
        await ats.analyze(resume, {"title": "t"})
        sent_resume, _ = _sent(ats.chain)
        assert set(sent_resume) == {
            "skills",
            "experience_years",
            "experience",
            "education",
            "certifications",
            "projects",
        }
        assert sent_resume["projects"] == [{"name": "P", "tech_stack": ["Go"]}]


class TestAtsSendsDutiesOnlyWhenNoRequiredSkills:
    JD_WITH_SKILLS = {
        "title": "Engineer",
        "skills_required": ["Python"],
        "responsibilities": ["Build APIs"],
        "qualifications": ["BSc"],
    }

    @pytest.mark.asyncio
    async def test_left_out_when_the_jd_has_required_skills(self, ats):
        await ats.analyze({"skills": ["x"]}, self.JD_WITH_SKILLS)
        _, sent_jd = _sent(ats.chain)
        assert "responsibilities" not in sent_jd
        assert "qualifications" not in sent_jd
        assert sent_jd["skills_required"] == ["Python"]

    @pytest.mark.parametrize("empty", [[], None])
    @pytest.mark.asyncio
    async def test_sent_when_required_skills_are_empty(self, ats, empty):
        jd = {
            "title": "Staff Nurse",
            "skills_required": empty,
            "responsibilities": ["Give medication", "Monitor patients"],
            "qualifications": ["RN licence"],
        }
        await ats.analyze({"skills": ["x"]}, jd)
        _, sent_jd = _sent(ats.chain)
        assert sent_jd["responsibilities"] == ["Give medication", "Monitor patients"]
        assert sent_jd["qualifications"] == ["RN licence"]
        assert sent_jd["skills_required"] == []

    @pytest.mark.asyncio
    async def test_sent_when_the_key_is_missing(self, ats):
        jd = {"title": "t", "responsibilities": ["Lead the team"]}
        await ats.analyze({"skills": ["x"]}, jd)
        _, sent_jd = _sent(ats.chain)
        assert sent_jd["responsibilities"] == ["Lead the team"]
        assert sent_jd["qualifications"] == []

    @pytest.mark.asyncio
    async def test_capped_and_cleaned(self, ats):
        jd = {
            "title": "t",
            "skills_required": [],
            "responsibilities": [f"Duty {i}" for i in range(20)],
            "qualifications": ["  Degree  ", "", None, 4, "Licence"],
        }
        await ats.analyze({"skills": ["x"]}, jd)
        _, sent_jd = _sent(ats.chain)
        assert len(sent_jd["responsibilities"]) == 6
        assert sent_jd["qualifications"] == ["Degree", "Licence"]

    @pytest.mark.asyncio
    async def test_non_list_values_become_empty_lists(self, ats):
        jd = {"title": "t", "skills_required": [], "responsibilities": "text"}
        await ats.analyze({"skills": ["x"]}, jd)
        _, sent_jd = _sent(ats.chain)
        assert sent_jd["responsibilities"] == []
