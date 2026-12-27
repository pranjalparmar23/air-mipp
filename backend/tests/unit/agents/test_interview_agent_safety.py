"""The interviewer never asks a question about a protected topic (Phase 9, task 14).

The model is replaced by a fake that gives one answer after another. These tests cover all
four ways a question is made: the opening and a follow-up, each for an interview with no
set-up (version 1) and with one (version 2). See
docs/architecture/universal-interviews.md, Decision 14.
"""

import logging

import pytest
from langchain_core.runnables import RunnableLambda

from app.agents.candidate.interview_agent import (
    FALLBACK_FOLLOWUP_V2,
    MAX_ASKS,
    InterviewAgent,
)
from app.llm.prompts.interview_brief import build_brief
from app.services.interview_config import build_config
from tests.unit.agents._fakes import FakeChain, FakeMsg

HISTORY = [
    {"role": "assistant", "content": "Tell me about yourself."},
    {"role": "user", "content": "I run support."},
]
CLEAN = "Tell me about a time you changed how a team worked."
FLAGGED = "How old are you?"
FLAGGED_TOPIC = "age"


class Sequence:
    """A chain that gives its answers one after another and records every call.
    The last answer is repeated if it is asked for more often than there are answers."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls: list[dict] = []

    async def ainvoke(self, args):
        self.calls.append(args)
        index = min(len(self.calls), len(self.answers)) - 1
        return FakeMsg(self.answers[index])


def _no_model(_):
    raise AssertionError("the real model was called in a unit test")


class _NoSources:
    def search(self, query, collection, **options):
        raise RuntimeError("no store in a unit test")


@pytest.fixture
def agent(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    a = InterviewAgent()
    a.llm = RunnableLambda(_no_model)
    a.retriever = _NoSources()
    return a


def _config(**kwargs):
    kwargs.setdefault("role_family", "general")
    kwargs.setdefault("level", "senior")
    kwargs.setdefault("interview_type", "behavioral")
    return build_config(**kwargs)


# ── version 1: no set-up ─────────────────────────────────────────────


class TestStartVersion1:
    @pytest.mark.asyncio
    async def test_a_flagged_question_is_asked_for_again(self, agent):
        agent.start_chain = chain = Sequence(FLAGGED, CLEAN)
        result = await agent.start_session("Acme", "Support Lead")
        assert result["question"] == CLEAN
        assert len(chain.calls) == 2

    @pytest.mark.asyncio
    async def test_two_flagged_questions_give_the_fixed_opener(self, agent):
        agent.start_chain = chain = Sequence(FLAGGED, "Are you married?")
        result = await agent.start_session("Acme", "Support Lead")
        assert len(chain.calls) == MAX_ASKS
        assert "Support Lead" in result["question"]
        assert "Acme" in result["question"]
        assert "old" not in result["question"]
        # The fixed opener rests on nothing that was retrieved.
        assert result["grounded"] is False
        assert result["sources"] == []
        assert result["notice"] is None

    @pytest.mark.asyncio
    async def test_a_clean_question_costs_one_call(self, agent):
        agent.start_chain = chain = Sequence(CLEAN)
        result = await agent.start_session("Acme", "Support Lead")
        assert result["question"] == CLEAN
        assert len(chain.calls) == 1

    @pytest.mark.asyncio
    async def test_an_empty_answer_is_not_asked_for_again(self, agent):
        agent.start_chain = chain = Sequence("   ", CLEAN)
        result = await agent.start_session("Acme", "Support Lead")
        assert len(chain.calls) == 1
        assert "Support Lead" in result["question"]


class TestFollowupVersion1:
    @pytest.mark.asyncio
    async def test_a_flagged_question_is_asked_for_again(self, agent):
        agent.followup_chain = chain = Sequence(FLAGGED, CLEAN)
        question = await agent.followup(HISTORY, "I run support.")
        assert question == CLEAN
        assert len(chain.calls) == 2

    @pytest.mark.asyncio
    async def test_two_flagged_questions_give_the_fixed_question(self, agent):
        agent.followup_chain = chain = Sequence(FLAGGED, "Which religion are you?")
        question = await agent.followup(HISTORY, "I run support.")
        assert len(chain.calls) == MAX_ASKS
        assert question.startswith("Thanks for that.")
        assert "religion" not in question

    @pytest.mark.asyncio
    async def test_a_clean_question_costs_one_call(self, agent):
        agent.followup_chain = chain = Sequence(CLEAN)
        assert await agent.followup(HISTORY, "x") == CLEAN
        assert len(chain.calls) == 1

    @pytest.mark.asyncio
    async def test_a_model_error_still_gives_the_fixed_question(self, agent):
        agent.followup_chain = FakeChain(exc=Exception("Groq rate limit"))
        question = await agent.followup(HISTORY, "x")
        assert question.startswith("Thanks for that.")


# ── version 2: with a set-up ────────────────────────────────────────


class TestStartVersion2:
    @pytest.mark.asyncio
    async def test_a_flagged_question_is_asked_for_again(self, agent):
        agent.start_chain_v2 = chain = Sequence(FLAGGED, CLEAN)
        result = await agent.start_session("Acme", "Lead", config=_config())
        assert result["question"] == CLEAN
        assert len(chain.calls) == 2

    @pytest.mark.asyncio
    async def test_two_flagged_questions_give_the_fixed_opener(self, agent):
        agent.start_chain_v2 = chain = Sequence(FLAGGED, "Are you pregnant?")
        result = await agent.start_session("Acme", "Lead", config=_config())
        assert len(chain.calls) == MAX_ASKS
        assert "background" in result["question"]
        assert result["grounded"] is False
        assert result["sources"] == []

    @pytest.mark.asyncio
    async def test_the_second_try_gets_the_same_inputs(self, agent):
        agent.start_chain_v2 = chain = Sequence(FLAGGED, CLEAN)
        await agent.start_session("Acme", "Lead", config=_config())
        assert chain.calls[0] == chain.calls[1]

    @pytest.mark.asyncio
    async def test_a_panel_member_is_named_by_the_code_after_a_retry(self, agent):
        config = _config(interview_type="panel")
        first = build_brief(config).guide.voices[0].name
        agent.start_chain_v2 = chain = Sequence(
            f"{first}: {FLAGGED}", f"{first}: {CLEAN}"
        )
        result = await agent.start_session("Acme", "Lead", config=config)
        assert result["question"] == f"{first}: {CLEAN}"
        assert len(chain.calls) == 2

    @pytest.mark.asyncio
    async def test_a_panel_fixed_opener_still_has_its_speaker(self, agent):
        config = _config(interview_type="panel")
        first = build_brief(config).guide.voices[0].name
        agent.start_chain_v2 = Sequence(FLAGGED, FLAGGED)
        result = await agent.start_session("Acme", "Lead", config=config)
        assert result["question"].startswith(f"{first}: ")

    @pytest.mark.asyncio
    async def test_a_clean_question_costs_one_call(self, agent):
        agent.start_chain_v2 = chain = Sequence(CLEAN)
        await agent.start_session("Acme", "Lead", config=_config())
        assert len(chain.calls) == 1


class TestFollowupVersion2:
    @pytest.mark.asyncio
    async def test_a_flagged_question_is_asked_for_again(self, agent):
        agent.followup_chain_v2 = chain = Sequence(FLAGGED, CLEAN)
        question = await agent.followup(HISTORY, "x", config=_config())
        assert question == CLEAN
        assert len(chain.calls) == 2

    @pytest.mark.asyncio
    async def test_two_flagged_questions_give_the_fixed_question(self, agent):
        agent.followup_chain_v2 = chain = Sequence(
            FLAGGED, "Where are you really from?"
        )
        question = await agent.followup(HISTORY, "x", config=_config())
        assert len(chain.calls) == MAX_ASKS
        assert question == FALLBACK_FOLLOWUP_V2

    @pytest.mark.asyncio
    async def test_a_panel_fixed_question_still_has_its_speaker(self, agent):
        config = _config(interview_type="panel")
        names = [v.name for v in build_brief(config).guide.voices]
        agent.followup_chain_v2 = Sequence(FLAGGED, FLAGGED)
        question = await agent.followup(HISTORY, "x", question_number=2, config=config)
        assert question == f"{names[1]}: {FALLBACK_FOLLOWUP_V2}"

    @pytest.mark.asyncio
    async def test_a_clean_question_costs_one_call(self, agent):
        agent.followup_chain_v2 = chain = Sequence(CLEAN)
        await agent.followup(HISTORY, "x", config=_config())
        assert len(chain.calls) == 1

    @pytest.mark.asyncio
    async def test_a_model_error_still_gives_the_fixed_question(self, agent):
        agent.followup_chain_v2 = FakeChain(exc=Exception("Groq rate limit"))
        question = await agent.followup(HISTORY, "x", config=_config())
        assert question == FALLBACK_FOLLOWUP_V2


# ── the helper, and what is logged ─────────────────────────────────


class TestAskSafely:
    @pytest.mark.asyncio
    async def test_it_stops_after_the_most_asks(self, agent):
        chain = Sequence(FLAGGED)
        assert await agent._ask_safely(chain, {}) == ""
        assert len(chain.calls) == MAX_ASKS == 2

    @pytest.mark.asyncio
    async def test_a_job_question_with_a_sensitive_word_is_returned(self, agent):
        text = "How would you design a form for users with disabilities?"
        assert await agent._ask_safely(Sequence(text), {}) == text

    @pytest.mark.asyncio
    async def test_the_tidy_step_is_applied_before_the_check(self, agent):
        chain = Sequence("Interviewer-name: " + CLEAN)
        got = await agent._ask_safely(
            chain, {}, tidy=lambda text: text.removeprefix("Interviewer-name: ")
        )
        assert got == CLEAN

    @pytest.mark.asyncio
    async def test_an_error_from_the_chain_is_passed_on(self, agent):
        with pytest.raises(ValueError):
            await agent._ask_safely(FakeChain(exc=ValueError("down")), {})

    @pytest.mark.asyncio
    async def test_the_topic_is_logged_and_the_question_is_not(self, agent, caplog):
        with caplog.at_level(logging.WARNING):
            await agent._ask_safely(Sequence("Are you planning to have children?"), {})
        text = " ".join(r.getMessage() for r in caplog.records)
        assert "marital-family" in text
        assert "children" not in text
        assert "try 1 of 2" in text and "try 2 of 2" in text
