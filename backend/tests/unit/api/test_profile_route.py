"""POST /api/candidate/profile and the resume routes that now carry `source`
(Phase 9, task 10, step 1).

They go through the real app, so they see what the request model accepts and refuses and
what the response models keep. The resume service is replaced by a stub that records what
the route passes it, so nothing here needs a database, Redis or Groq.
"""

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.middleware import rate_limit
from app.middleware.auth import get_current_user
from app.services.resume_service import ResumeService

URL = "/api/candidate/profile"
USER_ID = "00000000-0000-0000-0000-000000000001"


class StubResumes:
    def __init__(self):
        self.created: list[tuple] = []
        self.detail = {
            "resume_id": "r1",
            "parsed_data": {"skills": ["A"], "source": "declared"},
            "file_path": None,
            "source": "declared",
            "ats_score": None,
            "created_at": "2026-12-25T10:00:00",
        }
        self.listing = [
            {
                "resume_id": "r1",
                "name": "Profile without a resume",
                "source": "declared",
                "ats_score": None,
                "created_at": "2026-12-25T10:00:00",
            },
            {
                "resume_id": "r2",
                "name": "Asha Rao",
                "ats_score": 70,
                "created_at": "2026-12-24T10:00:00",
            },
        ]

    async def create_declared(self, user_id, **fields):
        self.created.append((user_id, fields))
        return {
            "resume_id": "r-new",
            "parsed_data": {"skills": fields["skills"], "source": "declared"},
            "source": "declared",
        }

    async def get_resume(self, resume_id, user_id):
        return self.detail

    async def list_user_resumes(self, user_id):
        return self.listing


@pytest.fixture
def stub():
    return StubResumes()


@pytest_asyncio.fixture
async def client(stub):
    rate_limit._request_counts.clear()
    app.dependency_overrides[get_current_user] = lambda: {
        "id": USER_ID,
        "email": "candidate@example.com",
        "role": "candidate",
    }
    app.dependency_overrides[ResumeService] = lambda: stub
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            yield ac
    finally:
        for dep in (get_current_user, ResumeService):
            app.dependency_overrides.pop(dep, None)
        rate_limit._request_counts.clear()


class TestCreate:
    @pytest.mark.asyncio
    async def test_a_skill_alone_is_enough(self, client, stub):
        response = await client.post(URL, json={"skills": ["Excel"]})

        assert response.status_code == 201
        assert response.json() == {
            "resume_id": "r-new",
            "parsed_data": {"skills": ["Excel"], "source": "declared"},
            "source": "declared",
        }

    @pytest.mark.asyncio
    async def test_the_service_gets_the_caller_and_the_fields(self, client, stub):
        await client.post(
            URL,
            json={
                "skills": ["Triage", "BLS"],
                "name": "Asha Rao",
                "experience_years": 1.5,
                "education": [{"institution": "AIIMS", "degree": "BSc Nursing"}],
                "certifications": ["BLS"],
            },
        )

        ((user_id, fields),) = stub.created
        assert user_id == USER_ID
        assert fields == {
            "skills": ["Triage", "BLS"],
            "name": "Asha Rao",
            "experience_years": 1.5,
            "education": [
                {"institution": "AIIMS", "degree": "BSc Nursing", "field": None}
            ],
            "certifications": ["BLS"],
        }

    @pytest.mark.asyncio
    async def test_the_defaults_are_a_fresher_with_nothing_else(self, client, stub):
        await client.post(URL, json={"skills": ["Excel"]})

        ((_, fields),) = stub.created
        assert fields["name"] is None
        assert fields["experience_years"] == 0
        assert fields["education"] == []
        assert fields["certifications"] == []

    @pytest.mark.asyncio
    async def test_the_owner_is_the_token_not_the_body(self, client, stub):
        await client.post(
            URL, json={"skills": ["Excel"], "user_id": "someone-else", "source": "x"}
        )

        ((user_id, fields),) = stub.created
        assert user_id == USER_ID
        assert "user_id" not in fields and "source" not in fields


class TestValidation:
    @pytest.mark.parametrize(
        "body",
        [
            {},
            {"skills": []},
            {"skills": "Excel"},
            {"skills": [5]},
            {"skills": [None]},
            {"skills": ["A"] * 41},
            {"skills": ["x" * 61]},
            {"skills": ["A"], "name": "n" * 101},
            {"skills": ["A"], "experience_years": -1},
            {"skills": ["A"], "experience_years": 61},
            {"skills": ["A"], "experience_years": "lots"},
            {"skills": ["A"], "experience_years": "2"},  # a number, not text
            {"skills": ["A"], "experience_years": True},  # and not true or false
            {"skills": ["A"], "experience_years": None},
            {"skills": ["A"], "education": [{}] * 6},
            {"skills": ["A"], "education": ["BA"]},
            {"skills": ["A"], "education": [{"degree": "d" * 101}]},
            {"skills": ["A"], "certifications": ["c"] * 21},
            {"skills": ["A"], "certifications": ["c" * 101]},
            {"skills": ["A"], "certifications": "BLS"},
        ],
    )
    @pytest.mark.asyncio
    async def test_a_bad_body_is_a_422_and_saves_nothing(self, client, stub, body):
        response = await client.post(URL, json=body)

        assert response.status_code == 422
        assert stub.created == []

    @pytest.mark.parametrize(
        "body",
        [
            {"skills": ["A"] * 40},
            {"skills": ["x" * 60]},
            {"skills": ["A"], "experience_years": 0},
            {"skills": ["A"], "experience_years": 60},
            {"skills": ["A"], "education": [{}] * 5},
            {"skills": ["A"], "certifications": ["c"] * 20},
            {"skills": ["A"], "certifications": ["c" * 100]},
            {"skills": ["A"], "name": "n" * 100},
        ],
    )
    @pytest.mark.asyncio
    async def test_the_limits_themselves_are_allowed(self, client, stub, body):
        assert (await client.post(URL, json=body)).status_code == 201

    @pytest.mark.asyncio
    async def test_the_error_names_the_field(self, client):
        response = await client.post(URL, json={"skills": []})

        (error,) = response.json()["detail"]
        assert error["loc"] == ["body", "skills"]


class TestAccess:
    @pytest.mark.asyncio
    async def test_a_caller_with_no_token_is_refused(self, stub):
        app.dependency_overrides[ResumeService] = lambda: stub
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as ac:
                response = await ac.post(URL, json={"skills": ["Excel"]})
        finally:
            app.dependency_overrides.pop(ResumeService, None)

        assert response.status_code == 401
        assert stub.created == []


class TestTheResumeRoutesCarrySource:
    @pytest.mark.asyncio
    async def test_the_detail_of_a_profile_has_no_file(self, client):
        response = await client.get("/api/candidate/resume/r1")

        assert response.status_code == 200
        body = response.json()
        assert body["file_path"] is None
        assert body["source"] == "declared"

    @pytest.mark.asyncio
    async def test_the_detail_of_a_resume_keeps_its_file(self, client, stub):
        stub.detail = {**stub.detail, "file_path": "x.pdf", "source": "resume"}

        body = (await client.get("/api/candidate/resume/r1")).json()

        assert body["file_path"] == "x.pdf"
        assert body["source"] == "resume"

    @pytest.mark.asyncio
    async def test_the_list_says_which_is_which(self, client):
        rows = (await client.get("/api/candidate/resumes")).json()

        assert [(r["name"], r["source"]) for r in rows] == [
            ("Profile without a resume", "declared"),
            ("Asha Rao", "resume"),  # a row with no source is read as a resume
        ]

    @pytest.mark.asyncio
    async def test_the_upload_route_is_not_shadowed(self, client):
        # POST /profile must not catch /resume/... and the reverse
        response = await client.post("/api/candidate/resume/upload")

        assert response.status_code == 422  # no file sent: the upload route answered
