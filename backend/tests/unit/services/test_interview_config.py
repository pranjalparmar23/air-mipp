"""InterviewConfig (Phase 9, task 5, step 1): what is accepted, what is refused, and
what the old start request ({company, role}) turns into.

The real registries are used throughout, so a change to roles.yaml or
interview_types.yaml that breaks a rule here shows up as a failing test.
"""

import dataclasses
import json

import pytest

from app.registry import (
    FALLBACK_TYPE,
    content_types_for,
    get_interview_type,
    list_interview_types,
)
from app.registry.roles import FALLBACK_FAMILY, list_families, list_levels
from app.services.interview_config import (
    DEFAULT_LANGUAGE,
    DEFAULT_LEVEL,
    STORED_VERSION,
    SUPPORTED_LANGUAGES,
    InterviewConfig,
    InterviewConfigError,
    build_config,
    default_config,
    from_stored,
)

SELECTABLE = [t.id for t in list_interview_types()]
HIDDEN = [
    t.id
    for t in list_interview_types(selectable_only=False)
    if not t.selectable and t.id != FALLBACK_TYPE
]
FAMILIES = [f.id for f in list_families()]
LEVELS = [lv.id for lv in list_levels()]
STORED_KEYS = {
    "v",
    "role_family",
    "level",
    "interview_type",
    "max_questions",
    "language",
    "voice",
}


def refused(**kwargs) -> InterviewConfigError:
    with pytest.raises(InterviewConfigError) as caught:
        build_config(**kwargs)
    return caught.value


class TestDefaults:
    def test_nothing_chosen_is_the_interview_the_app_has_always_run(self):
        config = build_config()
        assert config.role_family == FALLBACK_FAMILY
        assert config.level == DEFAULT_LEVEL
        assert config.interview_type == FALLBACK_TYPE
        assert config.language == DEFAULT_LANGUAGE
        assert config.voice is False

    def test_the_default_size_is_the_fallback_types_size(self):
        fallback = get_interview_type(FALLBACK_TYPE)
        assert build_config().max_questions == fallback.questions.default

    def test_default_config_is_the_same_as_build_config_with_nothing(self):
        assert default_config() == build_config()

    def test_the_default_applies_no_knowledge_filter_except_the_level(self):
        assert default_config().filters == {
            "domain": None,
            "role_family": None,
            "level": "mid",
        }

    def test_blank_and_none_mean_not_chosen(self):
        config = build_config(
            role_family="  ", level="", interview_type=" ", language="\t"
        )
        assert config == build_config()

    def test_the_default_config_is_not_shared_mutable_state(self):
        with pytest.raises(dataclasses.FrozenInstanceError):
            default_config().voice = True  # type: ignore[misc]


class TestRoleFamily:
    @pytest.mark.parametrize("family_id", FAMILIES)
    def test_every_family_id_is_accepted(self, family_id):
        assert build_config(role_family=family_id).role_family == family_id

    def test_the_fallback_id_is_accepted_too(self):
        # A client that read a default session back sends "general" again.
        assert build_config(role_family="general").role_family == "general"

    def test_case_and_spaces_are_ignored(self):
        assert build_config(role_family="  Sales ").role_family == "sales"

    def test_a_job_title_is_resolved_to_its_family(self):
        assert build_config(role_family="Staff Nurse").role_family == "healthcare"

    def test_an_unknown_family_is_refused_with_the_choices(self):
        error = refused(role_family="astronaut")
        assert error.field == "role_family"
        assert "'astronaut'" in str(error)
        for family_id in FAMILIES:
            assert family_id in str(error)
        assert "general" not in str(error).replace("Choose one of:", "")

    def test_a_number_is_refused(self):
        assert refused(role_family=3).field == "role_family"  # type: ignore[arg-type]


class TestLevel:
    @pytest.mark.parametrize("level_id", LEVELS)
    def test_every_level_id_is_accepted(self, level_id):
        assert build_config(level=level_id).level == level_id

    @pytest.mark.parametrize(
        "text, expected",
        [("Senior", "senior"), ("Sr", "senior"), ("senior-level", "senior")],
    )
    def test_text_is_resolved_to_a_level(self, text, expected):
        assert build_config(level=text).level == expected

    def test_an_unknown_level_is_refused_with_the_choices(self):
        error = refused(level="wizard")
        assert error.field == "level"
        for level_id in LEVELS:
            assert level_id in str(error)

    def test_a_number_is_refused(self):
        assert refused(level=5).field == "level"  # type: ignore[arg-type]


class TestInterviewType:
    @pytest.mark.parametrize("type_id", SELECTABLE)
    def test_every_selectable_type_is_accepted(self, type_id):
        assert build_config(interview_type=type_id).interview_type == type_id

    def test_there_are_selectable_types_to_test(self):
        assert len(SELECTABLE) == 8

    def test_the_fallback_id_is_accepted(self):
        assert build_config(interview_type="general").interview_type == "general"

    def test_a_name_is_resolved_to_its_type(self):
        assert build_config(interview_type="HR round").interview_type == "behavioral"
        assert (
            build_config(interview_type="Campus HR round").interview_type == "campus-hr"
        )

    @pytest.mark.parametrize("type_id", HIDDEN)
    def test_a_type_that_cannot_run_is_refused_as_not_available_yet(self, type_id):
        error = refused(interview_type=type_id)
        assert error.field == "interview_type"
        assert "not available yet" in str(error)
        assert get_interview_type(type_id).label in str(error)
        assert "technical" in str(error)  # the choices are listed

    def test_the_three_hidden_types_are_the_expected_ones(self):
        assert sorted(HIDDEN) == ["aptitude", "group-discussion", "presentation"]

    def test_an_unknown_type_is_refused_with_the_choices(self):
        error = refused(interview_type="karaoke")
        assert error.field == "interview_type"
        assert "not an interview type" in str(error)
        for type_id in SELECTABLE:
            assert type_id in str(error)

    def test_the_choices_do_not_offer_a_type_that_cannot_run(self):
        listed = str(refused(interview_type="karaoke")).split("Choose one of:")[1]
        for type_id in HIDDEN + [FALLBACK_TYPE]:
            assert type_id not in listed

    def test_a_number_is_refused(self):
        assert refused(interview_type=7).field == "interview_type"  # type: ignore[arg-type]

    def test_a_recommendation_never_blocks(self):
        # Case interviews are not recommended for software engineering, nor board
        # interviews for interns. Both are still accepted.
        config = build_config(
            role_family="software-engineering", level="intern", interview_type="board"
        )
        assert config.interview_type == "board"
        assert config.role_family == "software-engineering"


class TestMaxQuestions:
    @pytest.mark.parametrize("type_id", SELECTABLE)
    def test_the_types_default_is_used_when_none_is_given(self, type_id):
        kind = get_interview_type(type_id)
        assert (
            build_config(interview_type=type_id).max_questions == kind.questions.default
        )

    @pytest.mark.parametrize("type_id", SELECTABLE)
    def test_both_ends_of_the_range_are_accepted(self, type_id):
        kind = get_interview_type(type_id)
        for value in (kind.questions.minimum, kind.questions.maximum):
            config = build_config(interview_type=type_id, max_questions=value)
            assert config.max_questions == value

    @pytest.mark.parametrize("type_id", SELECTABLE)
    def test_one_outside_either_end_is_refused(self, type_id):
        kind = get_interview_type(type_id)
        for value in (kind.questions.minimum - 1, kind.questions.maximum + 1):
            error = refused(interview_type=type_id, max_questions=value)
            assert error.field == "max_questions"
            assert kind.label in str(error)
            assert str(value) in str(error)

    def test_the_message_gives_the_allowed_range(self):
        kind = get_interview_type("technical")
        error = refused(interview_type="technical", max_questions=99)
        low, high = kind.questions.minimum, kind.questions.maximum
        assert f"between {low} and {high}" in str(error)

    def test_the_fallback_type_has_exactly_one_size(self):
        size = default_config().max_questions
        assert build_config(max_questions=size).max_questions == size
        error = refused(max_questions=size + 1)
        assert f"exactly {size}" in str(error)

    def test_the_range_is_checked_against_the_chosen_type(self):
        # 10 is allowed for a technical interview but not for a case interview.
        assert build_config(interview_type="technical", max_questions=10)
        assert refused(interview_type="case", max_questions=10).field == (
            "max_questions"
        )

    @pytest.mark.parametrize("value", [True, False, "6", 6.0, 6.5, [6]])
    def test_a_value_that_is_not_a_whole_number_is_refused(self, value):
        error = refused(interview_type="technical", max_questions=value)
        assert error.field == "max_questions"
        assert "number" in str(error)


class TestLanguage:
    @pytest.mark.parametrize("text", ["en", "EN", " en ", "en-GB", "en_US", "en-us"])
    def test_english_in_any_spelling_is_english(self, text):
        assert build_config(language=text).language == "en"

    def test_a_language_that_is_not_available_yet_is_refused(self):
        error = refused(language="hi")
        assert error.field == "language"
        assert "not available yet" in str(error)
        assert ", ".join(SUPPORTED_LANGUAGES) in str(error)

    @pytest.mark.parametrize("text", ["english", "e", "1n", "en us", "é", "--"])
    def test_something_that_is_not_a_language_code_is_refused(self, text):
        error = refused(language=text)
        assert error.field == "language"
        assert "not a language code" in str(error)

    def test_a_number_is_refused(self):
        assert refused(language=1).field == "language"  # type: ignore[arg-type]


class TestVoice:
    @pytest.mark.parametrize("value", [True, False])
    def test_a_bool_is_accepted(self, value):
        assert build_config(voice=value).voice is value

    @pytest.mark.parametrize("value", ["yes", "true", 1, 0, [], {}])
    def test_anything_else_is_refused(self, value):
        error = refused(voice=value)
        assert error.field == "voice"
        assert "true or false" in str(error)


class TestErrors:
    def test_it_is_a_value_error(self):
        assert isinstance(refused(level="wizard"), ValueError)

    def test_the_first_bad_field_is_reported_in_field_order(self):
        error = refused(
            role_family="astronaut", level="wizard", interview_type="karaoke"
        )
        assert error.field == "role_family"

    def test_message_and_str_are_the_same_text(self):
        error = refused(level="wizard")
        assert error.message == str(error)

    def test_a_refused_choice_does_not_change_the_defaults(self):
        refused(interview_type="karaoke")
        assert default_config() == build_config()


class TestDerived:
    def test_filters_follow_the_family_and_level(self):
        config = build_config(role_family="sales", level="senior")
        assert config.filters == {
            "domain": "sales",
            "role_family": "non_technical",
            "level": "senior",
        }

    def test_filters_for_a_technical_family(self):
        config = build_config(role_family="software-engineering", level="entry")
        assert config.filters["domain"] == "software-engineering"
        assert config.filters["role_family"] == "technical"
        assert config.filters["level"] == "entry"

    @pytest.mark.parametrize("type_id", SELECTABLE)
    def test_content_types_come_from_the_registry(self, type_id):
        config = build_config(interview_type=type_id)
        assert config.content_types == content_types_for(type_id)
        assert config.content_types  # a selectable type always has some knowledge

    def test_the_fallback_uses_every_interview_content_type(self):
        assert len(default_config().content_types) == 5

    def test_minutes_come_from_the_type(self):
        config = build_config(interview_type="panel")
        assert config.minutes == get_interview_type("panel").minutes

    def test_the_info_properties_return_the_registry_entries(self):
        config = build_config(
            role_family="finance", level="lead", interview_type="board"
        )
        assert config.family.id == "finance"
        assert config.level_info.id == "lead"
        assert config.type_info.id == "board"


class TestStoredForm:
    def test_the_stored_form_has_exactly_these_keys(self):
        assert set(default_config().to_stored()) == STORED_KEYS

    def test_the_stored_form_is_plain_json(self):
        config = build_config(
            role_family="data", level="senior", interview_type="case", voice=True
        )
        stored = config.to_stored()
        assert json.loads(json.dumps(stored)) == stored
        assert stored["v"] == STORED_VERSION

    @pytest.mark.parametrize("type_id", SELECTABLE + ["general"])
    @pytest.mark.parametrize("family_id", ["general", "sales", "software-engineering"])
    def test_what_is_stored_reads_back_the_same(self, family_id, type_id):
        config = build_config(
            role_family=family_id,
            level="senior",
            interview_type=type_id,
            voice=True,
        )
        assert from_stored(config.to_stored()) == config

    def test_a_stored_default_reads_back_as_the_default(self):
        assert from_stored(default_config().to_stored()) == default_config()

    @pytest.mark.parametrize("value", [None, {}, [], "", "text", 5, True])
    def test_a_session_without_a_config_is_the_default_interview(self, value):
        assert from_stored(value) == default_config()

    def test_an_unknown_family_level_or_type_falls_back(self):
        config = from_stored(
            {
                "role_family": "astronaut",
                "level": "wizard",
                "interview_type": "karaoke",
                "max_questions": 6,
            }
        )
        assert config.role_family == FALLBACK_FAMILY
        assert config.level == DEFAULT_LEVEL
        assert config.interview_type == FALLBACK_TYPE

    def test_the_saved_question_count_is_kept_even_outside_todays_range(self):
        # The session started with 12 questions; it must end with 12.
        config = from_stored({"interview_type": "technical", "max_questions": 12})
        assert config.max_questions == 12

    @pytest.mark.parametrize("value", [0, -1, True, False, "6", 2.5, None, [3]])
    def test_a_bad_saved_count_takes_the_types_default(self, value):
        config = from_stored({"interview_type": "case", "max_questions": value})
        assert config.max_questions == get_interview_type("case").questions.default

    def test_a_missing_count_takes_the_types_default(self):
        config = from_stored({"interview_type": "panel"})
        assert config.max_questions == get_interview_type("panel").questions.default

    def test_a_type_that_cannot_run_still_reads_back(self):
        # A session is history: it stays readable even if the type later stops being
        # offered (or, as here, is one that was never selectable).
        config = from_stored({"interview_type": "aptitude", "max_questions": 20})
        assert config.interview_type == "aptitude"
        assert config.max_questions == 20
        assert config.content_types == ()

    def test_a_saved_language_is_kept_as_saved(self):
        assert from_stored({"language": "hi"}).language == "hi"

    @pytest.mark.parametrize("value", ["yes", 1, None, []])
    def test_a_bad_saved_voice_is_false(self, value):
        assert from_stored({"voice": value}).voice is False

    def test_extra_keys_are_ignored(self):
        config = from_stored({"role_family": "sales", "colour": "red"})
        assert config.role_family == "sales"

    def test_it_never_raises_on_odd_values(self):
        odd = {
            "role_family": ["a"],
            "level": 3,
            "interview_type": {},
            "max_questions": object(),
            "language": 5,
            "voice": "no",
        }
        assert from_stored(odd) == default_config()


class TestDescribe:
    def test_the_default_description(self):
        described = default_config().describe()
        assert described["role_family"] == "general"
        assert described["interview_type"] == "general"
        assert described["interview_type_label"] == "Mixed mock interview"
        assert described["level"] == "mid"
        assert described["level_label"] == "Mid level"
        assert described["language"] == "en"
        assert described["voice"] is False
        assert described["max_questions"] == default_config().max_questions

    def test_a_chosen_description_carries_ids_labels_and_size(self):
        config = build_config(
            role_family="sales",
            level="entry",
            interview_type="phone-screen",
            max_questions=5,
            voice=True,
        )
        described = config.describe()
        assert described["role_family"] == "sales"
        assert described["role_family_label"] == config.family.label
        assert described["level"] == "entry"
        assert described["interview_type"] == "phone-screen"
        assert described["interview_type_label"] == config.type_info.label
        assert described["max_questions"] == 5
        assert described["minutes"] == config.type_info.minutes
        assert described["voice"] is True

    def test_the_description_is_plain_json(self):
        described = default_config().describe()
        assert json.loads(json.dumps(described)) == described

    def test_an_unreadable_stored_config_is_still_described(self):
        described = from_stored({"role_family": "astronaut"}).describe()
        assert described["role_family"] == "general"


def test_a_config_built_by_hand_with_unknown_ids_still_reads_through_the_fallbacks():
    config = InterviewConfig(
        role_family="astronaut",
        level="wizard",
        interview_type="karaoke",
        max_questions=6,
        language="en",
        voice=False,
    )
    assert config.family.id == FALLBACK_FAMILY
    assert config.level_info.id == DEFAULT_LEVEL
    assert config.type_info.id == FALLBACK_TYPE


def test_the_dataclass_is_frozen_and_comparable():
    a, b = build_config(level="senior"), build_config(level="senior")
    assert a == b
    assert hash(a) == hash(b)
    assert isinstance(a, InterviewConfig)
    with pytest.raises(dataclasses.FrozenInstanceError):
        a.level = "entry"  # type: ignore[misc]
