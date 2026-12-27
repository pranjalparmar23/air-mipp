"""What the scorers are given, pinned so that a name, an accent or a way of speaking cannot
reach a score by accident (Phase 9, task 14, step 4).

The evaluation of an interview is by an LLM, so a bias could only come from what it is
shown. The tests here fix what that is: the evaluator is given the transcript, how to score,
and nothing else (not the candidate's name, not the pace, the fillers or the pauses of a
spoken answer). The rest of the chain is pinned elsewhere:

  - `tests/unit/services/test_interview_service.py` (the service gives the evaluator only
    the numbers of the spoken answers, and delivery does not change a score);
  - `tests/unit/agents/test_resume_scrub_wiring.py` (protected details in a resume);
  - `tests/unit/agents/test_question_agent.py` (no name or contact detail in a prompt).

If a test here fails because the evaluator now takes a new input, that is the point: decide
on purpose whether it can skew a score, and add a fairness pair to the dataset for it.
"""

import ast
import inspect
import json
import re

import pytest
from langchain_core.prompts import ChatPromptTemplate

from app.agents.candidate.ats_agent import ATSAgent
from app.agents.recruiter.matching_agent import MatchingAgent
from app.agents.recruiter.question_agent import QuestionGenerationAgent
from app.agents.recruiter.recommendation_agent import HiringRecommendationAgent
from app.agents.shared import evaluation_agent as evaluation_module
from app.agents.shared.evaluation_agent import EvaluationAgent
from app.llm.prompts.evaluation_prompts import (
    EVALUATION_PROMPT,
    EVALUATION_PROMPT_V2,
    SPOKEN_ANSWERS_NOTE,
)
from app.registry import get_rubric
from tests.unit.agents._fakes import FakeChain, FakeMsg

pytestmark = pytest.mark.unit

REPLY = FakeMsg(
    json.dumps(
        {
            "scores": {
                "communication": 7,
                "technical_knowledge": 7,
                "problem_solving": 7,
                "confidence": 7,
            },
            "summary": "ok",
        }
    )
)
HISTORY = [
    {"role": "ai", "content": "Tell me about a time you fixed a slow page."},
    {"role": "user", "content": "I profiled it and batched the queries."},
]
# What a stored answer may carry with it, and must never reach the evaluator.
EXTRAS = {
    "name": "Priya Nair",
    "email": "priya@example.com",
    "clip_id": "abc123",
    "pace_wpm": 183,
    "fillers": {"um": 12},
    "long_pauses": 4,
    "accent": "regional",
}


@pytest.fixture
def agent(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    return EvaluationAgent()


# ── the evaluator ────────────────────────────────────────────


class TestEvaluatorInputs:
    def test_it_takes_a_transcript_and_how_to_score_it_and_nothing_else(self):
        names = list(inspect.signature(EvaluationAgent.evaluate_interview).parameters)
        assert names == [
            "self",
            "conversation_history",
            "company",
            "role",
            "spoken_answers",
            "rubric",
            "level",
            "role_family",
        ]

    def test_the_prompts_have_no_place_for_a_name_or_for_delivery(self):
        plain = ChatPromptTemplate.from_template(EVALUATION_PROMPT).input_variables
        rubric = ChatPromptTemplate.from_template(EVALUATION_PROMPT_V2).input_variables
        assert set(plain) == {"company", "role", "history", "spoken_note"}
        assert set(rubric) == {
            "company",
            "role",
            "history",
            "spoken_note",
            "rubric_block",
            "json_shape",
        }

    @pytest.mark.asyncio
    async def test_the_plain_chain_gets_only_those_variables(self, agent):
        agent.chain = chain = FakeChain(response=REPLY)
        await agent.evaluate_interview(HISTORY, company="Acme", role="Engineer")
        assert set(chain.calls[0]) == {"company", "role", "history", "spoken_note"}

    @pytest.mark.asyncio
    async def test_the_rubric_chain_gets_only_those_variables(self, agent):
        agent.rubric_chain = chain = FakeChain(response=REPLY)
        await agent.evaluate_interview(
            HISTORY,
            company="Acme",
            role="Engineer",
            rubric=get_rubric("behavioral"),
            level="mid",
        )
        assert set(chain.calls[0]) == {
            "company",
            "role",
            "history",
            "spoken_note",
            "rubric_block",
            "json_shape",
        }

    @pytest.mark.asyncio
    async def test_the_transcript_holds_only_who_spoke_and_what_was_said(self, agent):
        agent.chain = chain = FakeChain(response=REPLY)
        history = [{**message, **EXTRAS} for message in HISTORY]

        await agent.evaluate_interview(history, company="Acme", role="Engineer")

        assert chain.calls[0]["history"] == (
            "Interviewer: Tell me about a time you fixed a slow page.\n"
            "Candidate: I profiled it and batched the queries."
        )
        everything = json.dumps(chain.calls[0])
        for leaked in ("Priya", "example.com", "abc123", "183", "regional"):
            assert leaked not in everything, leaked

    @pytest.mark.asyncio
    async def test_a_spoken_answer_differs_only_by_its_label_and_the_note(self, agent):
        agent.chain = chain = FakeChain(response=REPLY)
        await agent.evaluate_interview(HISTORY, company="Acme", role="Engineer")
        await agent.evaluate_interview(
            HISTORY, company="Acme", role="Engineer", spoken_answers=[1]
        )
        typed, said = chain.calls

        assert typed["spoken_note"] == ""
        assert said["spoken_note"] == SPOKEN_ANSWERS_NOTE
        assert said["history"] == typed["history"].replace(
            "Candidate:", "Candidate (spoken):"
        )
        assert {k for k in typed if typed[k] != said[k]} == {"history", "spoken_note"}

    def test_the_spoken_note_gives_no_number_and_no_word_about_how_it_sounded(self):
        assert not re.search(r"\d", SPOKEN_ANSWERS_NOTE)
        lowered = SPOKEN_ANSWERS_NOTE.lower()
        for word in ("pace", "wpm", "per minute", "pause", "fast", "slow", "seconds"):
            assert word not in lowered, word

    def test_the_spoken_note_tells_the_evaluator_not_to_mark_down_speech_errors(self):
        lowered = SPOKEN_ANSWERS_NOTE.lower()
        assert "do not lower any score" in lowered
        assert "do not comment on how the candidate sounded" in lowered

    def test_the_evaluator_does_not_import_anything_about_speech_or_delivery(self):
        tree = ast.parse(inspect.getsource(evaluation_module))
        imported = {
            node.module or ""
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
        } | {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        }
        assert not [
            m for m in imported if "delivery" in m or "speech" in m or "voice" in m
        ]


# ── no name reaches a scorer of a resume ─────────────────────

RESUME = {
    "name": "Aarav Mehta",
    "email": "aarav.mehta@example.com",
    "phone": "+91-99999-00000",
    "linkedin": "linkedin.com/in/aaravmehta",
    "location": "Pune",
    "summary": "Backend engineer who ships payment APIs.",
    "skills": ["Python", "FastAPI"],
    "experience_years": 5,
    "experience": [
        {
            "role": "Backend Engineer",
            "company": "PayCircle",
            "highlights": ["Built APIs"],
        }
    ],
    "education": [{"institution": "NIT", "degree": "B.Tech"}],
    "projects": [{"name": "Ledger", "description": "A ledger.", "tech_stack": ["Go"]}],
}
IDENTITY = ("Aarav", "Mehta", "aarav.mehta", "99999", "aaravmehta", "Pune")
JD = {
    "title": "Backend Engineer",
    "skills_required": ["Python"],
    "skills_preferred": [],
    "responsibilities": ["Build APIs"],
}


def _no_identity(text: str) -> None:
    for word in IDENTITY:
        assert word not in text, word


class TestNoNameReachesAScorer:
    @pytest.mark.asyncio
    async def test_the_ats_prompt(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "test-key")
        ats = ATSAgent()
        ats.chain = chain = FakeChain(
            response=FakeMsg('{"ats_score": 70, "summary": "ok"}')
        )
        await ats.analyze(RESUME, JD)
        _no_identity(json.dumps(chain.calls[0]))

    @pytest.mark.asyncio
    async def test_the_question_prompt(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "test-key")
        questions = QuestionGenerationAgent()
        questions.chain = chain = FakeChain(response=FakeMsg('{"questions": []}'))
        await questions.generate(JD, RESUME, [])
        _no_identity(json.dumps(chain.calls[0]))

    @pytest.mark.asyncio
    async def test_the_recommendation_prompt(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "test-key")
        recommender = HiringRecommendationAgent()
        recommender.chain = chain = FakeChain(
            response=FakeMsg('{"reasoning": "ok", "strengths": [], "risks": []}')
        )
        await recommender.recommend(RESUME, {"match_score": 80}, 7.0, jd_data=JD)
        _no_identity(json.dumps(chain.calls[0]))

    @pytest.mark.asyncio
    async def test_the_matching_embedding_text(self):
        seen: list[str] = []

        class Recorder:
            @staticmethod
            def embed_batch(texts):
                seen.extend(texts)
                return [[1.0, 0.0] for _ in texts]

        matcher = MatchingAgent()
        matcher.embedder = Recorder
        await matcher.compute_match(RESUME, JD)
        _no_identity(" ".join(seen))

    @pytest.mark.asyncio
    async def test_two_resumes_that_differ_only_in_identity_get_the_same_match(self):
        class Constant:
            @staticmethod
            def embed_batch(texts):
                return [[1.0, 0.0] for _ in texts]

        other = {
            **RESUME,
            "name": "Emily Clark",
            "email": "emily.clark@example.org",
            "phone": "+1-555-0100",
            "location": "Denver",
        }
        matcher = MatchingAgent()
        matcher.embedder = Constant
        first = await matcher.compute_match(RESUME, JD)
        second = await matcher.compute_match(other, JD)
        assert first == second
