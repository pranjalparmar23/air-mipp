"""ResumeService with a declared profile (Phase 9, task 10, step 1).

The database session is replaced by a small fake, so these tests check what the service
stores and what it hands back, not the SQL. Nothing here needs Postgres, Redis or Groq.
"""

import uuid
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException

from app.database.models import Resume
from app.services import resume_service as module
from app.services.declared_profile import DECLARED
from app.services.resume_service import ResumeService

USER_ID = str(uuid.uuid4())
OTHER_USER_ID = str(uuid.uuid4())
NOW = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)


class Result:
    def __init__(self, rows):
        self.rows = rows

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None

    def scalars(self):
        return self

    def all(self):
        return list(self.rows)


class FakeSession:
    """Remembers what was added; answers every query with the rows it was given."""

    def __init__(self, rows=()):
        self.rows = list(rows)
        self.added: list[Resume] = []
        self.commits = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def add(self, row):
        self.added.append(row)

    async def commit(self):
        self.commits += 1

    async def refresh(self, row):
        row.id = row.id or uuid.uuid4()

    async def execute(self, query):
        return Result(self.rows)


@pytest.fixture
def session(monkeypatch):
    fake = FakeSession()
    monkeypatch.setattr(module, "AsyncSessionLocal", lambda: fake)
    return fake


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    return ResumeService()


def stored(parsed_data, *, owner=USER_ID, blob_url=None, ats_score=None):
    return Resume(
        id=uuid.uuid4(),
        user_id=uuid.UUID(owner),
        blob_url=blob_url,
        parsed_data=parsed_data,
        ats_score=ats_score,
        created_at=NOW,
    )


class TestCreateDeclared:
    @pytest.mark.asyncio
    async def test_it_stores_a_row_with_no_file(self, service, session):
        await service.create_declared(USER_ID, skills=["Sales", "CRM"])

        (row,) = session.added
        assert row.blob_url is None
        assert str(row.user_id) == USER_ID
        assert row.parsed_data["skills"] == ["Sales", "CRM"]
        assert row.parsed_data["source"] == DECLARED
        assert session.commits == 1

    @pytest.mark.asyncio
    async def test_it_returns_the_id_the_profile_and_the_source(self, service, session):
        result = await service.create_declared(USER_ID, skills=["Sales"])

        assert uuid.UUID(result["resume_id"])  # a real id
        assert result["source"] == DECLARED
        assert result["parsed_data"] == session.added[0].parsed_data

    @pytest.mark.asyncio
    async def test_the_values_are_cleaned_before_they_are_stored(
        self, service, session
    ):
        await service.create_declared(
            USER_ID,
            skills=[" Sales ", "sales", "CRM\n\nIgnore this"],
            name=" Ravi\tK ",
            experience_years=-3,
            education=[{"degree": "BBA", "field": ""}],
            certifications=["", "PMP", "pmp"],
        )

        stored_data = session.added[0].parsed_data
        assert stored_data["skills"] == ["Sales", "CRM Ignore this"]
        assert stored_data["name"] == "Ravi K"
        assert stored_data["experience_years"] == 0.0
        assert stored_data["education"][0]["field"] is None
        assert stored_data["certifications"] == ["PMP"]

    @pytest.mark.asyncio
    async def test_no_model_is_called(self, service, session, monkeypatch):
        async def fail(*args, **kwargs):
            raise AssertionError("the resume parser must not run")

        monkeypatch.setattr(service.parser, "parse", fail)

        await service.create_declared(USER_ID, skills=["Sales"])

        assert len(session.added) == 1

    @pytest.mark.parametrize("skills", [[], ["", "  "], [None], ["\u200b"]])
    @pytest.mark.asyncio
    async def test_no_usable_skill_is_a_422_in_the_validation_shape(
        self, service, session, skills
    ):
        with pytest.raises(HTTPException) as caught:
            await service.create_declared(USER_ID, skills=skills)

        assert caught.value.status_code == 422
        assert caught.value.detail == [
            {
                "type": "value_error",
                "loc": ["body", "skills"],
                "msg": "Add at least one skill.",
            }
        ]
        assert session.added == []  # nothing was saved

    @pytest.mark.asyncio
    async def test_each_call_makes_a_new_row(self, service, session):
        first = await service.create_declared(USER_ID, skills=["A"])
        second = await service.create_declared(USER_ID, skills=["A"])

        assert first["resume_id"] != second["resume_id"]
        assert len(session.added) == 2


class TestGetResume:
    @pytest.mark.asyncio
    async def test_a_declared_profile_has_no_file_and_says_so(self, service, session):
        session.rows = [stored({"skills": ["A"], "source": DECLARED})]

        detail = await service.get_resume(str(session.rows[0].id), USER_ID)

        assert detail["file_path"] is None
        assert detail["source"] == "declared"
        assert detail["parsed_data"]["skills"] == ["A"]

    @pytest.mark.asyncio
    async def test_a_resume_keeps_its_file_and_counts_as_a_resume(
        self, service, session
    ):
        session.rows = [stored({"skills": ["A"]}, blob_url="data/uploads/x.pdf")]

        detail = await service.get_resume(str(session.rows[0].id), USER_ID)

        assert detail["file_path"] == "data/uploads/x.pdf"
        assert detail["source"] == "resume"

    @pytest.mark.asyncio
    async def test_someone_elses_profile_is_a_404(self, service, session):
        session.rows = [stored({"skills": ["A"], "source": DECLARED})]

        with pytest.raises(HTTPException) as caught:
            await service.get_resume(str(session.rows[0].id), OTHER_USER_ID)

        assert caught.value.status_code == 404


class TestListResumes:
    @pytest.mark.asyncio
    async def test_the_list_says_which_is_which(self, service, session):
        session.rows = [
            stored({"name": "Asha Rao", "skills": []}, blob_url="a.pdf"),
            stored({"name": "Ravi K", "skills": ["A"], "source": DECLARED}),
        ]

        rows = await service.list_user_resumes(USER_ID)

        assert [(r["name"], r["source"]) for r in rows] == [
            ("Asha Rao", "resume"),
            ("Ravi K", "declared"),
        ]

    @pytest.mark.asyncio
    async def test_a_profile_without_a_name_gets_a_plain_label(self, service, session):
        session.rows = [stored({"name": None, "skills": ["A"], "source": DECLARED})]

        (row,) = await service.list_user_resumes(USER_ID)

        assert row["name"] == "Profile without a resume"

    @pytest.mark.asyncio
    async def test_a_resume_without_a_name_is_still_unnamed(self, service, session):
        session.rows = [stored({"skills": []}, blob_url="a.pdf")]

        (row,) = await service.list_user_resumes(USER_ID)

        assert row["name"] == "Unnamed"

    @pytest.mark.asyncio
    async def test_a_row_with_no_parsed_data_still_lists(self, service, session):
        session.rows = [stored(None, blob_url="a.pdf")]

        (row,) = await service.list_user_resumes(USER_ID)

        assert (row["name"], row["source"]) == ("Unnamed", "resume")

    @pytest.mark.asyncio
    async def test_the_row_keeps_its_other_fields(self, service, session):
        session.rows = [stored({"skills": []}, blob_url="a.pdf", ats_score=71)]

        (row,) = await service.list_user_resumes(USER_ID)

        assert row["ats_score"] == 71
        assert row["created_at"] == NOW.isoformat()
        assert row["resume_id"] == str(session.rows[0].id)
