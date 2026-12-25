"""GET /api/candidate/learning-plan (Phase 9, task 9, step 4).

They go through the real app, so they see what the response model keeps and drops (the
old model dropped `goal`) and how the query parameters are checked. The resume and JD
services are replaced by stubs, and the roadmap agent runs for real with a scripted model
and no retriever matches, so nothing here needs a database, Redis, ChromaDB or Groq.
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
from app.rag.retriever import SearchResult
from app.services.jd_service import JDService
from app.services.resume_service import ResumeService
from tests.unit.agents._fakes import FakeMsg

URL = "/api/candidate/learning-plan"
PARAMS = {"resume_id": "r1", "jd_id": "j1"}


class NoMatches:
    def search(self, query, collection, **options):
        return SearchResult(collection=collection, candidates=0, below_cutoff=0)


class StubResumes:
    async def get_resume(self, resume_id, user_id):
        return {"parsed_data": {"skills": ["Patient care"]}}


class StubJDs:
    title = "Staff Nurse"

    async def get_jd(self, jd_id, user_id):
        return {
            "parsed_data": {"title": self.title, "skills_required": ["Triage", "BLS"]}
        }


def model_reply(*hours):
    return json.dumps(
        {
            "weeks": [
                {
                    "week": i,
                    "topic": f"Topic {i}",
                    "kind": "certification" if i == 1 else "bogus",
                    "goal": f"Goal {i}",
                    "tasks": ["Do it"],
                    "resources": [
                        {"title": "Official guide", "url": "", "type": "Exam guide"}
                    ],
                    "estimated_hours": h,
                }
                for i, h in enumerate(hours, start=1)
            ],
            "summary": "A plan",
        }
    )


class Scenario:
    """The graph the route builds: real agents, a scripted model, no retrieval."""

    def __init__(self):
        self.reply = model_reply(12, 6, 20)
        self.prompts: list[str] = []
        self.graph = None

    def build(self):
        graph = CandidateGraph()

        def fake(prompt_value):
            self.prompts.append(prompt_value.to_string())
            return FakeMsg(self.reply)

        # Both the plain chain (no family) and the family chains use this model
        graph.roadmap.llm = RunnableLambda(fake)
        graph.roadmap.chain = graph.roadmap.prompt | graph.roadmap.llm
        graph.roadmap.retriever = NoMatches()

        async def fixed_gap(resume_skills, jd_skills, **kwargs):
            return {"priority_missing": ["Triage", "BLS"], "missing_skills": ["Triage"]}

        graph.skill_gap.analyze = fixed_gap
        self.graph = graph
        return graph


@pytest.fixture
def scenario(monkeypatch):
    s = Scenario()
    monkeypatch.setattr(candidate_routes, "CandidateGraph", s.build)
    return s


@pytest_asyncio.fixture
async def client(scenario):
    rate_limit._request_counts.clear()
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
        rate_limit._request_counts.clear()


class TestDefaults:
    @pytest.mark.asyncio
    async def test_the_answer_has_the_new_fields(self, client):
        response = await client.get(URL, params=PARAMS)

        assert response.status_code == 200
        body = response.json()
        assert body["role_family"] == "healthcare"
        assert body["total_weeks"] == 3
        assert body["total_hours"] == 38  # 12 + 6 + 20, no budget
        assert body["hours_per_week"] is None
        assert body["free_only"] is True
        assert body["target_role"] == "Staff Nurse"

    @pytest.mark.asyncio
    async def test_goal_and_kind_reach_the_screen(self, client):
        weeks = (await client.get(URL, params=PARAMS)).json()["weeks"]

        assert [w["goal"] for w in weeks] == ["Goal 1", "Goal 2", "Goal 3"]
        assert [w["kind"] for w in weeks] == ["certification", "skill", "skill"]

    @pytest.mark.asyncio
    async def test_a_resource_type_is_one_of_the_list(self, client):
        weeks = (await client.get(URL, params=PARAMS)).json()["weeks"]

        assert weeks[0]["resources"][0]["type"] == "exam-guide"

    @pytest.mark.asyncio
    async def test_the_prompt_has_the_role_hint_and_the_free_wording(
        self, client, scenario
    ):
        await client.get(URL, params=PARAMS)

        (prompt,) = scenario.prompts
        assert "## Role context" in prompt
        assert "Healthcare" in prompt
        assert "Free only." in prompt
        assert "Not set." in prompt  # no budget


class TestHoursPerWeek:
    @pytest.mark.asyncio
    async def test_no_week_goes_over_the_budget(self, client):
        response = await client.get(URL, params={**PARAMS, "hours_per_week": 8})

        body = response.json()
        assert [w["estimated_hours"] for w in body["weeks"]] == [8, 6, 8]
        assert body["total_hours"] == 22
        assert body["hours_per_week"] == 8

    @pytest.mark.asyncio
    async def test_the_budget_is_in_the_prompt(self, client, scenario):
        await client.get(URL, params={**PARAMS, "hours_per_week": 8})

        assert "8 hours per week at most" in scenario.prompts[0]

    @pytest.mark.parametrize("hours", [2, 40])
    @pytest.mark.asyncio
    async def test_the_limits_are_allowed(self, client, hours):
        response = await client.get(URL, params={**PARAMS, "hours_per_week": hours})

        assert response.status_code == 200
        assert response.json()["hours_per_week"] == hours

    @pytest.mark.parametrize("hours", [0, 1, 41, -3, 1000])
    @pytest.mark.asyncio
    async def test_a_number_out_of_range_is_refused(self, client, scenario, hours):
        response = await client.get(URL, params={**PARAMS, "hours_per_week": hours})

        assert response.status_code == 422
        assert scenario.prompts == []  # nothing was generated

    @pytest.mark.parametrize("hours", ["many", "", "7.5", "1e1"])
    @pytest.mark.asyncio
    async def test_something_that_is_not_a_whole_number_is_refused(
        self, client, scenario, hours
    ):
        response = await client.get(URL, params={**PARAMS, "hours_per_week": hours})

        assert response.status_code == 422
        assert scenario.prompts == []


class TestFreeOnly:
    @pytest.mark.asyncio
    async def test_off_gives_the_paid_wording(self, client, scenario):
        response = await client.get(URL, params={**PARAMS, "free_only": "false"})

        assert response.json()["free_only"] is False
        assert "Paid options allowed." in scenario.prompts[0]
        assert "Free only." not in scenario.prompts[0]

    @pytest.mark.asyncio
    async def test_on_is_the_default_and_can_be_asked_for(self, client):
        default = (await client.get(URL, params=PARAMS)).json()
        asked = (await client.get(URL, params={**PARAMS, "free_only": "true"})).json()

        assert default["free_only"] is True
        assert asked["free_only"] is True

    @pytest.mark.asyncio
    async def test_something_that_is_not_a_flag_is_refused(self, client, scenario):
        response = await client.get(URL, params={**PARAMS, "free_only": "maybe"})

        assert response.status_code == 422
        assert scenario.prompts == []


class TestRoleFamilyFromTheTitle:
    @pytest.mark.asyncio
    async def test_a_title_that_matches_nothing_is_general_with_no_hint(
        self, client, scenario, monkeypatch
    ):
        monkeypatch.setattr(StubJDs, "title", "Chief Happiness Wizard")

        body = (await client.get(URL, params=PARAMS)).json()

        assert body["role_family"] == "general"
        assert "## Role context" not in scenario.prompts[0]

    @pytest.mark.asyncio
    async def test_a_technical_title(self, client, monkeypatch):
        monkeypatch.setattr(StubJDs, "title", "Senior Backend Engineer")

        body = (await client.get(URL, params=PARAMS)).json()

        assert body["role_family"] == "software-engineering"


class TestFailures:
    @pytest.mark.asyncio
    async def test_an_unreadable_model_reply_is_an_empty_plan_not_an_error(
        self, client, scenario
    ):
        scenario.reply = "not json at all"

        response = await client.get(URL, params={**PARAMS, "hours_per_week": 10})

        body = response.json()
        assert response.status_code == 200
        assert body["weeks"] == []
        assert body["total_weeks"] == 0
        assert body["total_hours"] == 0
        assert body["hours_per_week"] == 10

    @pytest.mark.asyncio
    async def test_the_route_needs_both_ids(self, client):
        response = await client.get(URL, params={"resume_id": "r1"})

        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_it_needs_a_sign_in(self, scenario):
        app.dependency_overrides.pop(get_current_user, None)
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            response = await ac.get(URL, params=PARAMS)

        assert response.status_code in (401, 403)
