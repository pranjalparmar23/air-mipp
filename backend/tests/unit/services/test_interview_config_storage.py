"""Where an interview's set-up is saved and how the API shapes it (Phase 9, task 5,
step 2): the `config` column, its migration, the start request and the responses.

No database is needed: the model is read for its columns, the migration is run against
a stand-in for alembic, and the schemas are plain pydantic.
"""

import importlib.util
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError
from sqlalchemy import JSON

from app.database.models import InterviewSession
from app.database.schemas import (
    InterviewConfigResponse,
    InterviewSessionResponse,
    InterviewStartRequest,
    InterviewStartResponse,
)
from app.registry import list_interview_types
from app.services.interview_config import build_config, default_config

NEW_REVISION = "b84f1c6d3a29"
PREVIOUS_REVISION = "c9e4a7d12f05"
VERSIONS = Path(__file__).resolve().parents[3] / "alembic" / "versions"
START = {"company": "Amazon", "role": "Backend Engineer"}
CHOICES = {
    "role_family": "sales",
    "level": "senior",
    "interview_type": "panel",
    "max_questions": 5,
    "language": "en",
    "voice": True,
}


def _load_migration(revision: str):
    """Import a migration file with a stand-in for alembic. It only needs `op`."""
    (path,) = VERSIONS.glob(f"{revision}_*.py")
    op = MagicMock()
    spec = importlib.util.spec_from_file_location(f"migration_{revision}", path)
    module = importlib.util.module_from_spec(spec)
    previous = sys.modules.get("alembic")
    sys.modules["alembic"] = MagicMock(op=op)
    try:
        spec.loader.exec_module(module)
    finally:
        if previous is None:
            del sys.modules["alembic"]
        else:
            sys.modules["alembic"] = previous
    return module, op


class TestTheColumn:
    def test_the_session_has_a_nullable_json_config_column(self):
        column = InterviewSession.__table__.columns["config"]
        assert isinstance(column.type, JSON)
        assert column.nullable is True
        # No default and no server default: an old row stays NULL, which the app reads
        # as the default interview.
        assert column.default is None
        assert column.server_default is None

    def test_the_other_columns_are_still_there(self):
        names = set(InterviewSession.__table__.columns.keys())
        assert {
            "id",
            "user_id",
            "company",
            "role",
            "history",
            "feedback",
            "opening_sources",
            "opening_notice",
            "delivery",
            "created_at",
        } <= names


class TestTheMigration:
    def test_it_follows_the_consent_migration(self):
        text = next(VERSIONS.glob(f"{NEW_REVISION}_*.py")).read_text()
        assert f'revision: str = "{NEW_REVISION}"' in text
        assert f'down_revision: Union[str, None] = "{PREVIOUS_REVISION}"' in text

    def test_the_chain_is_unbroken_and_has_one_head(self):
        found = {}
        for path in VERSIONS.glob("*.py"):
            text = path.read_text()
            revision = re.search(r'^revision: str = "(\w+)"', text, re.MULTILINE)
            down = re.search(
                r'^down_revision: .* = (?:"(\w+)"|None)$', text, re.MULTILINE
            )
            assert revision, path.name
            assert revision.group(1) not in found, f"{path.name}: revision used twice"
            found[revision.group(1)] = down.group(1) if down else None

        parents = [p for p in found.values() if p is not None]
        assert all(p in found for p in parents), "a migration follows a missing one"
        assert len(parents) == len(set(parents)), "two migrations follow the same one"
        assert sum(1 for p in found.values() if p is None) == 1, "one root"
        heads = set(found) - set(parents)
        assert heads == {NEW_REVISION}

    def test_it_adds_one_nullable_json_column(self):
        module, op = _load_migration(NEW_REVISION)
        module.upgrade()

        assert len(op.add_column.call_args_list) == 1
        table, column = op.add_column.call_args.args
        assert table == "interview_sessions"
        assert column.name == "config"
        assert column.nullable is True
        assert column.type.__class__.__name__ == "JSON"
        op.drop_column.assert_not_called()

    def test_it_drops_the_same_column_when_undone(self):
        module, op = _load_migration(NEW_REVISION)
        module.downgrade()

        op.drop_column.assert_called_once_with("interview_sessions", "config")
        op.add_column.assert_not_called()

    def test_it_matches_the_model(self):
        module, op = _load_migration(NEW_REVISION)
        module.upgrade()
        _, column = op.add_column.call_args.args
        model_column = InterviewSession.__table__.columns["config"]
        assert (column.name, column.nullable) == (
            model_column.name,
            model_column.nullable,
        )
        assert InterviewSession.__tablename__ == "interview_sessions"


class TestTheStartRequest:
    def test_the_old_request_still_works_and_chooses_nothing(self):
        body = InterviewStartRequest(**START)
        assert body.company == "Amazon"
        assert body.role == "Backend Engineer"
        assert set(body.config_choices().values()) == {None}

    def test_the_old_request_is_the_default_interview(self):
        body = InterviewStartRequest(**START)
        assert build_config(**body.config_choices()) == default_config()

    def test_every_choice_is_passed_on_as_sent(self):
        body = InterviewStartRequest(**START, **CHOICES)
        assert body.config_choices() == CHOICES

    def test_the_choices_are_exactly_what_build_config_takes(self):
        body = InterviewStartRequest(**START)
        config = build_config(
            **InterviewStartRequest(**START, **CHOICES).config_choices()
        )
        assert config.role_family == "sales"
        assert config.interview_type == "panel"
        assert config.max_questions == 5
        assert config.voice is True
        assert set(body.config_choices()) == set(CHOICES)

    def test_company_and_role_are_still_trimmed(self):
        body = InterviewStartRequest(company="  Google ", role=" SWE  ")
        assert (body.company, body.role) == ("Google", "SWE")

    def test_the_role_is_required_and_never_blank(self):
        for bad in ({"company": "A", "role": ""}, {"company": "A", "role": "  "}, {}):
            with pytest.raises(ValidationError):
                InterviewStartRequest(**bad)

    @pytest.mark.parametrize("extra", [{}, {"company": None}])
    def test_the_company_may_be_left_out(self, extra):
        body = InterviewStartRequest(role="SWE", **extra)
        assert body.company is None

    @pytest.mark.parametrize("company", ["", "  ", "\t"])
    def test_a_blank_company_is_still_refused(self, company):
        # Not the same as leaving it out: the person typed something that is empty.
        with pytest.raises(ValidationError):
            InterviewStartRequest(company=company, role="SWE")

    def test_an_unknown_field_is_ignored_like_before(self):
        assert InterviewStartRequest(**START, colour="red").role == "Backend Engineer"

    @pytest.mark.parametrize("value", [None, 6, 1, 50])
    def test_max_questions_takes_a_whole_number_or_nothing(self, value):
        assert (
            InterviewStartRequest(**START, max_questions=value).max_questions == value
        )

    @pytest.mark.parametrize("value", ["6", 6.0, 6.5, True, False, [6]])
    def test_max_questions_refuses_anything_that_is_not_a_whole_number(self, value):
        with pytest.raises(ValidationError) as caught:
            InterviewStartRequest(**START, max_questions=value)
        assert caught.value.errors()[0]["loc"] == ("max_questions",)

    @pytest.mark.parametrize("value", ["yes", "true", 1, 0, []])
    def test_voice_refuses_anything_that_is_not_true_or_false(self, value):
        with pytest.raises(ValidationError) as caught:
            InterviewStartRequest(**START, voice=value)
        assert caught.value.errors()[0]["loc"] == ("voice",)

    @pytest.mark.parametrize("field", ["role_family", "level", "interview_type"])
    def test_the_text_choices_refuse_a_number(self, field):
        with pytest.raises(ValidationError):
            InterviewStartRequest(**START, **{field: 5})

    @pytest.mark.parametrize(
        "field, limit",
        [("role_family", 100), ("level", 50), ("interview_type", 50), ("language", 20)],
    )
    def test_the_text_choices_have_a_length_limit(self, field, limit):
        assert InterviewStartRequest(**START, **{field: "x" * limit})
        with pytest.raises(ValidationError):
            InterviewStartRequest(**START, **{field: "x" * (limit + 1)})

    def test_the_text_is_not_judged_here(self):
        # "karaoke" is not an interview type, but that is build_config's message to give.
        body = InterviewStartRequest(**START, interview_type="karaoke", level="wizard")
        assert body.interview_type == "karaoke"
        assert body.level == "wizard"


class TestTheConfigResponse:
    def test_it_has_exactly_the_fields_that_describe_gives(self):
        assert set(InterviewConfigResponse.model_fields) == set(
            default_config().describe()
        )

    @pytest.mark.parametrize(
        "type_id", ["general"] + [t.id for t in list_interview_types()]
    )
    def test_what_describe_gives_is_accepted_and_comes_back_the_same(self, type_id):
        config = build_config(interview_type=type_id, role_family="data", level="lead")
        described = config.describe()
        assert InterviewConfigResponse(**described).model_dump() == described

    def test_a_missing_field_is_refused(self):
        described = default_config().describe()
        del described["minutes"]
        with pytest.raises(ValidationError):
            InterviewConfigResponse(**described)


class TestTheResponses:
    START_RESPONSE = {"session_id": "s1", "question": "Hello?"}
    SESSION_RESPONSE = {"session_id": "s1", "company": "A", "role": "B"}

    def test_a_start_response_without_a_config_is_still_valid(self):
        response = InterviewStartResponse(**self.START_RESPONSE)
        assert response.config is None
        assert response.model_dump()["config"] is None
        assert response.max_questions == 6

    def test_a_session_response_without_a_config_is_still_valid(self):
        response = InterviewSessionResponse(**self.SESSION_RESPONSE)
        assert response.config is None

    @pytest.mark.parametrize(
        "model, base",
        [
            (InterviewStartResponse, START_RESPONSE),
            (InterviewSessionResponse, SESSION_RESPONSE),
        ],
    )
    def test_a_config_is_carried_as_described(self, model, base):
        described = build_config(**CHOICES).describe()
        response = model(**base, config=described)
        assert response.config.interview_type == "panel"
        assert response.model_dump()["config"] == described

    @pytest.mark.parametrize(
        "model, base",
        [
            (InterviewStartResponse, START_RESPONSE),
            (InterviewSessionResponse, SESSION_RESPONSE),
        ],
    )
    def test_a_half_filled_config_is_refused(self, model, base):
        with pytest.raises(ValidationError):
            model(**base, config={"role_family": "sales"})
