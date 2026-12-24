"""Route-level tests for the interview set-up lists (Phase 9, task 8, step 2):
GET /api/candidate/interview/options and GET /api/candidate/interview/suggest.

They go through the real app, so they see what the response models keep and drop, the
sign-in, and above all the order of the routes: `/interview/{session_id}` takes any text
as an id, so a list route that came after it would be answered as a missing session.
Nothing here needs a database, Redis or a model: the routes read only the registries.
"""

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.middleware import rate_limit
from app.middleware.auth import get_current_user
from app.services.interview_options import build_options
from app.services.interview_service import InterviewService

OPTIONS = "/api/candidate/interview/options"
SUGGEST = "/api/candidate/interview/suggest"
SESSION = "/api/candidate/interview/{session_id}"
NOBODY = {"role_family": None, "level": None}


@pytest_asyncio.fixture
async def client():
    """The real app, signed in. InterviewService is never built: if a list route ever
    asked for it, the fixture would fail the test."""
    rate_limit._request_counts.clear()
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "00000000-0000-0000-0000-000000000001",
        "email": "candidate@example.com",
        "role": "candidate",
    }

    def never():
        raise AssertionError("a list route must not use the interview service")

    app.dependency_overrides[InterviewService] = never
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            yield ac
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(InterviewService, None)
        rate_limit._request_counts.clear()


class TestOptionsRoute:
    @pytest.mark.asyncio
    async def test_it_answers_with_the_options(self, client):
        response = await client.get(OPTIONS)

        assert response.status_code == 200
        assert response.json() == build_options()

    @pytest.mark.asyncio
    async def test_it_is_not_taken_for_a_session(self, client):
        response = await client.get(OPTIONS)

        assert response.status_code == 200
        assert "not found" not in response.text.lower()
        assert set(response.json()) == {
            "families",
            "levels",
            "interview_types",
            "languages",
            "defaults",
        }

    @pytest.mark.asyncio
    async def test_the_response_keeps_every_field(self, client):
        """FastAPI drops, without a word, what the response model lacks."""
        body = (await client.get(OPTIONS)).json()

        assert set(body["families"][0]) == {
            "id",
            "label",
            "track",
            "description",
            "example_roles",
        }
        assert set(body["levels"][0]) == {"id", "label", "years_min", "years_max"}
        assert set(body["interview_types"][0]) == {
            "id",
            "label",
            "description",
            "delivery",
            "focus",
            "minutes",
            "questions",
            "recommended_families",
            "recommended_levels",
        }
        assert set(body["interview_types"][0]["questions"]) == {
            "minimum",
            "default",
            "maximum",
        }
        assert body["languages"] == [{"id": "en", "label": "English"}]
        assert body["defaults"]["interview_type"] == "general"
        assert body["levels"][-1]["years_max"] is None

    @pytest.mark.asyncio
    async def test_it_offers_twelve_families_six_levels_and_eight_types(self, client):
        body = (await client.get(OPTIONS)).json()

        assert len(body["families"]) == 12
        assert len(body["levels"]) == 6
        assert len(body["interview_types"]) == 8

    @pytest.mark.asyncio
    async def test_it_needs_a_signed_in_user(self, client):
        app.dependency_overrides.pop(get_current_user)

        response = await client.get(OPTIONS)

        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_a_bad_token_is_refused(self, client):
        app.dependency_overrides.pop(get_current_user)

        response = await client.get(
            OPTIONS, headers={"Authorization": "Bearer nonsense"}
        )

        assert response.status_code in (401, 403)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
    async def test_it_can_only_be_read(self, client, method):
        response = await getattr(client, method)(OPTIONS)

        assert response.status_code == 405


class TestSuggestRoute:
    @pytest.mark.asyncio
    async def test_it_suggests_a_family_and_a_level(self, client):
        response = await client.get(SUGGEST, params={"role": "Sr Sales Manager"})

        assert response.status_code == 200
        assert response.json() == {
            "role_family": {"id": "sales", "label": "Sales and business development"},
            "level": {"id": "senior", "label": "Senior"},
        }

    @pytest.mark.asyncio
    async def test_it_suggests_one_part_when_the_text_says_one(self, client):
        family_only = (await client.get(SUGGEST, params={"role": "Teacher"})).json()
        level_only = (await client.get(SUGGEST, params={"role": "intern"})).json()

        assert family_only["role_family"]["id"] == "education"
        assert family_only["level"] is None
        assert level_only["role_family"] is None
        assert level_only["level"]["id"] == "intern"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("role", ["", "   ", "xyzzy", "Business Analyst"])
    async def test_it_suggests_nothing_when_the_text_does_not_say(self, client, role):
        response = await client.get(SUGGEST, params={"role": role})

        assert response.status_code == 200
        assert response.json() == NOBODY

    @pytest.mark.asyncio
    async def test_it_suggests_nothing_when_no_role_is_sent(self, client):
        response = await client.get(SUGGEST)

        assert response.status_code == 200
        assert response.json() == NOBODY

    @pytest.mark.asyncio
    async def test_a_hundred_characters_are_allowed_and_one_more_is_not(self, client):
        allowed = await client.get(SUGGEST, params={"role": "a" * 100})
        refused = await client.get(SUGGEST, params={"role": "a" * 101})

        assert allowed.status_code == 200
        assert refused.status_code == 422
        assert refused.json()["detail"][0]["loc"] == ["query", "role"]

    @pytest.mark.asyncio
    async def test_it_is_not_taken_for_a_session(self, client):
        response = await client.get(SUGGEST, params={"role": "Teacher"})

        assert response.status_code == 200
        assert "not found" not in response.text.lower()

    @pytest.mark.asyncio
    async def test_it_needs_a_signed_in_user(self, client):
        app.dependency_overrides.pop(get_current_user)

        response = await client.get(SUGGEST, params={"role": "Teacher"})

        assert response.status_code == 401

    @pytest.mark.asyncio
    @pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
    async def test_it_can_only_be_read(self, client, method):
        response = await getattr(client, method)(SUGGEST)

        assert response.status_code == 405


class TestRouteOrder:
    def _paths(self):
        # The order the API page lists the routes in is the order they are tried in.
        return list(app.openapi()["paths"])

    def test_the_lists_come_before_the_session_route(self):
        paths = self._paths()

        assert paths.index(OPTIONS) < paths.index(SESSION)
        assert paths.index(SUGGEST) < paths.index(SESSION)

    @pytest.mark.asyncio
    async def test_a_session_id_still_reaches_the_session_route(self, client):
        """The ids of real sessions are not touched by the new routes: they are looked
        up as sessions, which here means the (unused) service."""
        app.dependency_overrides[InterviewService] = lambda: _MissingSessions()

        response = await client.get("/api/candidate/interview/not-an-option")

        assert response.status_code == 404


class _MissingSessions:
    async def get_session(self, session_id, user_id):
        from fastapi import HTTPException

        raise HTTPException(404, "Interview session not found.")


class TestOpenApi:
    @pytest.mark.asyncio
    async def test_both_routes_are_described(self, client):
        schema = app.openapi()

        for path in (OPTIONS, SUGGEST):
            assert "get" in schema["paths"][path]
        names = schema["components"]["schemas"]
        for name in (
            "InterviewOptionsResponse",
            "InterviewSuggestionResponse",
            "InterviewTypeOption",
            "InterviewFamilyOption",
            "InterviewLevelOption",
        ):
            assert name in names, name

    @pytest.mark.asyncio
    async def test_every_part_of_the_options_is_required(self, client):
        """A part that is optional in the schema could be left out without anyone noticing."""
        names = app.openapi()["components"]["schemas"]

        assert set(names["InterviewOptionsResponse"]["required"]) == {
            "families",
            "levels",
            "interview_types",
            "languages",
            "defaults",
        }
        assert set(names["InterviewTypeOption"]["required"]) >= {
            "id",
            "label",
            "minutes",
            "questions",
        }
        assert "years_max" not in names["InterviewLevelOption"].get("required", [])
