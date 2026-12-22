"""Tests for the interview-type registry (Phase 9, task 4).

The real `interview_types.yaml` is checked against the role registry and the knowledge
schema, so the three cannot drift apart. Bad data is built in memory and must be refused
with a message that names the problem. No network, no model, no database.
"""

import copy
import re
from pathlib import Path

import pytest
import yaml

from app.ingest.schema import COLLECTION_BY_CONTENT_TYPE, INTERVIEW_COLLECTION
from app.registry import (
    FALLBACK_FAMILY,
    FALLBACK_TYPE,
    InterviewTypeRegistryError,
    content_types_for,
    get_interview_type,
    get_interview_types,
    get_registry,
    list_interview_types,
    load_interview_types,
    resolve_interview_type,
)
from app.registry.interview_types import (
    DEFAULT_TYPES_PATH,
    DELIVERIES,
    RUNNABLE_DELIVERIES,
    build_interview_types,
)

pytestmark = pytest.mark.unit

TRACKER_TYPES = {
    "technical",
    "behavioral",
    "situational",
    "case",
    "group-discussion",
    "presentation",
    "aptitude",
    "panel",
    "phone-screen",
    "campus-hr",
    "board",
}
NOT_RUNNABLE = {"group-discussion", "presentation", "aptitude"}


@pytest.fixture(scope="module")
def raw() -> dict:
    return yaml.safe_load(DEFAULT_TYPES_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def data(raw) -> dict:
    """A fresh copy of the real data that a test can break."""
    return copy.deepcopy(raw)


def build(data):
    roles = get_registry()
    return build_interview_types(
        data,
        families=roles.list_families(selectable_only=False),
        levels=roles.list_levels(),
    )


def entry(data: dict, type_id: str) -> dict:
    return next(t for t in data["types"] if t["id"] == type_id)


# ── the real file ────────────────────────────────────────────────────────────


class TestRealRegistry:
    def test_has_the_eleven_tracker_types_and_the_fallback(self):
        everything = get_interview_types().list_types(selectable_only=False)
        assert {t.id for t in everything} == TRACKER_TYPES | {FALLBACK_TYPE}
        assert len(everything) == 12

    def test_eight_types_can_be_chosen_and_three_cannot_yet(self):
        chosen = {t.id for t in list_interview_types()}
        assert chosen == TRACKER_TYPES - NOT_RUNNABLE
        for type_id in NOT_RUNNABLE:
            assert get_interview_type(type_id).selectable is False

    def test_a_type_that_can_be_chosen_is_one_the_app_can_run(self):
        for item in list_interview_types():
            assert item.delivery in RUNNABLE_DELIVERIES
        assert set(RUNNABLE_DELIVERIES) <= set(DELIVERIES)

    def test_the_fallback_is_hidden_but_present(self):
        fallback = get_interview_type(FALLBACK_TYPE)
        assert fallback is not None and fallback.selectable is False
        assert fallback.aliases == ()
        assert FALLBACK_TYPE not in {t.id for t in list_interview_types()}

    def test_the_fallback_is_what_the_app_runs_today(self):
        # The service fixes the length at MAX_QUESTIONS. The fallback must say the same.
        # (Read from the source, so this test does not need the database packages.)
        import app.services as services

        source = (Path(services.__file__).parent / "interview_service.py").read_text(
            encoding="utf-8"
        )
        found = re.search(r"^MAX_QUESTIONS\s*=\s*(\d+)\s*$", source, re.MULTILINE)
        assert found, "MAX_QUESTIONS moved: update this test (Task 5 changes it)"
        fallback = get_interview_type(FALLBACK_TYPE)
        limits = fallback.questions
        assert limits.minimum == limits.default == limits.maximum == int(found.group(1))

    def test_the_fallback_uses_every_interview_content_type(self):
        # Today the interviewer searches the whole interview collection.
        used = set(get_interview_type(FALLBACK_TYPE).content_types)
        everything = {
            c
            for c, home in COLLECTION_BY_CONTENT_TYPE.items()
            if home == "interview_knowledge"
        }
        assert used == everything

    def test_every_recommendation_names_something_that_exists(self):
        roles = get_registry()
        families = {f.id for f in roles.list_families()}
        levels = {lv.id for lv in roles.list_levels()}
        for item in get_interview_types().list_types(selectable_only=False):
            assert (
                item.recommended_families and set(item.recommended_families) <= families
            )
            assert item.recommended_levels and set(item.recommended_levels) <= levels
            assert FALLBACK_FAMILY not in item.recommended_families

    def test_every_content_type_is_stored_where_the_interviewer_searches(self):
        # The retriever refuses a content type that lives in the other collection.
        for item in get_interview_types().list_types(selectable_only=False):
            for content_type in item.content_types:
                assert COLLECTION_BY_CONTENT_TYPE[content_type] == INTERVIEW_COLLECTION

    def test_only_the_aptitude_screen_has_no_content(self):
        empty = {
            t.id
            for t in get_interview_types().list_types(selectable_only=False)
            if not t.content_types
        }
        assert empty == {"aptitude"}

    def test_every_family_has_at_least_three_types_to_choose_from(self):
        for family in get_registry().list_families():
            offered = [
                t for t in list_interview_types() if family.id in t.recommended_families
            ]
            assert len(offered) >= 3, family.id

    def test_every_level_has_at_least_three_types_to_choose_from(self):
        for level in get_registry().list_levels():
            offered = [
                t for t in list_interview_types() if level.id in t.recommended_levels
            ]
            assert len(offered) >= 3, level.id

    def test_numbers_are_in_order_and_sensible(self):
        for item in get_interview_types().list_types(selectable_only=False):
            q = item.questions
            assert 1 <= q.minimum <= q.default <= q.maximum
            assert 5 <= item.minutes <= 120

    def test_text_is_one_short_line(self):
        for item in get_interview_types().list_types(selectable_only=False):
            assert 0 < len(item.label) <= 40
            assert 0 < len(item.description) <= 160
            assert 2 <= len(item.focus) <= 6

    def test_every_id_label_and_alias_finds_its_own_type(self):
        for item in get_interview_types().list_types(selectable_only=False):
            if item.id == FALLBACK_TYPE:
                continue
            for phrase in (item.id, item.label, *item.aliases):
                assert resolve_interview_type(phrase) == item, phrase

    def test_the_registry_is_loaded_once(self):
        assert get_interview_types() is get_interview_types()


# ── the lookups ──────────────────────────────────────────────────────────────


class TestGetType:
    @pytest.mark.parametrize("value", ["technical", " Technical ", "TECHNICAL"])
    def test_finds_by_id_ignoring_case_and_spaces(self, value):
        assert get_interview_type(value).id == "technical"

    @pytest.mark.parametrize("value", [None, "", "  ", "nope", "technical interview"])
    def test_none_when_there_is_no_such_id(self, value):
        assert get_interview_type(value) is None

    def test_any_type_can_be_fetched_by_id(self):
        # Old sessions and the setup screen's "not available yet" message need these.
        assert get_interview_type("aptitude").selectable is False
        assert get_interview_type(FALLBACK_TYPE) is not None


class TestListTypes:
    def test_default_is_the_selectable_types_in_file_order(self):
        ids = [t.id for t in list_interview_types()]
        assert ids == [
            "technical",
            "behavioral",
            "situational",
            "case",
            "panel",
            "phone-screen",
            "campus-hr",
            "board",
        ]

    def test_selectable_only_false_gives_all_twelve(self):
        assert len(list_interview_types(selectable_only=False)) == 12

    def test_recommended_types_come_first_and_none_is_removed(self):
        plain = list_interview_types()
        ordered = list_interview_types("healthcare", "entry")
        assert {t.id for t in ordered} == {t.id for t in plain}
        ids = [t.id for t in ordered]
        # Recommended for healthcare and for entry level: before case and panel.
        assert ids.index("board") < ids.index("case")
        assert ids.index("campus-hr") < ids.index("panel")
        assert ids[:2] == ["technical", "behavioral"]

    def test_family_alone_orders_by_family(self):
        ids = [t.id for t in list_interview_types("software-engineering")]
        assert ids.index("technical") < ids.index("situational")
        assert ids.index("panel") < ids.index("situational")
        assert ids.index("situational") < ids.index("board")

    def test_level_alone_orders_by_level(self):
        ids = [t.id for t in list_interview_types(level_id="executive")]
        assert ids.index("panel") < ids.index("campus-hr")

    def test_order_inside_a_group_is_file_order(self):
        plain = [t.id for t in list_interview_types()]
        ordered = [t.id for t in list_interview_types("finance", "senior")]
        both = [
            t.id
            for t in list_interview_types()
            if "finance" in t.recommended_families and "senior" in t.recommended_levels
        ]
        assert ordered[: len(both)] == both == [i for i in plain if i in both]

    def test_the_fallback_family_gives_no_preference(self):
        assert list_interview_types(FALLBACK_FAMILY) == list_interview_types()
        assert list_interview_types(FALLBACK_FAMILY, "mid") == list_interview_types(
            level_id="mid"
        )

    @pytest.mark.parametrize("value", [None, "", "  "])
    def test_blank_family_or_level_gives_no_preference(self, value):
        assert list_interview_types(value, value) == list_interview_types()

    def test_ids_are_matched_ignoring_case_and_spaces(self):
        assert list_interview_types(" HR ", " Senior ") == list_interview_types(
            "hr", "senior"
        )

    def test_unknown_ids_raise(self):
        with pytest.raises(ValueError, match="unknown role family 'nope'"):
            list_interview_types("nope")
        with pytest.raises(ValueError, match="unknown seniority level 'nope'"):
            list_interview_types("hr", "nope")

    def test_every_family_and_level_pair_works(self):
        roles = get_registry()
        for family in roles.list_families():
            for level in roles.list_levels():
                assert list_interview_types(family.id, level.id)


class TestResolveType:
    @pytest.mark.parametrize(
        "text, expected",
        [
            ("HR round", "behavioral"),
            ("hr interview", "behavioral"),
            ("Behavioural / HR interview", "behavioral"),
            ("STAR interview", "behavioral"),
            ("GD", "group-discussion"),
            ("group discussion round", "group-discussion"),
            ("telephonic interview", "phone-screen"),
            ("Phone Screen", "phone-screen"),
            ("recruiter call", "phone-screen"),
            ("campus hr round", "campus-hr"),
            ("Campus placement interview", "campus-hr"),
            ("fresher interview", "campus-hr"),
            ("case study", "case"),
            ("guesstimate", "case"),
            ("panel interview", "panel"),
            ("selection board", "board"),
            ("Board-style interview", "board"),
            ("aptitude test", "aptitude"),
            ("teaching demo", "presentation"),
            ("scenario based questions", "situational"),
            ("technical round", "technical"),
        ],
    )
    def test_finds_the_type(self, text, expected):
        assert resolve_interview_type(text).id == expected

    def test_longest_phrase_wins(self):
        # "campus hr round" is longer than "hr round" (behavioural).
        assert resolve_interview_type("campus hr round").id == "campus-hr"
        # "interview board" (board) is longer than "interview" in any other phrase.
        assert resolve_interview_type("interview board").id == "board"

    @pytest.mark.parametrize(
        "text", [None, "", "   ", "!!!", "viva", "chrome", "pancakes"]
    )
    def test_none_when_nothing_matches(self, text):
        assert resolve_interview_type(text) is None

    def test_matches_whole_words_only(self):
        assert resolve_interview_type("showcase") is None  # "case" inside a word
        assert resolve_interview_type("a gdansk trip") is None  # "gd" inside a word

    @pytest.mark.parametrize(
        "text", ["general", "mixed mock interview", "General interview"]
    )
    def test_the_fallback_is_never_matched(self, text):
        assert resolve_interview_type(text) is None

    def test_a_type_that_cannot_run_yet_is_still_found(self):
        found = resolve_interview_type("group discussion")
        assert found.id == "group-discussion" and found.selectable is False

    def test_a_tie_gives_none(self, data):
        # Two phrases of the same size in the text, from two different types.
        entry(data, "technical")["aliases"].append("alpha one")
        entry(data, "behavioral")["aliases"].append("beta twin")
        registry = build(data)
        assert registry.resolve_type("alpha one beta twin") is None
        assert registry.resolve_type("alpha one").id == "technical"


class TestContentTypesFor:
    def test_gives_the_values_for_the_retriever_filter(self):
        assert content_types_for("technical") == ("interview_question", "concept_note")
        assert content_types_for("campus-hr") == (
            "behavioral_question",
            "experience",
            "company_pattern",
        )

    def test_the_aptitude_screen_has_none_and_that_is_an_empty_tuple(self):
        # An empty value must never reach the retriever as "no filter".
        assert content_types_for("aptitude") == ()

    def test_ignores_case_and_spaces(self):
        assert content_types_for(" Technical ") == content_types_for("technical")

    @pytest.mark.parametrize("value", ["nope", "", None])
    def test_unknown_id_raises(self, value):
        with pytest.raises(ValueError, match="unknown interview type"):
            content_types_for(value)


class TestImmutable:
    def test_a_type_cannot_be_changed(self):
        item = get_interview_type("technical")
        with pytest.raises(AttributeError):
            item.label = "Changed"
        with pytest.raises(AttributeError):
            item.questions.default = 99


# ── bad data is refused ──────────────────────────────────────────────────────


def _set(type_id, key, value):
    def apply(d):
        entry(d, type_id)[key] = value

    return apply


def _drop(type_id, key):
    def apply(d):
        del entry(d, type_id)[key]

    return apply


def _question(type_id, **changes):
    def apply(d):
        entry(d, type_id)["questions"].update(changes)

    return apply


def _remove_type(type_id):
    def apply(d):
        d["types"] = [t for t in d["types"] if t["id"] != type_id]

    return apply


def _none_selectable(d):
    for item in d["types"]:
        item["selectable"] = False


def _duplicate_id(d):
    d["types"][1]["id"] = d["types"][0]["id"]


def _extra_top_level(d):
    d["families"] = []


def _empty_types(d):
    d["types"] = []


def _entry_not_a_mapping(d):
    d["types"][0] = "technical"


BAD = [
    ("top-level key", _extra_top_level, "unknown top-level key"),
    ("no types", _empty_types, "'types' must be a non-empty list"),
    ("entry is not a mapping", _entry_not_a_mapping, "entry must be a mapping"),
    ("unknown key", _set("technical", "colour", "red"), "unknown key"),
    ("typo of a key", _set("technical", "alias", ["x"]), "unknown key.*alias"),
    ("id is not a slug", _set("technical", "id", "Tech Round"), "lowercase letters"),
    ("duplicate id", _duplicate_id, "duplicate type id"),
    ("no delivery", _drop("technical", "delivery"), "'delivery' is required"),
    (
        "unknown delivery",
        _set("technical", "delivery", "telepathy"),
        "delivery must be",
    ),
    ("selectable not a bool", _set("technical", "selectable", "yes"), "true or false"),
    (
        "cannot run but selectable",
        _set("group-discussion", "selectable", True),
        "cannot run in the app yet",
    ),
    (
        "fallback missing",
        _remove_type(FALLBACK_TYPE),
        "fallback type 'general' is missing",
    ),
    (
        "fallback is selectable",
        _set(FALLBACK_TYPE, "selectable", True),
        "fallback type must have selectable: false",
    ),
    (
        "fallback has aliases",
        _set(FALLBACK_TYPE, "aliases", ["mixed"]),
        "fallback type must have no aliases",
    ),
    ("nothing selectable", _none_selectable, "at least one type must be selectable"),
    ("no label", _set("technical", "label", ""), "'label' is required"),
    ("label not text", _set("technical", "label", 5), "'label' must be a non-empty"),
    ("label on two lines", _set("technical", "label", "A\nB"), "must be one line"),
    (
        "description on two lines",
        _set("technical", "description", "A\nB"),
        "must be one line",
    ),
    ("no description", _drop("technical", "description"), "'description' is required"),
    ("empty focus", _set("technical", "focus", []), "'focus' is required"),
    ("focus not a list", _set("technical", "focus", "a, b"), "'focus' must be a list"),
    ("blank focus item", _set("technical", "focus", ["ok", " "]), "non-empty text"),
    (
        "families not all or a list",
        _set("technical", "recommended_families", "everyone"),
        "must be 'all' or a non-empty list",
    ),
    (
        "families empty",
        _set("technical", "recommended_families", []),
        "'recommended_families' is required",
    ),
    (
        "unknown family",
        _set("technical", "recommended_families", ["astronaut"]),
        "'astronaut', which is not a role family id",
    ),
    (
        "the fallback family",
        _set("technical", "recommended_families", ["general"]),
        "'general', which is not a role family id",
    ),
    (
        "family twice",
        _set("technical", "recommended_families", ["hr", "hr"]),
        "lists 'hr' twice",
    ),
    (
        "unknown level",
        _set("technical", "recommended_levels", ["guru"]),
        "'guru', which is not a seniority level id",
    ),
    (
        "level twice",
        _set("technical", "recommended_levels", ["mid", "mid"]),
        "lists 'mid' twice",
    ),
    (
        "content type missing",
        _drop("technical", "content_types"),
        "'content_types' is required",
    ),
    (
        "unknown content type",
        _set("technical", "content_types", ["podcast"]),
        "'podcast' is not a knowledge content type",
    ),
    (
        "learning content type",
        _set("technical", "content_types", ["course"]),
        "'course' is not a knowledge content type",
    ),
    (
        "content type twice",
        _set("technical", "content_types", ["experience", "experience"]),
        "lists a value twice",
    ),
    ("no questions", _drop("technical", "questions"), "'questions' is required"),
    (
        "questions with an extra key",
        _question("technical", mean=5),
        "exactly min, default and max",
    ),
    (
        "questions missing a key",
        lambda d: entry(d, "technical")["questions"].pop("max"),
        "exactly min, default and max",
    ),
    ("min above default", _question("technical", min=7), "min <= default <= max"),
    ("default above max", _question("technical", default=11), "min <= default <= max"),
    ("zero questions", _question("technical", min=0), "whole number, 1 or more"),
    ("a bool is not a number", _question("technical", default=True), "whole number"),
    ("a float is not a number", _question("technical", max=10.5), "whole number"),
    ("no minutes", _drop("technical", "minutes"), "'minutes' is required"),
    ("zero minutes", _set("technical", "minutes", 0), "'minutes'"),
    (
        "minutes as text",
        _set("technical", "minutes", "30"),
        "'minutes' must be a whole",
    ),
    (
        "aliases not a list",
        _set("technical", "aliases", "gd"),
        "'aliases' must be a list",
    ),
    ("blank alias", _set("technical", "aliases", ["ok", "  "]), "non-empty text"),
    (
        "alias in two types",
        _set("technical", "aliases", ["hr round"]),
        "'hr round' belongs to both type 'technical' and type 'behavioral'",
    ),
    (
        "alias is another type's id",
        _set("technical", "aliases", ["panel"]),
        "'panel' belongs to both",
    ),
    (
        "alias differs only in punctuation",
        _set("technical", "aliases", ["HR-round"]),
        "belongs to both",
    ),
]


class TestBadData:
    @pytest.mark.parametrize(
        "mutate, message", [(m, msg) for _, m, msg in BAD], ids=[n for n, _, _ in BAD]
    )
    def test_is_refused_with_a_message_that_names_the_problem(
        self, data, mutate, message
    ):
        mutate(data)
        with pytest.raises(InterviewTypeRegistryError, match=message):
            build(data)

    def test_the_message_names_the_type(self, data):
        _set("situational", "minutes", -1)(data)
        with pytest.raises(InterviewTypeRegistryError, match="type 'situational'"):
            build(data)

    @pytest.mark.parametrize("value", [None, [], "types", 5])
    def test_the_whole_file_must_be_a_mapping(self, value):
        with pytest.raises(InterviewTypeRegistryError, match="must be a mapping"):
            build(value)

    def test_an_error_is_a_value_error(self):
        assert issubclass(InterviewTypeRegistryError, ValueError)

    @pytest.mark.parametrize(
        "key",
        [
            "id",
            "label",
            "description",
            "delivery",
            "focus",
            "recommended_families",
            "recommended_levels",
            "content_types",
            "questions",
            "minutes",
        ],
    )
    def test_every_required_key_is_required(self, data, key):
        _drop("technical", key)(data)
        with pytest.raises(InterviewTypeRegistryError, match="required"):
            build(data)

    def test_all_is_accepted_and_means_every_choosable_family_and_level(self, data):
        registry = build(data)
        item = registry.get_type("technical")
        roles = get_registry()
        assert item.recommended_families == tuple(f.id for f in roles.list_families())
        assert item.recommended_levels == tuple(lv.id for lv in roles.list_levels())

    def test_a_new_family_in_the_role_registry_is_included_by_all(self, data):
        from app.registry import RoleFamily

        roles = get_registry()
        extra = RoleFamily(
            id="legal",
            label="Legal",
            track="non_technical",
            description="Law.",
            example_roles=("Paralegal",),
        )
        registry = build_interview_types(
            data,
            families=[*roles.list_families(selectable_only=False), extra],
            levels=roles.list_levels(),
        )
        assert "legal" in registry.get_type("technical").recommended_families
        assert "legal" not in registry.get_type("case").recommended_families
        assert registry.list_types("legal")  # the new id is known to the lookups

    def test_a_family_missing_from_the_role_registry_is_refused(self, data):
        roles = get_registry()
        without_hr = [
            f for f in roles.list_families(selectable_only=False) if f.id != "hr"
        ]
        with pytest.raises(InterviewTypeRegistryError, match="'hr', which is not"):
            build_interview_types(data, families=without_hr, levels=roles.list_levels())


class TestLoadFile:
    def test_loads_a_copy_of_the_real_file(self, tmp_path, raw):
        path = tmp_path / "types.yaml"
        path.write_text(yaml.safe_dump(raw), encoding="utf-8")
        registry = load_interview_types(path)
        assert len(registry.list_types(selectable_only=False)) == 12

    def test_the_real_file_loads_without_a_final_newline(self, tmp_path):
        text = DEFAULT_TYPES_PATH.read_text(encoding="utf-8").rstrip("\n")
        path = tmp_path / "types.yaml"
        path.write_text(text, encoding="utf-8")
        assert load_interview_types(path).get_type("board") is not None

    def test_a_missing_file_is_a_clear_error(self, tmp_path):
        with pytest.raises(InterviewTypeRegistryError, match="cannot read"):
            load_interview_types(tmp_path / "nope.yaml")

    def test_broken_yaml_is_a_clear_error(self, tmp_path):
        path = tmp_path / "types.yaml"
        path.write_text("types: [unclosed", encoding="utf-8")
        with pytest.raises(InterviewTypeRegistryError, match="not valid YAML"):
            load_interview_types(path)

    def test_an_empty_file_is_refused(self, tmp_path):
        path = tmp_path / "types.yaml"
        path.write_text("", encoding="utf-8")
        with pytest.raises(InterviewTypeRegistryError, match="must be a mapping"):
            load_interview_types(path)
