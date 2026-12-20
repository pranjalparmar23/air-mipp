"""Tests for the role-family and seniority registry (Phase 9, task 1).

The real `roles.yaml` is checked against the knowledge schema, so the registry and the
knowledge layer cannot drift apart. Bad data is built in memory and must be refused with
a message that names the problem. No network, no model, no database.
"""

import copy
from pathlib import Path

import pytest
import yaml

from app.ingest.schema import DOMAINS_STARTER, LEVELS, ROLE_FAMILIES
from app.registry import (
    FALLBACK_FAMILY,
    RoleRegistryError,
    get_family,
    get_level,
    get_registry,
    knowledge_filters,
    list_families,
    list_levels,
    load_registry,
    normalise_level,
    resolve_family,
)
from app.registry.roles import DEFAULT_REGISTRY_PATH, build_registry, normalise_text

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def raw() -> dict:
    return yaml.safe_load(DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def data(raw) -> dict:
    """A fresh copy of the real data that a test can break."""
    return copy.deepcopy(raw)


# ── the real file ────────────────────────────────────────────────────────────


class TestRealRegistry:
    def test_loads_and_has_the_planned_size(self):
        assert len(list_families()) == 12
        assert len(list_levels()) == 6

    def test_technical_and_non_technical_both_present(self):
        tracks = {f.track for f in list_families()}
        assert tracks == {"technical", "non_technical"}

    def test_tracker_families_are_all_there(self):
        wanted = {
            "product",
            "design",
            "marketing",
            "sales",
            "finance",
            "hr",
            "operations",
            "support",
            "healthcare",
            "education",
        }
        assert wanted <= {f.id for f in list_families()}

    def test_every_family_id_is_a_valid_knowledge_domain(self):
        # Chunks are tagged with these as `domain`; a bad slug would fail ingestion.
        from app.ingest.schema import _SLUG

        assert all(_SLUG.match(f.id) for f in get_registry().list_families(False))

    def test_every_starter_domain_is_covered(self):
        # If someone adds a domain to ingest/schema.py, the registry must know it.
        known = {f.id for f in get_registry().list_families(selectable_only=False)}
        assert set(DOMAINS_STARTER) <= known

    def test_tracks_and_levels_are_values_the_retriever_accepts(self):
        assert {f.track for f in get_registry().list_families(False)} <= set(
            ROLE_FAMILIES
        )
        assert {lv.knowledge_level for lv in list_levels()} <= set(LEVELS)

    def test_fallback_is_hidden_but_present(self):
        assert FALLBACK_FAMILY not in {f.id for f in list_families()}
        assert get_family(FALLBACK_FAMILY) is not None
        assert FALLBACK_FAMILY in {f.id for f in list_families(selectable_only=False)}

    def test_levels_run_from_low_to_high(self):
        ids = [lv.id for lv in list_levels()]
        assert ids == ["intern", "entry", "mid", "senior", "lead", "executive"]
        mins = [lv.years_min for lv in list_levels()]
        assert mins == sorted(mins)

    def test_every_family_has_example_roles(self):
        assert all(f.example_roles for f in get_registry().list_families(False))

    def test_every_example_role_resolves_to_its_own_family(self):
        for family in list_families():
            for role in family.example_roles:
                found = resolve_family(role)
                assert found is not None and found.id == family.id, role

    def test_every_level_alias_resolves_to_its_own_level(self):
        for level in list_levels():
            for alias in (level.id, level.label, *level.aliases):
                found = normalise_level(alias)
                assert found is not None and found.id == level.id, alias


# ── lookups ──────────────────────────────────────────────────────────────────


class TestGetters:
    def test_get_family_is_case_and_space_tolerant(self):
        assert get_family(" Marketing ").id == "marketing"

    @pytest.mark.parametrize("value", [None, "", "astronaut"])
    def test_get_family_unknown_is_none(self, value):
        assert get_family(value) is None

    def test_get_level(self):
        assert get_level("SENIOR").id == "senior"
        assert get_level("nope") is None
        assert get_level(None) is None


class TestResolveFamily:
    @pytest.mark.parametrize(
        "text, expected",
        [
            ("Staff Nurse", "healthcare"),
            ("FP&A analyst", "finance"),
            ("Account Executive", "sales"),
            ("Product Manager", "product"),
            ("Customer Success Manager", "support"),
            ("Data Analyst", "data"),
            ("hr manager", "hr"),
            ("Full-Stack Developer", "software-engineering"),
            ("school teacher", "education"),
            ("Procurement Specialist", "operations"),
        ],
    )
    def test_common_roles(self, text, expected):
        assert resolve_family(text).id == expected

    def test_longest_phrase_wins(self):
        # "designer" is Design, "product manager" is Product; this is both words.
        assert resolve_family("product designer").id == "design"
        assert resolve_family("Instructional Designer").id == "education"
        assert resolve_family("Medical sales representative").id == "sales"

    def test_whole_words_only(self):
        # "hr" is a keyword, but it is not inside "chrome" or "shrink".
        assert resolve_family("chrome shrink") is None

    @pytest.mark.parametrize("text", [None, "", "   ", "astronaut", "!!!"])
    def test_no_match_is_none(self, text):
        assert resolve_family(text) is None

    @pytest.mark.parametrize("text", ["Marketing analytics", "business analyst"])
    def test_a_tie_or_no_match_is_none_not_a_guess(self, text):
        assert resolve_family(text) is None

    def test_the_fallback_is_never_matched_from_text(self):
        assert resolve_family("general") is None
        assert resolve_family("Any role") is None


class TestNormaliseLevel:
    @pytest.mark.parametrize(
        "text, expected",
        [
            ("Sr", "senior"),
            ("fresher", "entry"),
            ("junior", "entry"),
            ("senior-level", "senior"),
            ("Senior Level", "senior"),
            ("Tech Lead", "lead"),
            ("staff", "lead"),
            ("principal", "lead"),
            ("Intern", "intern"),
            ("Director", "executive"),
            ("VP of Sales", "executive"),
            ("mid-level", "mid"),
        ],
    )
    def test_common_values(self, text, expected):
        assert normalise_level(text).id == expected

    def test_values_the_jd_analyzer_returns_all_map(self):
        # jd_prompts.py lists these as the allowed role_level values.
        for value in ["junior", "mid", "senior", "lead", "principal", "staff"]:
            assert normalise_level(value) is not None, value

    def test_longer_phrase_beats_shorter(self):
        assert normalise_level("mid-senior level").id == "senior"

    @pytest.mark.parametrize(
        "text", [None, "", "  ", "Product Manager", "internal", "2 years"]
    )
    def test_no_match_is_none(self, text):
        assert normalise_level(text) is None


class TestNormaliseText:
    def test_punctuation_and_case(self):
        assert normalise_text("  Sr.  Dev/Ops! ") == "sr dev ops"

    def test_empty(self):
        assert normalise_text(None) == ""
        assert normalise_text("") == ""


# ── the link to the retriever ────────────────────────────────────────────────


class TestKnowledgeFilters:
    def test_family_and_level(self):
        assert knowledge_filters("marketing", "lead") == {
            "domain": "marketing",
            "role_family": "non_technical",
            "level": "senior",
        }

    def test_technical_family(self):
        got = knowledge_filters("software-engineering", "mid")
        assert got == {
            "domain": "software-engineering",
            "role_family": "technical",
            "level": "mid",
        }

    def test_nothing_given_means_no_filters(self):
        assert knowledge_filters() == {
            "domain": None,
            "role_family": None,
            "level": None,
        }

    def test_level_only_and_family_only(self):
        assert knowledge_filters(None, "intern")["level"] == "entry"
        assert knowledge_filters("hr")["level"] is None

    def test_the_fallback_family_adds_no_domain_or_track_filter(self):
        got = knowledge_filters(FALLBACK_FAMILY, "mid")
        assert got == {"domain": None, "role_family": None, "level": "mid"}

    def test_every_pair_is_accepted_by_the_retriever_checks(self):
        for family in list_families():
            for level in list_levels():
                got = knowledge_filters(family.id, level.id)
                assert got["role_family"] in ROLE_FAMILIES
                assert got["level"] in LEVELS

    def test_unknown_ids_raise(self):
        with pytest.raises(ValueError, match="unknown role family 'nope'"):
            knowledge_filters("nope")
        with pytest.raises(ValueError, match="unknown seniority level 'nope'"):
            knowledge_filters("hr", "nope")


# ── bad data is refused ──────────────────────────────────────────────────────


class TestValidation:
    def test_the_real_data_builds(self, data):
        assert build_registry(data) is not None

    def test_top_level_must_be_a_mapping(self):
        with pytest.raises(RoleRegistryError, match="must be a mapping"):
            build_registry(["nope"])

    def test_unknown_top_level_key(self, data):
        data["famlies"] = []
        with pytest.raises(RoleRegistryError, match="unknown top-level key"):
            build_registry(data)

    @pytest.mark.parametrize("key", ["families", "levels"])
    def test_lists_must_not_be_empty(self, data, key):
        data[key] = []
        with pytest.raises(
            RoleRegistryError, match=f"'{key}' must be a non-empty list"
        ):
            build_registry(data)

    def test_unknown_family_key_names_the_family(self, data):
        data["families"][0]["keyword"] = ["typo"]
        with pytest.raises(
            RoleRegistryError, match="software-engineering.*unknown key"
        ):
            build_registry(data)

    @pytest.mark.parametrize(
        "field", ["label", "track", "description", "example_roles"]
    )
    def test_family_required_fields(self, data, field):
        del data["families"][1][field]
        with pytest.raises(RoleRegistryError, match=f"'{field}' is required"):
            build_registry(data)

    def test_bad_family_id(self, data):
        data["families"][1]["id"] = "Data Science!"
        with pytest.raises(
            RoleRegistryError, match="lowercase letters, digits and hyphens"
        ):
            build_registry(data)

    def test_bad_track(self, data):
        data["families"][1]["track"] = "creative"
        with pytest.raises(RoleRegistryError, match="track must be one of"):
            build_registry(data)

    def test_all_is_not_a_track_for_a_normal_family(self, data):
        data["families"][1]["track"] = "all"
        with pytest.raises(RoleRegistryError, match="track must be one of"):
            build_registry(data)

    def test_duplicate_family_id(self, data):
        data["families"][2]["id"] = data["families"][1]["id"]
        with pytest.raises(RoleRegistryError, match="duplicate family id"):
            build_registry(data)

    def test_missing_fallback(self, data):
        data["families"] = [f for f in data["families"] if f["id"] != FALLBACK_FAMILY]
        with pytest.raises(
            RoleRegistryError, match="fallback family 'general' is missing"
        ):
            build_registry(data)

    def test_fallback_must_be_hidden_and_track_all(self, data):
        general = next(f for f in data["families"] if f["id"] == FALLBACK_FAMILY)
        general["selectable"] = True
        with pytest.raises(RoleRegistryError, match="selectable: false"):
            build_registry(data)
        general["selectable"] = False
        general["track"] = "technical"
        with pytest.raises(RoleRegistryError, match="track 'all'"):
            build_registry(data)

    def test_selectable_must_be_a_boolean(self, data):
        data["families"][1]["selectable"] = "yes"
        with pytest.raises(RoleRegistryError, match="true or false"):
            build_registry(data)

    def test_a_phrase_cannot_belong_to_two_families(self, data):
        data["families"][1]["keywords"].append(
            "Backend"
        )  # already Software engineering
        with pytest.raises(RoleRegistryError, match="belongs to both family"):
            build_registry(data)

    def test_blank_keyword_is_refused(self, data):
        data["families"][1]["keywords"].append("  ")
        with pytest.raises(RoleRegistryError, match="non-empty text"):
            build_registry(data)

    def test_keywords_must_be_a_list(self, data):
        data["families"][1]["keywords"] = "analytics"
        with pytest.raises(RoleRegistryError, match="'keywords' must be a list"):
            build_registry(data)

    def test_bad_knowledge_level(self, data):
        data["levels"][1]["knowledge_level"] = "expert"
        with pytest.raises(RoleRegistryError, match="knowledge_level must be one of"):
            build_registry(data)

    def test_all_three_knowledge_levels_must_be_used(self, data):
        for level in data["levels"]:
            if level["knowledge_level"] == "mid":
                level["knowledge_level"] = "senior"
        with pytest.raises(
            RoleRegistryError, match="no level uses knowledge_level mid"
        ):
            build_registry(data)

    @pytest.mark.parametrize("bad", [-1, 1.5, "2", True])
    def test_years_min_must_be_a_whole_number(self, data, bad):
        data["levels"][1]["years_min"] = bad
        with pytest.raises(
            RoleRegistryError, match="'years_min' must be a whole number"
        ):
            build_registry(data)

    def test_years_max_below_min(self, data):
        data["levels"][2]["years_min"] = 5
        data["levels"][2]["years_max"] = 2
        with pytest.raises(RoleRegistryError, match="years_max must not be below"):
            build_registry(data)

    def test_open_ended_years_max_is_allowed(self, data):
        assert data["levels"][-1]["years_max"] is None
        assert build_registry(data).list_levels()[-1].years_max is None

    def test_duplicate_level_id(self, data):
        data["levels"][2]["id"] = data["levels"][1]["id"]
        with pytest.raises(RoleRegistryError, match="duplicate level id"):
            build_registry(data)

    def test_an_alias_cannot_belong_to_two_levels(self, data):
        data["levels"][2]["aliases"].append("Fresher")  # already Entry
        with pytest.raises(RoleRegistryError, match="belongs to both level"):
            build_registry(data)


# ── loading from disk ────────────────────────────────────────────────────────


class TestLoading:
    def test_missing_file(self, tmp_path):
        with pytest.raises(RoleRegistryError, match="cannot read"):
            load_registry(tmp_path / "nope.yaml")

    def test_invalid_yaml(self, tmp_path):
        path = tmp_path / "bad.yaml"
        path.write_text("families: [unclosed", encoding="utf-8")
        with pytest.raises(RoleRegistryError, match="not valid YAML"):
            load_registry(path)

    def test_load_from_a_custom_path(self, tmp_path, raw):
        path: Path = tmp_path / "roles.yaml"
        path.write_text(yaml.safe_dump(raw), encoding="utf-8")
        assert len(load_registry(path).list_families()) == 12

    def test_default_registry_is_cached(self):
        assert get_registry() is get_registry()
