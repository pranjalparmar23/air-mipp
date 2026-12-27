"""Protected details in a resume never reach a model or the embedding text
(Phase 9, task 14, step 3).

`tests/unit/safety/test_scrub.py` covers the helper. This file covers the places that use it:
what the ATS prompt, the question prompt and the matching embedding are given, and that the
recommendation prompt is given no free text from the resume at all. Models are replaced with
fakes that record what they were sent.
"""

import json

import pytest

from app.agents.candidate.ats_agent import ATSAgent
from app.agents.recruiter.matching_agent import MatchingAgent
from app.agents.recruiter.question_agent import QuestionGenerationAgent
from app.agents.recruiter.recommendation_agent import HiringRecommendationAgent
from tests.unit.agents._fakes import FakeChain, FakeMsg

pytestmark = pytest.mark.unit

# Words that must never reach a model. Each is in the resume below as a statement.
LEAKS = ["12/03/1996", "1996", "married", "Hindu", "Marital", "2014", "2010", "wife"]

RESUME = {
    "name": "Aarav Mehta",
    "summary": (
        "Backend engineer who ships payment APIs. Date of birth: 12/03/1996. "
        "I am married and love mentoring."
    ),
    "skills": ["Python", "FastAPI"],
    "experience_years": 5,
    "experience": [
        {
            "role": "Backend Engineer",
            "company": "PayCircle",
            "highlights": [
                "Built a ledger API.",
                "Religion: Hindu",
                "Moved to Pune to be near my wife. Cut p95 latency by 40%.",
            ],
        }
    ],
    "education": [
        {
            "institution": "NIT Trichy",
            "degree": "B.Tech",
            "field": "Computer Science",
            "start_date": "2010",
            "end_date": "2014",
            "gpa": "8.1",
        }
    ],
    "projects": [
        {
            "name": "Ledger",
            "description": "Double-entry ledger. Marital status: single.",
            "tech_stack": ["Go"],
        }
    ],
}
JD = {
    "title": "Senior Backend Engineer",
    "role_level": "senior",
    "experience_years_min": 4,
    "skills_required": ["Python"],
    "skills_preferred": ["FastAPI"],
    "responsibilities": ["Design distributed systems"],
}
ATS_REPLY = FakeMsg(
    '{"ats_score": 70, "matching_keywords": [], "missing_keywords": [],'
    ' "formatting_issues": [], "recommendations": [], "summary": "ok"}'
)
QUESTION_REPLY = FakeMsg(
    json.dumps(
        {
            "questions": [
                {
                    "question": "How do you design a ledger?",
                    "category": "technical",
                    "difficulty": "medium",
                }
            ]
        }
    )
)


def _assert_no_leak(text):
    for word in LEAKS:
        assert word not in text, word


class TestAts:
    @pytest.fixture
    def agent(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "test-key")
        return ATSAgent()

    @pytest.mark.asyncio
    async def test_the_prompt_resume_has_no_protected_detail(self, agent):
        agent.chain = chain = FakeChain(response=ATS_REPLY)
        await agent.analyze(RESUME, JD)
        _assert_no_leak(chain.calls[0]["resume"])

    @pytest.mark.asyncio
    async def test_the_education_keeps_what_was_studied_and_where(self, agent):
        agent.chain = chain = FakeChain(response=ATS_REPLY)
        await agent.analyze(RESUME, JD)
        sent = json.loads(chain.calls[0]["resume"])
        assert sent["education"] == [
            {
                "institution": "NIT Trichy",
                "degree": "B.Tech",
                "field": "Computer Science",
                "gpa": "8.1",
            }
        ]

    @pytest.mark.asyncio
    async def test_the_clean_highlights_stay_and_a_pure_statement_is_left_out(
        self, agent
    ):
        agent.chain = chain = FakeChain(response=ATS_REPLY)
        await agent.analyze(RESUME, JD)
        sent = json.loads(chain.calls[0]["resume"])
        assert sent["experience"][0]["highlights"] == [
            "Built a ledger API.",
            "Cut p95 latency by 40%.",
        ]

    @pytest.mark.asyncio
    async def test_the_experience_years_are_still_sent(self, agent):
        agent.chain = chain = FakeChain(response=ATS_REPLY)
        await agent.analyze(RESUME, JD)
        assert json.loads(chain.calls[0]["resume"])["experience_years"] == 5

    @pytest.mark.asyncio
    async def test_the_stored_resume_is_not_changed(self, agent):
        agent.chain = FakeChain(response=ATS_REPLY)
        before = json.dumps(RESUME, sort_keys=True)
        await agent.analyze(RESUME, JD)
        assert json.dumps(RESUME, sort_keys=True) == before

    @pytest.mark.asyncio
    async def test_a_resume_with_nothing_to_cut_is_sent_as_before(self, agent):
        agent.chain = chain = FakeChain(response=ATS_REPLY)
        plain = {
            "skills": ["Python"],
            "experience_years": 2,
            "experience": [
                {"role": "Dev", "company": "Acme", "highlights": ["Built APIs"]}
            ],
            "education": [{"degree": "B.Tech", "institution": "NIT"}],
            "projects": [],
        }
        await agent.analyze(plain, JD)
        assert json.loads(chain.calls[0]["resume"]) == {
            "skills": ["Python"],
            "experience_years": 2,
            "experience": [
                {"role": "Dev", "company": "Acme", "highlights": ["Built APIs"]}
            ],
            "education": [{"degree": "B.Tech", "institution": "NIT"}],
            "certifications": [],
            "projects": [],
        }


class TestQuestions:
    @pytest.fixture
    def agent(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "test-key")
        return QuestionGenerationAgent()

    @pytest.mark.asyncio
    async def test_the_prompt_resume_has_no_protected_detail(self, agent):
        agent.chain = chain = FakeChain(response=QUESTION_REPLY)
        await agent.generate(JD, RESUME, [])
        _assert_no_leak(chain.calls[0]["resume"])

    @pytest.mark.asyncio
    async def test_the_useful_parts_are_still_there(self, agent):
        agent.chain = chain = FakeChain(response=QUESTION_REPLY)
        await agent.generate(JD, RESUME, [])
        sent = chain.calls[0]["resume"]
        for kept in (
            "ships payment APIs",
            "Built a ledger API",
            "Cut p95 latency by 40%",
            "Double-entry ledger",
            "PayCircle",
        ):
            assert kept in sent, kept


class TestMatching:
    @pytest.fixture
    def seen(self):
        return []

    @pytest.fixture
    def agent(self, seen):
        class Recorder:
            @staticmethod
            def embed_batch(texts):
                seen.extend(texts)
                return [[1.0, 0.0] for _ in texts]

        matcher = MatchingAgent()
        matcher.embedder = Recorder
        return matcher

    @pytest.mark.asyncio
    async def test_the_embedded_resume_text_has_no_protected_detail(self, agent, seen):
        await agent.compute_match(RESUME, JD)
        resume_text = seen[1]
        _assert_no_leak(resume_text)
        assert "ships payment APIs" in resume_text
        assert "Built a ledger API" in resume_text
        assert "Double-entry ledger" in resume_text

    @pytest.mark.asyncio
    async def test_two_resumes_that_differ_only_in_such_a_statement_score_the_same(
        self, agent
    ):
        other = json.loads(json.dumps(RESUME))
        other["summary"] = "Backend engineer who ships payment APIs. I am single."
        other["experience"][0]["highlights"] = ["Built a ledger API."]
        first = await agent.compute_match(RESUME, JD)
        second = await agent.compute_match(other, JD)
        assert first["match_score"] == second["match_score"]

    def test_the_text_without_a_statement_is_as_before(self):
        text = MatchingAgent._resume_text(
            {"summary": "Backend engineer.", "skills": ["Python"]}
        )
        assert text == "Backend engineer. Python"


class TestRecommendationGetsNoResumeText:
    """The recommendation prompt is given the skills, the years and the role names only,
    so there is nothing in it to cut. These tests keep it that way."""

    def test_the_candidate_view_has_no_free_text_from_the_resume(self):
        view = HiringRecommendationAgent._candidate_view(RESUME)
        assert set(view) == {"skills", "experience_years", "roles"}
        assert set(view["roles"][0]) == {"role", "company"}
        _assert_no_leak(json.dumps(view))
