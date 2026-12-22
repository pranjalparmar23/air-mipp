"""Route-level tests for the interview endpoints.

The service tests call InterviewService directly, so they cannot see what the route
does to its answer: FastAPI keeps only the fields of the route's `response_model` and
drops the rest without any error. These tests go through the real app, so a field the
service returns but the response model lacks shows up here.

The service itself is real, with its Postgres and Redis access replaced by in-memory
fakes, so what is saved by POST /interview/start is what GET /interview/{id} reads.
"""

import uuid

import pytest
import pytest_asyncio
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.agents.shared.memory_agent import MemoryAgent
from app.main import app
from app.middleware.auth import get_current_user
from app.services.interview_config import default_config
from app.services.interview_service import CLOSING_MESSAGE, InterviewService
from tests.unit.agents.test_memory_agent import FakeRedis
from tests.unit.services.test_interview_service import NOTICE, SOURCE, FakeInterviewer

USER_ID = str(uuid.uuid4())
OTHER_USER_ID = str(uuid.uuid4())
START = {"company": "Amazon", "role": "Backend Engineer"}


def _make_service(monkeypatch) -> InterviewService:
    """A real InterviewService whose storage lives in memory."""
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    service = InterviewService()
    service.interviewer = FakeInterviewer()
    redis = FakeRedis()
    service.memory_factory = lambda sid: MemoryAgent(sid, client=redis)
    rows: dict[uuid.UUID, dict] = {}
    service.rows = rows  # exposed for assertions

    async def create_row(
        session_id,
        user_id,
        company,
        role,
        history,
        sources=None,
        notice=None,
        config=None,
    ):
        rows[session_id] = {
            "id": session_id,
            "user_id": str(user_id),
            "company": company,
            "role": role,
            "history": list(history),
            "feedback": None,
            "sources": list(sources or []),
            "notice": notice,
            "config": config,
        }

    async def get_row(session_id, user_id):
        try:
            row = rows.get(uuid.UUID(session_id))
        except ValueError:
            row = None
        if row is None or row["user_id"] != str(user_id):
            raise HTTPException(404, "Interview session not found.")
        return {k: v for k, v in row.items() if k != "user_id"}

    async def save_history(session_id, history):
        rows[session_id]["history"] = list(history)

    service._create_row = create_row
    service._get_row = get_row
    service._save_history = save_history
    return service


@pytest.fixture
def service(monkeypatch):
    return _make_service(monkeypatch)


@pytest_asyncio.fixture
async def client(service):
    """The real app, signed in as USER_ID, using the in-memory service."""
    app.dependency_overrides[InterviewService] = lambda: service
    app.dependency_overrides[get_current_user] = lambda: {
        "id": USER_ID,
        "email": "candidate@example.com",
        "role": "candidate",
    }
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
    finally:
        app.dependency_overrides.pop(InterviewService, None)
        app.dependency_overrides.pop(get_current_user, None)


async def _start(client) -> dict:
    response = await client.post("/api/candidate/interview/start", json=START)
    assert response.status_code == 200, response.text
    return response.json()


class TestStartRoute:
    @pytest.mark.asyncio
    async def test_returns_the_sources(self, client, service):
        service.interviewer = FakeInterviewer(sources=[SOURCE])

        body = await _start(client)

        assert body["sources"] == [SOURCE]
        assert body["notice"] is None

    @pytest.mark.asyncio
    async def test_returns_the_notice(self, client, service):
        service.interviewer = FakeInterviewer(notice=NOTICE)

        body = await _start(client)

        assert body["sources"] == []
        assert body["notice"] == NOTICE


class TestSessionRoute:
    @pytest.mark.asyncio
    async def test_returns_the_saved_sources(self, client, service):
        service.interviewer = FakeInterviewer(sources=[SOURCE])
        started = await _start(client)

        response = await client.get(f"/api/candidate/interview/{started['session_id']}")

        assert response.status_code == 200
        body = response.json()
        assert body["sources"] == [SOURCE]
        assert body["notice"] is None

    @pytest.mark.asyncio
    async def test_returns_the_saved_notice(self, client, service):
        service.interviewer = FakeInterviewer(notice=NOTICE)
        started = await _start(client)

        body = (
            await client.get(f"/api/candidate/interview/{started['session_id']}")
        ).json()

        assert body["sources"] == []
        assert body["notice"] == NOTICE

    @pytest.mark.asyncio
    async def test_a_session_with_nothing_saved_still_has_both_fields(self, client):
        started = await _start(client)

        body = (
            await client.get(f"/api/candidate/interview/{started['session_id']}")
        ).json()

        assert body["sources"] == []
        assert body["notice"] is None

    @pytest.mark.asyncio
    async def test_no_field_the_service_returns_is_dropped_by_the_route(
        self, client, service
    ):
        """Guards the whole class of bug: a field added to the service but not to the
        response model is removed by FastAPI without any error."""
        service.interviewer = FakeInterviewer(sources=[SOURCE], notice=NOTICE)
        started = await _start(client)
        session_id = started["session_id"]

        from_service = await service.get_session(session_id, USER_ID)
        from_route = (await client.get(f"/api/candidate/interview/{session_id}")).json()

        assert set(from_service) <= set(from_route)

    @pytest.mark.asyncio
    async def test_someone_elses_session_is_not_found(self, client, service):
        started = await _start(client)
        app.dependency_overrides[get_current_user] = lambda: {
            "id": OTHER_USER_ID,
            "email": "other@example.com",
            "role": "candidate",
        }

        response = await client.get(f"/api/candidate/interview/{started['session_id']}")

        assert response.status_code == 404


# ── How the interview is set up (Phase 9, task 5, step 3) ────────────────────

START_URL = "/api/candidate/interview/start"


def _errors(response) -> list[dict]:
    assert response.status_code == 422, response.text
    return response.json()["detail"]


class TestStartWithAConfig:
    @pytest.mark.asyncio
    async def test_the_old_request_is_the_default_interview(self, client):
        body = await _start(client)

        assert body["config"] == default_config().describe()
        assert body["max_questions"] == 6

    @pytest.mark.asyncio
    async def test_the_choices_come_back_resolved(self, client):
        response = await client.post(
            START_URL,
            json={
                **START,
                "role_family": "Software Engineering",
                "level": "Sr",
                "interview_type": "HR round",
                "max_questions": 4,
                "language": "en-GB",
                "voice": True,
            },
        )

        assert response.status_code == 200, response.text
        config = response.json()["config"]
        assert config["role_family"] == "software-engineering"
        assert config["level"] == "senior"
        assert config["interview_type"] == "behavioral"
        assert config["interview_type_label"] == "Behavioural / HR interview"
        assert config["max_questions"] == 4
        assert config["language"] == "en"
        assert config["voice"] is True
        assert response.json()["max_questions"] == 4

    @pytest.mark.asyncio
    async def test_the_session_reads_back_the_same_config(self, client):
        started = (
            await client.post(
                START_URL,
                json={**START, "interview_type": "panel", "level": "lead"},
            )
        ).json()

        response = await client.get(f"/api/candidate/interview/{started['session_id']}")

        assert response.status_code == 200
        assert response.json()["config"] == started["config"]
        assert response.json()["max_questions"] == started["max_questions"]

    @pytest.mark.asyncio
    async def test_a_start_without_a_company_works(self, client, service):
        response = await client.post(START_URL, json={"role": "Marketing Manager"})

        assert response.status_code == 200, response.text
        session = await client.get(
            f"/api/candidate/interview/{response.json()['session_id']}"
        )
        assert session.json()["company"] == ""
        assert session.json()["role"] == "Marketing Manager"

    @pytest.mark.asyncio
    async def test_a_short_interview_can_be_answered_to_the_end(self, client):
        started = (
            await client.post(
                START_URL,
                json={**START, "interview_type": "technical", "max_questions": 3},
            )
        ).json()
        url = f"/api/candidate/interview/{started['session_id']}/respond"

        answers = [
            await client.post(url, json={"response": "An answer"}) for _ in range(3)
        ]

        assert [a.status_code for a in answers] == [200, 200, 200]
        assert [a.json()["session_complete"] for a in answers] == [False, False, True]
        assert answers[-1].json()["question"] == CLOSING_MESSAGE
        assert answers[-1].json()["max_questions"] == 3
        extra = await client.post(url, json={"response": "One more"})
        assert extra.status_code == 409


class TestABadChoice:
    @pytest.mark.asyncio
    async def test_an_unknown_type_is_a_422_that_names_the_field(self, client):
        response = await client.post(
            START_URL, json={**START, "interview_type": "karaoke"}
        )

        (error,) = _errors(response)
        assert error["loc"] == ["body", "interview_type"]
        assert error["type"] == "value_error"
        assert "'karaoke'" in error["msg"]
        assert "technical" in error["msg"]  # what to send instead

    @pytest.mark.asyncio
    async def test_a_type_that_cannot_run_yet_is_a_422(self, client):
        response = await client.post(
            START_URL, json={**START, "interview_type": "aptitude"}
        )

        (error,) = _errors(response)
        assert error["loc"] == ["body", "interview_type"]
        assert "not available yet" in error["msg"]

    @pytest.mark.asyncio
    async def test_a_size_outside_the_range_is_a_422(self, client):
        response = await client.post(
            START_URL,
            json={**START, "interview_type": "technical", "max_questions": 99},
        )

        (error,) = _errors(response)
        assert error["loc"] == ["body", "max_questions"]
        assert "99" in error["msg"]

    @pytest.mark.asyncio
    async def test_a_language_that_is_not_available_is_a_422(self, client):
        response = await client.post(START_URL, json={**START, "language": "hi"})

        (error,) = _errors(response)
        assert error["loc"] == ["body", "language"]
        assert "not available yet" in error["msg"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("field", ["role_family", "level"])
    async def test_an_unknown_family_or_level_is_a_422(self, client, field):
        response = await client.post(START_URL, json={**START, field: "nonsense"})

        (error,) = _errors(response)
        assert error["loc"] == ["body", field]

    @pytest.mark.asyncio
    async def test_a_value_of_the_wrong_kind_is_the_usual_validation_error(
        self, client
    ):
        response = await client.post(START_URL, json={**START, "voice": "yes"})

        errors = _errors(response)
        assert errors[0]["loc"] == ["body", "voice"]

    @pytest.mark.asyncio
    async def test_nothing_is_started_or_saved(self, client, service):
        response = await client.post(
            START_URL, json={**START, "interview_type": "karaoke"}
        )

        assert response.status_code == 422
        assert service.rows == {}
        assert service.interviewer.start_calls == []

    @pytest.mark.asyncio
    async def test_a_blank_company_is_still_refused(self, client):
        response = await client.post(START_URL, json={"company": " ", "role": "SWE"})

        assert _errors(response)[0]["loc"] == ["body", "company"]

    @pytest.mark.asyncio
    async def test_a_missing_role_is_still_refused(self, client):
        response = await client.post(START_URL, json={"company": "Amazon"})

        assert _errors(response)[0]["loc"] == ["body", "role"]

    @pytest.mark.asyncio
    async def test_a_good_request_after_a_bad_one_works(self, client):
        await client.post(START_URL, json={**START, "interview_type": "karaoke"})

        body = await _start(client)

        assert body["config"]["interview_type"] == "general"
