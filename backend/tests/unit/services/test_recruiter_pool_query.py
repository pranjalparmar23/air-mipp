"""The recruiter's candidate pool leaves declared profiles out (Phase 9, task 10, step 1).

A profile a candidate typed has no file and its skills are not checked, so the pool must
neither rank it nor let it hide an uploaded resume. The queries are built by two methods
that need no database, so they are checked two ways: the SQL they make for Postgres, and
their answers on an in-memory SQLite database (the NULL handling is the same there).
"""

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.database.models import Resume, User
from app.database.postgres import Base
from app.services.declared_profile import DECLARED
from app.services.recruiter_service import RecruiterService

BASE = datetime(2026, 12, 1, 9, 0)


def sql(query) -> str:
    return str(query.compile(dialect=postgresql.dialect()))


class TestTheSqlForPostgres:
    def test_the_pool_leaves_declared_profiles_out_twice(self):
        text = sql(RecruiterService._pool_query(10))

        # Once where the latest resume per user is picked, once on the rows themselves
        assert text.count("->>") == 2
        assert text.count("IS DISTINCT FROM") == 2

    def test_the_one_candidate_query_leaves_them_out(self):
        text = sql(RecruiterService._resume_query(uuid.uuid4()))

        assert text.count("->>") == 1
        assert text.count("IS DISTINCT FROM") == 1

    def test_the_word_compared_with_is_declared(self):
        compiled = RecruiterService._pool_query(10).compile(
            dialect=postgresql.dialect()
        )

        assert "source" in compiled.params.values()
        assert DECLARED in compiled.params.values()

    def test_it_is_not_an_ordinary_not_equal(self):
        # `!=` gives NULL for a row with no `source` key, and a NULL drops the row
        assert "!=" not in sql(RecruiterService._pool_query(10))

    def test_the_headroom_and_the_candidate_filter_are_unchanged(self):
        text = sql(RecruiterService._pool_query(7))

        assert "users.role" in text
        assert "ORDER BY resumes.created_at DESC" in text
        assert compiled_limit(RecruiterService._pool_query(7)) == 14


def compiled_limit(query) -> int:
    return query.compile(dialect=postgresql.dialect()).params["param_3"]


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[User.__table__, Resume.__table__])
    with Session(engine) as session:
        yield session
    engine.dispose()


def add_user(db, role="candidate") -> uuid.UUID:
    user = User(
        id=uuid.uuid4(),
        email=f"{uuid.uuid4()}@example.com",
        hashed_password="x",
        role=role,
        created_at=BASE,
    )
    db.add(user)
    db.commit()
    return user.id


def add_resume(db, user_id, parsed, *, hours=0, blob_url="a.pdf") -> uuid.UUID:
    row = Resume(
        id=uuid.uuid4(),
        user_id=user_id,
        blob_url=blob_url,
        parsed_data=parsed,
        created_at=BASE + timedelta(hours=hours),
    )
    db.add(row)
    db.commit()
    return row.id


def pool(db, limit=10) -> list[uuid.UUID]:
    rows = db.execute(RecruiterService._pool_query(limit)).scalars().all()
    return [r.id for r in rows]


def one(db, user_id):
    row = db.execute(RecruiterService._resume_query(user_id)).scalars().first()
    return row.id if row else None


DECLARED_DATA = {"skills": ["A"], "source": DECLARED}
RESUME_DATA = {"skills": ["Python"]}


class TestThePool:
    def test_an_uploaded_resume_is_in_the_pool(self, db):
        user = add_user(db)
        resume = add_resume(db, user, RESUME_DATA)

        assert pool(db) == [resume]

    def test_a_declared_profile_is_not(self, db):
        user = add_user(db)
        add_resume(db, user, DECLARED_DATA, blob_url=None)

        assert pool(db) == []

    def test_a_newer_declared_profile_does_not_hide_the_resume(self, db):
        user = add_user(db)
        resume = add_resume(db, user, RESUME_DATA, hours=0)
        add_resume(db, user, DECLARED_DATA, hours=5, blob_url=None)

        assert pool(db) == [resume]

    def test_a_declared_profile_with_the_same_time_does_not_get_in(self, db):
        user = add_user(db)
        resume = add_resume(db, user, RESUME_DATA, hours=1)
        add_resume(db, user, DECLARED_DATA, hours=1, blob_url=None)

        assert pool(db) == [resume]

    def test_the_newest_resume_still_wins_over_an_older_one(self, db):
        user = add_user(db)
        add_resume(db, user, RESUME_DATA, hours=0)
        newest = add_resume(db, user, RESUME_DATA, hours=3)

        assert pool(db) == [newest]

    def test_a_row_with_no_source_key_counts_as_a_resume(self, db):
        user = add_user(db)
        resume = add_resume(db, user, {"name": "Old row"})

        assert pool(db) == [resume]

    def test_a_row_with_no_parsed_data_counts_as_a_resume(self, db):
        user = add_user(db)
        resume = add_resume(db, user, None)

        assert pool(db) == [resume]

    def test_a_parse_failure_row_counts_as_a_resume(self, db):
        user = add_user(db)
        resume = add_resume(db, user, {"skills": [], "_parse_error": True})

        assert pool(db) == [resume]

    def test_users_are_kept_apart(self, db):
        with_resume = add_user(db)
        only_declared = add_user(db)
        resume = add_resume(db, with_resume, RESUME_DATA)
        add_resume(db, only_declared, DECLARED_DATA, blob_url=None)

        assert pool(db) == [resume]

    def test_a_recruiter_account_is_still_left_out(self, db):
        recruiter = add_user(db, role="recruiter")
        add_resume(db, recruiter, RESUME_DATA)

        assert pool(db) == []


class TestOneCandidate:
    def test_the_resume_is_found(self, db):
        user = add_user(db)
        resume = add_resume(db, user, RESUME_DATA)

        assert one(db, user) == resume

    def test_a_declared_profile_alone_is_not_found(self, db):
        user = add_user(db)
        add_resume(db, user, DECLARED_DATA, blob_url=None)

        assert one(db, user) is None

    def test_the_newer_declared_profile_does_not_replace_the_resume(self, db):
        user = add_user(db)
        resume = add_resume(db, user, RESUME_DATA, hours=0)
        add_resume(db, user, DECLARED_DATA, hours=9, blob_url=None)

        assert one(db, user) == resume

    def test_the_newest_resume_wins(self, db):
        user = add_user(db)
        add_resume(db, user, RESUME_DATA, hours=0)
        newest = add_resume(db, user, RESUME_DATA, hours=2)

        assert one(db, user) == newest
