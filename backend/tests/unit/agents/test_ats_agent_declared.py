"""ATSAgent with a profile the candidate typed (Phase 9, task 10, step 2).

A declared profile has no layout and no job titles, so the rubric's formatting (10) and
title alignment (15) cannot be earned. The agent adds a note to the prompt for it, and
returns no formatting issues. A resume is scored exactly as before: same chain, same
text, no note.

The model is replaced by a scripted one that records every prompt, so nothing here
needs the network.
"""

import hashlib
import json

import pytest
from langchain_core.runnables import RunnableLambda

from app.agents.candidate.ats_agent import ATSAgent
from app.llm.prompts.ats_prompts import ATS_CHECK_PROMPT, DECLARED_NOTE, HINT_BEFORE
from app.llm.prompts.family_hint import HEADING
from app.services.declared_profile import DECLARED
from tests.unit.agents._fakes import FakeChain, FakeMsg

# Fingerprint of DECLARED_NOTE. Change it only on purpose, after reading the diff
# (same rule as tests/unit/llm/test_prompt_pins.py).
NOTE_FINGERPRINT = "5b8b5e2aa2602b3b6007272cb588841e285023b385723da9dd8b38a58ae0d6ff"

NOTE_HEADING = "## About this profile"

PROFILE = {
    "skills": ["Customer service", "Excel"],
    "experience_years": 0,
    "experience": [],
    "education": [{"degree": "BCom", "institution": "Delhi University"}],
    "certifications": ["Tally"],
    "projects": [],
    "source": DECLARED,
}
RESUME = {k: v for k, v in PROFILE.items() if k != "source"} | {"experience_years": 2}
JD = {
    "title": "Customer Support Executive",
    "skills_required": ["Customer service", "Zendesk"],
    "experience_years_min": 1,
}


def reply(score=70, issues=()):
    return json.dumps(
        {
            "ats_score": score,
            "matching_keywords": ["Customer service"],
            "missing_keywords": ["Zendesk"],
            "formatting_issues": list(issues),
            "recommendations": ["Learn Zendesk"],
            "summary": "Based on the skills you typed.",
        }
    )


class Scripted:
    """An agent whose model answers with `text` and records every prompt it was given."""

    def __init__(self, text=None):
        self.text = text if text is not None else reply()
        self.prompts: list[str] = []
        self.agent = ATSAgent()
        self.agent.llm = RunnableLambda(self._model)
        # What __init__ built points at the real model, so rebuild the plain chain too
        self.agent.chain = self.agent.prompt | self.agent.llm

    def _model(self, prompt_value):
        self.prompts.append(prompt_value.to_string())
        return FakeMsg(self.text)

    async def run(self, resume, jd=JD, **options):
        return await self.agent.analyze(resume, jd, **options)


@pytest.fixture
def scripted(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    return Scripted()


class TestTheNote:
    def test_it_is_the_pinned_text(self):
        digest = hashlib.sha256(DECLARED_NOTE.encode("utf-8")).hexdigest()
        assert digest == NOTE_FINGERPRINT, (
            "DECLARED_NOTE changed. If that was on purpose, read the diff and set "
            f"NOTE_FINGERPRINT to:\n    {digest}"
        )

    def test_it_has_no_braces_because_it_goes_into_a_template(self):
        assert "{" not in DECLARED_NOTE and "}" not in DECLARED_NOTE

    def test_it_says_which_two_components_are_left_out(self):
        assert '"Formatting quality"' in DECLARED_NOTE
        assert '"Role/title alignment"' in DECLARED_NOTE
        assert "25 points" in DECLARED_NOTE
        # The rubric weights it refers to are the rubric's own
        assert "| Formatting quality" in ATS_CHECK_PROMPT
        assert "| Role/title alignment" in ATS_CHECK_PROMPT

    def test_it_scales_the_other_three_components_to_100(self):
        assert "at most 75" in DECLARED_NOTE
        assert "round(sum * 100 / 75)" in DECLARED_NOTE

    def test_it_asks_for_no_formatting_issues_and_a_plain_summary(self):
        assert "empty `formatting_issues` list" in DECLARED_NOTE
        assert "based on the skills the candidate typed" in DECLARED_NOTE

    def test_it_starts_with_its_own_heading(self):
        assert DECLARED_NOTE.startswith(NOTE_HEADING)

    def test_the_prompt_it_goes_into_still_has_one_insertion_point(self):
        assert ATS_CHECK_PROMPT.count(HINT_BEFORE) == 1


class TestADeclaredProfile:
    @pytest.mark.asyncio
    async def test_the_prompt_has_the_note_before_the_inputs(self, scripted):
        await scripted.run(PROFILE)

        (prompt,) = scripted.prompts
        assert prompt.count(NOTE_HEADING) == 1
        assert prompt.index(NOTE_HEADING) < prompt.index(HINT_BEFORE)
        assert prompt.index("## Scoring Rubric") < prompt.index(NOTE_HEADING)

    @pytest.mark.asyncio
    async def test_the_rest_of_the_prompt_is_the_same_text(self, scripted):
        await scripted.run(PROFILE)
        plain = Scripted()
        await plain.run({k: v for k, v in PROFILE.items() if k != "source"})

        # Taking the note out gives the prompt a resume with the same content gets
        assert scripted.prompts[0].replace(DECLARED_NOTE + "\n", "") == plain.prompts[0]

    @pytest.mark.asyncio
    async def test_the_skills_still_reach_the_model(self, scripted):
        await scripted.run(PROFILE)

        (prompt,) = scripted.prompts
        assert "Customer service" in prompt and "Tally" in prompt

    @pytest.mark.asyncio
    async def test_the_source_mark_is_not_sent_as_resume_data(self, scripted):
        await scripted.run(PROFILE)

        (prompt,) = scripted.prompts
        assert '"source"' not in prompt

    @pytest.mark.asyncio
    async def test_formatting_issues_are_empty_even_if_the_model_sends_some(
        self, scripted
    ):
        scripted.text = reply(issues=["Missing contact info", "No dates"])

        result = await scripted.run(PROFILE)

        assert result["formatting_issues"] == []

    @pytest.mark.asyncio
    async def test_the_other_fields_are_kept(self, scripted):
        scripted.text = reply(score=64, issues=["x"])

        result = await scripted.run(PROFILE)

        assert result["ats_score"] == 64
        assert result["matching_keywords"] == ["Customer service"]
        assert result["missing_keywords"] == ["Zendesk"]
        assert result["recommendations"] == ["Learn Zendesk"]
        assert result["summary"] == "Based on the skills you typed."

    @pytest.mark.parametrize("raw, expected", [(150, 100), (-8, 0), ("72", 72)])
    @pytest.mark.asyncio
    async def test_the_score_is_still_checked(self, scripted, raw, expected):
        scripted.text = json.dumps({"ats_score": raw})

        assert (await scripted.run(PROFILE))["ats_score"] == expected

    @pytest.mark.asyncio
    async def test_a_model_that_fails_gives_the_fallback_with_no_issues(self, scripted):
        def boom(prompt_value):
            raise RuntimeError("Groq is down")

        scripted.agent.llm = RunnableLambda(boom)

        result = await scripted.run(PROFILE)

        assert result["ats_score"] == 0
        assert result["_parse_error"] is True
        assert result["formatting_issues"] == []

    @pytest.mark.asyncio
    async def test_text_that_is_not_json_gives_the_fallback_with_no_issues(
        self, scripted
    ):
        scripted.text = "I cannot do that"

        result = await scripted.run(PROFILE)

        assert result["_parse_error"] is True
        assert result["formatting_issues"] == []

    @pytest.mark.asyncio
    async def test_braces_in_a_typed_skill_do_not_break_the_template(self, scripted):
        profile = {**PROFILE, "skills": ["{resume}", "{{x}}", "a {b} c"]}

        result = await scripted.run(profile)

        assert result["ats_score"] == 70
        assert "{resume}" in scripted.prompts[0]


class TestARoleFamilyToo:
    @pytest.mark.asyncio
    async def test_the_hint_comes_first_then_the_note_then_the_inputs(self, scripted):
        await scripted.run(PROFILE, role_family="sales")

        (prompt,) = scripted.prompts
        assert (
            prompt.index(HEADING)
            < prompt.index(NOTE_HEADING)
            < prompt.index(HINT_BEFORE)
        )
        assert prompt.count(HEADING) == 1 and prompt.count(NOTE_HEADING) == 1

    @pytest.mark.parametrize("family", [None, "", "general", "no-such-family"])
    @pytest.mark.asyncio
    async def test_no_family_means_the_note_alone(self, scripted, family):
        await scripted.run(PROFILE, role_family=family)

        (prompt,) = scripted.prompts
        assert NOTE_HEADING in prompt and HEADING not in prompt


class TestAResumeIsScoredAsBefore:
    @pytest.mark.asyncio
    async def test_no_note(self, scripted):
        await scripted.run(RESUME)

        (prompt,) = scripted.prompts
        assert NOTE_HEADING not in prompt

    @pytest.mark.asyncio
    async def test_it_runs_the_agents_own_chain(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "test-key")
        agent = ATSAgent()
        agent.chain = FakeChain(response=FakeMsg(reply()))

        await agent.analyze(RESUME, JD)

        assert len(agent.chain.calls) == 1
        assert "_declared_chains" not in agent.__dict__

    @pytest.mark.asyncio
    async def test_formatting_issues_are_kept(self, scripted):
        scripted.text = reply(issues=["Missing dates"])

        result = await scripted.run(RESUME)

        assert result["formatting_issues"] == ["Missing dates"]

    @pytest.mark.parametrize(
        "source", ["resume", "Declared", "DECLARED", "", None, 3, ["declared"]]
    )
    @pytest.mark.asyncio
    async def test_only_the_exact_word_declared_counts(self, scripted, source):
        scripted.text = reply(issues=["Missing dates"])

        result = await scripted.run({**RESUME, "source": source})

        assert NOTE_HEADING not in scripted.prompts[0]
        assert result["formatting_issues"] == ["Missing dates"]


class TestTheChainIsBuiltOnce:
    @pytest.mark.asyncio
    async def test_the_same_chain_serves_every_profile(self, scripted):
        await scripted.run(PROFILE)
        first = scripted.agent._chain_for_profile(None, True)
        await scripted.run({**PROFILE, "skills": ["Other"]})

        assert scripted.agent._chain_for_profile(None, True) is first
        assert len(scripted.agent._declared_chains) == 1

    def test_each_family_has_its_own_chain(self, scripted):
        agent = scripted.agent

        sales = agent._chain_for_profile("sales", True)
        assert agent._chain_for_profile("sales", True) is sales
        assert agent._chain_for_profile("healthcare", True) is not sales
        assert agent._chain_for_profile(None, True) is not sales

    def test_the_general_family_shares_the_no_family_chain(self, scripted):
        agent = scripted.agent

        assert agent._chain_for_profile("general", True) is agent._chain_for_profile(
            None, True
        )

    def test_two_agents_do_not_share_chains(self, scripted):
        other = ATSAgent()

        assert scripted.agent._chain_for_profile(
            None, True
        ) is not other._chain_for_profile(None, True)

    def test_a_resume_does_not_use_or_fill_the_declared_cache(self, scripted):
        agent = scripted.agent

        assert agent._chain_for_profile("sales", False) is agent._chain_for("sales")
        assert "_declared_chains" not in agent.__dict__


class TestTheEmptyInputGuard:
    @pytest.mark.asyncio
    async def test_an_empty_profile_is_still_the_empty_input_fallback(self, scripted):
        result = await scripted.run({}, JD)

        assert result["_error_reason"] == "empty_input"
        assert scripted.prompts == []
