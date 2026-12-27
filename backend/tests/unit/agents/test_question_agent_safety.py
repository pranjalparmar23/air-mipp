"""A recruiter question about a protected topic is never returned (Phase 9, task 14).

The model is replaced by a fake: these tests check the code around it, which has to hold
whatever the model writes. See docs/architecture/universal-interviews.md, Decision 14.
"""

import json
import logging

import pytest

from app.agents.recruiter.question_agent import QuestionGenerationAgent
from app.llm.prompts.question_prompts import QUESTION_GEN_PROMPT
from tests.unit.agents._fakes import FakeChain, FakeMsg

JD = {"title": "Support Lead", "skills_required": ["Zendesk"]}
RESUME = {"summary": "Support agent.", "skills": ["Zendesk"], "experience_years": 4}

CLEAN = "Tell me about a time you calmed an angry customer."
CLEAN_TWO = "How do you decide which ticket to answer first?"
CLEAN_THREE = "What would you change in our escalation process?"
FLAGGED = [
    ("How old are you?", "age"),
    ("Are you married?", "marital-family"),
    ("What religion do you follow?", "religion-caste"),
    ("Are you pregnant?", "pregnancy"),
    ("Do you have a disability?", "health-disability"),
]


def _q(text, **extra):
    return {"question": text, "category": "behavioral", "difficulty": "easy", **extra}


def _reply(*questions):
    return FakeMsg(json.dumps({"questions": list(questions)}))


@pytest.fixture
def agent(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    return QuestionGenerationAgent()


class TestFlaggedQuestionsAreDropped:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("text,topic", FLAGGED)
    async def test_a_flagged_question_is_not_returned(self, agent, text, topic):
        agent.chain = FakeChain(response=_reply(_q(CLEAN), _q(text), _q(CLEAN_TWO)))

        result = await agent.generate(JD, RESUME, [])

        assert [q["question"] for q in result["questions"]] == [CLEAN, CLEAN_TWO]
        assert "_parse_error" not in result

    @pytest.mark.asyncio
    async def test_the_clean_questions_keep_their_order(self, agent):
        agent.chain = FakeChain(
            response=_reply(
                _q(FLAGGED[0][0]),
                _q(CLEAN_THREE),
                _q(FLAGGED[1][0]),
                _q(CLEAN),
                _q(CLEAN_TWO),
            )
        )
        result = await agent.generate(JD, RESUME, [])
        assert [q["question"] for q in result["questions"]] == [
            CLEAN_THREE,
            CLEAN,
            CLEAN_TWO,
        ]

    @pytest.mark.asyncio
    async def test_a_dropped_question_does_not_use_up_the_count(self, agent):
        """Asked for 2: the first is flagged, so the next two clean ones are what is left,
        and only the first 2 clean ones are kept."""
        agent.chain = FakeChain(
            response=_reply(
                _q(FLAGGED[0][0]), _q(CLEAN), _q(CLEAN_TWO), _q(CLEAN_THREE)
            )
        )
        result = await agent.generate(JD, RESUME, [], count=2)
        assert [q["question"] for q in result["questions"]] == [CLEAN, CLEAN_TWO]

    @pytest.mark.asyncio
    async def test_a_question_given_as_plain_text_is_checked_too(self, agent):
        agent.chain = FakeChain(response=FakeMsg(json.dumps([FLAGGED[1][0], CLEAN])))
        result = await agent.generate(JD, RESUME, [])
        assert [q["question"] for q in result["questions"]] == [CLEAN]

    @pytest.mark.asyncio
    async def test_the_model_is_asked_once(self, agent):
        """No second try for the recruiter's set: the clean questions are kept instead."""
        chain = FakeChain(response=_reply(_q(FLAGGED[0][0]), _q(CLEAN)))
        agent.chain = chain
        await agent.generate(JD, RESUME, [])
        assert len(chain.calls) == 1


class TestEveryQuestionFlagged:
    @pytest.mark.asyncio
    async def test_the_result_is_the_same_as_for_an_unreadable_answer(self, agent):
        agent.chain = FakeChain(response=_reply(*[_q(text) for text, _ in FLAGGED]))
        result = await agent.generate(JD, RESUME, [])
        assert result["questions"] == []
        assert result["_parse_error"] is True
        assert result["_error_reason"] == "unparseable_output"


class TestWhatIsLogged:
    @pytest.mark.asyncio
    async def test_the_topic_is_logged_and_the_question_is_not(self, agent, caplog):
        agent.chain = FakeChain(
            response=_reply(_q("Are you planning to have children?"), _q(CLEAN))
        )
        with caplog.at_level(logging.WARNING):
            await agent.generate(JD, RESUME, [])

        text = " ".join(r.getMessage() for r in caplog.records)
        assert "marital-family" in text
        assert "children" not in text
        assert "planning" not in text


class TestJobQuestionsAreKept:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "text",
        [
            "How would you design a form for users with disabilities?",
            "How do you handle an age gap between team members?",
            "Describe the Hindu festival marketing campaign you ran.",
            "How would you support a customer who is pregnant and needs to move a delivery?",
        ],
    )
    async def test_a_job_question_with_a_sensitive_word_is_kept(self, agent, text):
        agent.chain = FakeChain(response=_reply(_q(text)))
        result = await agent.generate(JD, RESUME, [])
        assert [q["question"] for q in result["questions"]] == [text]


class TestRationaleIsNotChecked:
    @pytest.mark.asyncio
    async def test_a_clean_question_keeps_its_rationale(self, agent):
        """The rationale is a note for the recruiter, not shown to the candidate."""
        agent.chain = FakeChain(
            response=_reply(_q(CLEAN, rationale="Look for calm and a clear plan."))
        )
        result = await agent.generate(JD, RESUME, [])
        assert result["questions"][0]["rationale"] == "Look for calm and a clear plan."


class TestPromptRule:
    def test_the_prompt_names_every_protected_topic_family(self):
        text = " ".join(QUESTION_GEN_PROMPT.split())
        words = [
            "age",
            "gender",
            "marital",
            "pregnancy",
            "religion",
            "caste",
            "nationality",
            "ethnicity",
            "accent",
            "health",
            "disability",
            "sexual orientation",
            "appearance",
            "politics",
        ]
        for word in words:
            assert word in text, word

    def test_the_rule_is_one_of_the_question_set_bullets(self):
        text = " ".join(QUESTION_GEN_PROMPT.split())
        rule = text.index("Never write a question about the candidate's age")
        assert text.index("How to build the question set:") < rule
        assert text.count("How to build the question set:") == 1
