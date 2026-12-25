"""GET /api/candidate/ats-score with a typed profile (Phase 9, task 10, step 2).

They go through the real app, so they see what the response model keeps and drops (it
must carry `basis`). The resume and JD services are replaced by stubs, and the ATS agent
runs for real with a scripted model, so nothing here needs a database, Redis or Groq.
"""

import json

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from langchain_core.runnables import RunnableLambda

from app.api import candidate_routes
from app.graphs.candidate_graph import CandidateGraph
from app.main import app
from app.middleware import rate_limit
from app.middleware.auth import get_current_user
from app.services.jd_service import JDService
from app.services.resume_service import ResumeService
from tests.unit.agents._fakes import FakeMsg

URL = "/api/candidate/ats-score"
PARAMS = {"resume_id": "r1", "jd_id": "j1"}

PROFILE = {
    "skills": ["Customer service", "Excel"],
    "experience_years": 0.0,
    "experience": [],
    "education": [],
    "certifications": [],
    "source": "declared",
}
RESUME = {k: v for k, v in PROFILE.items() if k != "source"}


class StubResumes:
    data: dict = PROFILE

    async def get_resume(self, resume_id, user_id):
        return {"parsed_data": self.data}


class StubJDs:
    async def get_jd(self, jd_id, user_id):
        return {
            "parsed_data": {
                "title": "Support Executive",
                "skills_required": ["Customer service", "Zendesk"],
            }
        }


class Scenario:
    """The graph the route builds: the real ATS agent and a scripted model."""

    def __init__(self):
        self.issues = ["Missing contact info"]
        self.prompts: list[str] = []

    def build(self):
        graph = CandidateGraph()

        def fake(prompt_value):
            self.prompts.append(prompt_value.to_string())
            return FakeMsg(
                json.dumps(
                    {
                        "ats_score": 72,
                        "matching_keywords": ["Customer service"],
                        "missing_keywords": ["Zendesk"],
                        "formatting_issues": self.issues,
                        "recommendations": ["Learn Zendesk"],
                        "summary": "A fair match.",
                    }
                )
            )

        graph.ats.llm = RunnableLambda(fake)
        graph.ats.chain = graph.ats.prompt | graph.ats.llm
        return graph


@pytest.fixture
def scenario(monkeypatch):
    s = Scenario()
    monkeypatch.setattr(candidate_routes, "CandidateGraph", s.build)
    return s


@pytest_asyncio.fixture
async def client(scenario):
    rate_limit._request_counts.clear()
    StubResumes.data = PROFILE
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "00000000-0000-0000-0000-000000000001",
        "email": "candidate@example.com",
        "role": "candidate",
    }
    app.dependency_overrides[ResumeService] = lambda: StubResumes()
    app.dependency_overrides[JDService] = lambda: StubJDs()
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            yield ac
    finally:
        for dep in (get_current_user, ResumeService, JDService):
            app.dependency_overrides.pop(dep, None)
        StubResumes.data = PROFILE
        rate_limit._request_counts.clear()


class TestADeclaredProfile:
    @pytest.mark.asyncio
    async def test_the_answer_says_it_was_scored_on_typed_skills(self, client):
        response = await client.get(URL, params=PARAMS)

        assert response.status_code == 200
        assert response.json()["basis"] == "declared"

    @pytest.mark.asyncio
    async def test_there_are_no_formatting_issues(self, client):
        body = (await client.get(URL, params=PARAMS)).json()

        assert body["formatting_issues"] == []

    @pytest.mark.asyncio
    async def test_the_rest_of_the_answer_is_kept(self, client):
        body = (await client.get(URL, params=PARAMS)).json()

        assert body["resume_id"] == "r1" and body["jd_id"] == "j1"
        assert body["ats_score"] == 72
        assert body["matching_keywords"] == ["Customer service"]
        assert body["missing_keywords"] == ["Zendesk"]
        assert body["recommendations"] == ["Learn Zendesk"]
        assert body["summary"] == "A fair match."

    @pytest.mark.asyncio
    async def test_the_model_was_told_it_is_a_typed_profile(self, client, scenario):
        await client.get(URL, params=PARAMS)

        (prompt,) = scenario.prompts
        assert "## About this profile" in prompt


class TestAResume:
    @pytest.mark.asyncio
    async def test_the_answer_says_resume_and_keeps_its_issues(self, client, scenario):
        StubResumes.data = RESUME

        body = (await client.get(URL, params=PARAMS)).json()

        assert body["basis"] == "resume"
        assert body["formatting_issues"] == ["Missing contact info"]
        assert "## About this profile" not in scenario.prompts[0]


class TestTheOtherAnalysisRoutesAreUnchanged:
    @pytest.mark.asyncio
    async def test_the_skill_gap_answer_has_no_basis(self, client, monkeypatch):
        graph = CandidateGraph()

        async def fixed_gap(resume_skills, jd_skills, **kwargs):
            assert resume_skills == ["Customer service", "Excel"]
            return {
                "missing_skills": ["Zendesk"],
                "matching_skills": ["Customer service"],
                "gap_percentage": 50.0,
            }

        graph.skill_gap.analyze = fixed_gap
        monkeypatch.setattr(candidate_routes, "CandidateGraph", lambda: graph)

        response = await client.get("/api/candidate/skill-gap", params=PARAMS)

        assert response.status_code == 200
        assert response.json() == {
            "resume_id": "r1",
            "jd_id": "j1",
            "missing_skills": ["Zendesk"],
            "matching_skills": ["Customer service"],
            "gap_percentage": 50.0,
        }
