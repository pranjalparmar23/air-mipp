"""Tests for the rubric registry (Phase 9, task 6, step 1).

The loader is checked with small rubrics built here, so a test does not depend on the
wording of the real files. The real `general.yaml` is checked separately: it must score
exactly as the evaluator always has.
"""

import copy
from pathlib import Path

import pytest
import yaml

from app.registry import (
    BANDS,
    FALLBACK_RUBRIC,
    Rubric,
    RubricRegistryError,
    get_rubric,
    get_rubrics,
    get_registry,
    list_interview_types,
    load_rubrics,
    types_without_rubric,
)
from app.registry.rubrics import (
    DEFAULT_RUBRICS_DIR,
    MAX_DIMENSIONS,
    MAX_SHORT_LENGTH,
    MIN_DIMENSIONS,
    build_rubric,
    build_rubrics,
)

LEVELS = get_registry().list_levels()
LEVEL_IDS = tuple(lv.id for lv in LEVELS)


def _dimension(key: str, weight: float) -> dict:
    return {
        "key": key,
        "label": key.replace("_", " ").title(),
        "short": key.title(),
        "weight": weight,
        "definition": f"What {key} measures.",
        "not_this": f"What {key} does not measure.",
        "anchors": {band: f"{key} at {band}" for band in BANDS},
    }


def _rubric(rubric_id: str = "demo") -> dict:
    return {
        "id": rubric_id,
        "version": 1,
        "audience": "A candidate in a demo interview.",
        "dimensions": [
            _dimension("alpha", 0.5),
            _dimension("beta", 0.3),
            _dimension("gamma", 0.2),
        ],
        "level_notes": {level: f"Note for {level}." for level in LEVEL_IDS},
        "fairness_notes": ["Judge content, not delivery."],
    }


def _build(data: dict, expected_id: str | None = "demo") -> Rubric:
    return build_rubric(data, expected_id=expected_id, levels=LEVELS)


def _write(folder: Path, name: str, data: dict) -> None:
    (folder / f"{name}.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")


# ── a valid rubric ──────────────────────────────────────────────────────────


class TestBuildRubric:
    def test_a_valid_rubric_is_built(self):
        rubric = _build(_rubric())
        assert rubric.id == "demo"
        assert rubric.version == 1
        assert rubric.keys == ("alpha", "beta", "gamma")
        assert [d.weight for d in rubric.dimensions] == [0.5, 0.3, 0.2]

    def test_ref_joins_the_id_and_the_version(self):
        data = _rubric()
        data["version"] = 3
        assert _build(data).ref == "demo-v3"

    def test_anchors_keep_the_band_order(self):
        rubric = _build(_rubric())
        assert [band for band, _ in rubric.dimensions[0].anchors] == list(BANDS)

    def test_level_notes_follow_the_registry_order(self):
        data = _rubric()
        data["level_notes"] = dict(reversed(list(data["level_notes"].items())))
        assert [lv for lv, _ in _build(data).level_notes] == list(LEVEL_IDS)

    def test_text_is_squeezed_to_one_line(self):
        data = _rubric()
        data["audience"] = "A candidate\n   in a   demo\ninterview.\n"
        data["dimensions"][0]["definition"] = "Line one\nline two"
        rubric = _build(data)
        assert rubric.audience == "A candidate in a demo interview."
        assert rubric.dimensions[0].definition == "Line one line two"

    def test_the_input_is_not_changed(self):
        data = _rubric()
        before = copy.deepcopy(data)
        _build(data)
        assert data == before

    def test_the_id_need_not_be_checked_against_a_name(self):
        assert _build(_rubric("anything"), expected_id=None).id == "anything"

    def test_the_rubric_is_frozen(self):
        rubric = _build(_rubric())
        with pytest.raises(AttributeError):
            rubric.version = 2  # type: ignore[misc]

    @pytest.mark.parametrize("count", range(MIN_DIMENSIONS, MAX_DIMENSIONS + 1))
    def test_three_to_five_dimensions_are_allowed(self, count):
        data = _rubric()
        data["dimensions"] = [
            _dimension(f"dim_{i}", round(1 / count, 6)) for i in range(count)
        ]
        # make the weights add up to exactly 1
        data["dimensions"][-1]["weight"] = round(
            1 - sum(d["weight"] for d in data["dimensions"][:-1]), 6
        )
        assert len(_build(data).dimensions) == count


# ── lookups on a rubric ─────────────────────────────────────────────────────


class TestRubricLookups:
    def test_dimension_by_key(self):
        rubric = _build(_rubric())
        assert rubric.dimension("beta").weight == 0.3  # type: ignore[union-attr]
        assert rubric.dimension("nope") is None

    @pytest.mark.parametrize("level", LEVEL_IDS)
    def test_level_note_for_every_level(self, level):
        assert _build(_rubric()).level_note(level) == f"Note for {level}."

    def test_level_note_ignores_case_and_spaces(self):
        assert _build(_rubric()).level_note("  SENIOR ") == "Note for senior."

    @pytest.mark.parametrize("level", [None, "", "wizard"])
    def test_level_note_is_empty_for_none_or_unknown(self, level):
        assert _build(_rubric()).level_note(level) == ""


# ── what is refused ─────────────────────────────────────────────────────────


class TestRefusals:
    @pytest.mark.parametrize("data", [None, [], "text", 3])
    def test_the_file_must_be_a_mapping(self, data):
        with pytest.raises(RubricRegistryError, match="must be a mapping"):
            _build(data)  # type: ignore[arg-type]

    def test_unknown_top_level_key(self):
        data = _rubric()
        data["colour"] = "red"
        with pytest.raises(RubricRegistryError, match="unknown key.*colour"):
            _build(data)

    @pytest.mark.parametrize(
        "key",
        ["id", "version", "audience", "dimensions", "level_notes", "fairness_notes"],
    )
    def test_each_top_level_key_is_required(self, key):
        data = _rubric()
        del data[key]
        with pytest.raises(RubricRegistryError, match=f"missing key.*{key}"):
            _build(data)

    def test_the_id_must_match_the_file_name(self):
        with pytest.raises(RubricRegistryError, match="does not match the file name"):
            _build(_rubric("other"), expected_id="demo")

    @pytest.mark.parametrize("bad", ["Demo", "has space", "-lead", "a_b", "", 5, None])
    def test_the_id_must_be_a_slug(self, bad):
        data = _rubric()
        data["id"] = bad
        with pytest.raises(RubricRegistryError, match="id must be"):
            _build(data, expected_id=None)

    @pytest.mark.parametrize("bad", [0, -1, 1.5, "1", True, None])
    def test_the_version_must_be_a_whole_number(self, bad):
        data = _rubric()
        data["version"] = bad
        with pytest.raises(RubricRegistryError, match="'version'"):
            _build(data)

    @pytest.mark.parametrize("bad", ["", "   ", None, 4, []])
    def test_the_audience_must_be_text(self, bad):
        data = _rubric()
        data["audience"] = bad
        with pytest.raises(RubricRegistryError, match="'audience'"):
            _build(data)


class TestDimensionRefusals:
    @pytest.mark.parametrize("count", [0, 1, 2, 6, 7])
    def test_the_number_of_dimensions_is_limited(self, count):
        data = _rubric()
        data["dimensions"] = [
            _dimension(f"d{i}", 1 / count if count else 1) for i in range(count)
        ]
        with pytest.raises(RubricRegistryError, match="3 to 5"):
            _build(data)

    def test_dimensions_must_be_a_list(self):
        data = _rubric()
        data["dimensions"] = {"alpha": 1}
        with pytest.raises(RubricRegistryError, match="3 to 5"):
            _build(data)

    def test_a_dimension_must_be_a_mapping(self):
        data = _rubric()
        data["dimensions"][1] = "beta"
        with pytest.raises(RubricRegistryError, match="entry must be a mapping"):
            _build(data)

    def test_unknown_dimension_key(self):
        data = _rubric()
        data["dimensions"][0]["colour"] = "red"
        with pytest.raises(RubricRegistryError, match="unknown key.*colour"):
            _build(data)

    @pytest.mark.parametrize(
        "field",
        ["key", "label", "short", "weight", "definition", "not_this", "anchors"],
    )
    def test_each_dimension_field_is_required(self, field):
        data = _rubric()
        del data["dimensions"][0][field]
        with pytest.raises(RubricRegistryError, match=f"missing key.*{field}"):
            _build(data)

    @pytest.mark.parametrize(
        "bad", ["Alpha", "alpha-beta", "alpha beta", "_alpha", "alpha_", "1a", "", 3]
    )
    def test_the_key_must_be_snake_case(self, bad):
        data = _rubric()
        data["dimensions"][0]["key"] = bad
        with pytest.raises(RubricRegistryError, match="snake_case"):
            _build(data)

    def test_a_key_may_not_repeat(self):
        data = _rubric()
        data["dimensions"][1]["key"] = "alpha"
        with pytest.raises(RubricRegistryError, match="'alpha' appears twice"):
            _build(data)

    @pytest.mark.parametrize("bad", ["", "   ", None, 3])
    @pytest.mark.parametrize("field", ["label", "short", "definition", "not_this"])
    def test_dimension_text_must_not_be_empty(self, field, bad):
        data = _rubric()
        data["dimensions"][0][field] = bad
        with pytest.raises(RubricRegistryError, match=f"'{field}'"):
            _build(data)

    def test_a_short_name_may_be_sixteen_characters(self):
        data = _rubric()
        data["dimensions"][0]["short"] = "x" * MAX_SHORT_LENGTH
        assert len(_build(data).dimensions[0].short) == MAX_SHORT_LENGTH

    @pytest.mark.parametrize("length", [MAX_SHORT_LENGTH + 1, 40])
    def test_a_longer_short_name_is_refused(self, length):
        data = _rubric()
        data["dimensions"][0]["short"] = "x" * length
        with pytest.raises(RubricRegistryError, match="16 characters or fewer"):
            _build(data)

    def test_the_short_name_is_read(self):
        assert _build(_rubric()).dimensions[1].short == "Beta"

    def test_a_short_name_is_squeezed_to_one_line(self):
        data = _rubric()
        data["dimensions"][0]["short"] = "Two\n  words\n"
        assert _build(data).dimensions[0].short == "Two words"

    @pytest.mark.parametrize("bad", [0, -0.1, 1.01, "0.5", None, True])
    def test_a_weight_must_be_a_share_of_one(self, bad):
        data = _rubric()
        data["dimensions"][0]["weight"] = bad
        with pytest.raises(RubricRegistryError, match="'weight'"):
            _build(data)

    @pytest.mark.parametrize("weights", [(0.5, 0.3, 0.1), (0.5, 0.3, 0.3), (1, 1, 1)])
    def test_the_weights_must_add_up_to_one(self, weights):
        data = _rubric()
        for dimension, weight in zip(data["dimensions"], weights):
            dimension["weight"] = weight
        with pytest.raises(RubricRegistryError, match="add up to 1"):
            _build(data)

    def test_decimal_weights_that_add_up_to_one_are_accepted(self):
        data = _rubric()
        for dimension, weight in zip(data["dimensions"], (0.35, 0.35, 0.3)):
            dimension["weight"] = weight
        assert len(_build(data).dimensions) == 3

    def test_a_weight_of_zero_is_refused_even_as_a_whole_number(self):
        data = _rubric()
        data["dimensions"] = data["dimensions"][:3]
        for dimension, weight in zip(data["dimensions"], (1, 0.0, 0.0)):
            dimension["weight"] = weight
        # 0 is refused: every dimension must count for something
        with pytest.raises(RubricRegistryError, match="above 0"):
            _build(data)


class TestAnchorRefusals:
    def test_anchors_must_be_a_mapping(self):
        data = _rubric()
        data["dimensions"][0]["anchors"] = list(BANDS)
        with pytest.raises(RubricRegistryError, match="'anchors' must be a mapping"):
            _build(data)

    @pytest.mark.parametrize("band", BANDS)
    def test_every_band_is_required(self, band):
        data = _rubric()
        del data["dimensions"][0]["anchors"][band]
        with pytest.raises(RubricRegistryError, match="exactly the bands"):
            _build(data)

    def test_an_extra_band_is_refused(self):
        data = _rubric()
        data["dimensions"][0]["anchors"]["10-12"] = "too high"
        with pytest.raises(RubricRegistryError, match="exactly the bands"):
            _build(data)

    def test_a_misspelt_band_is_refused(self):
        data = _rubric()
        anchors = data["dimensions"][0]["anchors"]
        anchors["9-9"] = anchors.pop("9-10")
        with pytest.raises(RubricRegistryError, match="exactly the bands"):
            _build(data)

    @pytest.mark.parametrize("bad", ["", "  ", None, 7])
    def test_an_anchor_must_be_text(self, bad):
        data = _rubric()
        data["dimensions"][0]["anchors"]["5-6"] = bad
        with pytest.raises(RubricRegistryError, match="anchors.5-6"):
            _build(data)

    def test_the_error_names_the_rubric_and_the_dimension(self):
        data = _rubric()
        data["dimensions"][1]["anchors"]["0-2"] = ""
        with pytest.raises(RubricRegistryError) as caught:
            _build(data)
        assert "'demo'" in str(caught.value)
        assert "'beta'" in str(caught.value)


class TestLevelNoteRefusals:
    def test_level_notes_must_be_a_mapping(self):
        data = _rubric()
        data["level_notes"] = ["intern"]
        with pytest.raises(
            RubricRegistryError, match="'level_notes' must be a mapping"
        ):
            _build(data)

    @pytest.mark.parametrize("level", LEVEL_IDS)
    def test_every_level_needs_a_note(self, level):
        data = _rubric()
        del data["level_notes"][level]
        with pytest.raises(RubricRegistryError, match=f"missing.*{level}"):
            _build(data)

    def test_an_unknown_level_is_refused(self):
        data = _rubric()
        data["level_notes"]["wizard"] = "Casts spells."
        with pytest.raises(RubricRegistryError, match="unknown wizard"):
            _build(data)

    @pytest.mark.parametrize("bad", ["", "  ", None, 3])
    def test_a_note_must_be_text(self, bad):
        data = _rubric()
        data["level_notes"]["senior"] = bad
        with pytest.raises(RubricRegistryError, match="level_notes.senior"):
            _build(data)


class TestFairnessRefusals:
    @pytest.mark.parametrize("bad", [[], None, "Be fair.", {"a": "b"}])
    def test_fairness_notes_must_be_a_non_empty_list(self, bad):
        data = _rubric()
        data["fairness_notes"] = bad
        with pytest.raises(RubricRegistryError, match="'fairness_notes'"):
            _build(data)

    @pytest.mark.parametrize("bad", ["", "  ", None, 3])
    def test_a_note_must_be_text(self, bad):
        data = _rubric()
        data["fairness_notes"] = ["Fine.", bad]
        with pytest.raises(RubricRegistryError, match="'fairness_notes'"):
            _build(data)


# ── the registry ────────────────────────────────────────────────────────────


def _registry(*ids: str):
    parsed = {name: _rubric(name) for name in ids}
    return build_rubrics(parsed, levels=LEVELS)


class TestRegistry:
    def test_lookup_by_id(self):
        registry = _registry(FALLBACK_RUBRIC, "demo")
        assert registry.get("demo").id == "demo"

    def test_lookup_ignores_case_and_spaces(self):
        registry = _registry(FALLBACK_RUBRIC, "demo")
        assert registry.get("  DEMO ").id == "demo"

    @pytest.mark.parametrize("missing", [None, "", "  ", "unknown", "case"])
    def test_a_type_without_a_file_gets_the_fallback(self, missing):
        registry = _registry(FALLBACK_RUBRIC, "demo")
        assert registry.get(missing).id == FALLBACK_RUBRIC

    def test_has_tells_a_real_file_from_the_fallback(self):
        registry = _registry(FALLBACK_RUBRIC, "demo")
        assert registry.has("demo")
        assert registry.has("  Demo ")
        assert registry.has("general")
        assert not registry.has("case")
        assert not registry.has(None)

    def test_ids_are_sorted(self):
        assert _registry("general", "zeta", "alpha").ids() == (
            "alpha",
            "general",
            "zeta",
        )

    def test_the_fallback_file_is_required(self):
        with pytest.raises(RubricRegistryError, match="fallback rubric 'general'"):
            _registry("demo")

    def test_a_bad_file_names_itself(self):
        parsed = {"general": _rubric("general"), "demo": _rubric("demo")}
        parsed["demo"]["version"] = 0
        with pytest.raises(RubricRegistryError, match="rubric 'demo'"):
            build_rubrics(parsed, levels=LEVELS)

    def test_a_file_whose_id_is_another_type_is_refused(self):
        parsed = {"general": _rubric("general"), "case": _rubric("technical")}
        with pytest.raises(RubricRegistryError, match="does not match the file name"):
            build_rubrics(parsed, levels=LEVELS)


class TestTypesWithoutRubric:
    def test_lists_the_types_with_no_file_in_the_order_given(self):
        registry = _registry(FALLBACK_RUBRIC, "technical")
        assert types_without_rubric(["case", "technical", "board"], registry) == (
            "case",
            "board",
        )

    def test_empty_when_every_type_has_a_file(self):
        registry = _registry(FALLBACK_RUBRIC, "technical")
        assert types_without_rubric(["technical"], registry) == ()

    def test_nothing_to_check(self):
        assert types_without_rubric([], _registry(FALLBACK_RUBRIC)) == ()


# ── loading from a folder ───────────────────────────────────────────────────


class TestLoadRubrics:
    def test_loads_every_yaml_file(self, tmp_path):
        _write(tmp_path, "general", _rubric("general"))
        _write(tmp_path, "demo", _rubric("demo"))
        assert load_rubrics(tmp_path, levels=LEVELS).ids() == ("demo", "general")

    def test_other_files_are_ignored(self, tmp_path):
        _write(tmp_path, "general", _rubric("general"))
        (tmp_path / "README.md").write_text("notes", encoding="utf-8")
        (tmp_path / "draft.yaml.bak").write_text("not yaml: [", encoding="utf-8")
        assert load_rubrics(tmp_path, levels=LEVELS).ids() == ("general",)

    def test_the_default_levels_come_from_the_role_registry(self, tmp_path):
        _write(tmp_path, "general", _rubric("general"))
        assert load_rubrics(tmp_path).get("general").level_note("senior")

    def test_a_missing_folder_is_refused(self, tmp_path):
        with pytest.raises(RubricRegistryError, match="not a directory"):
            load_rubrics(tmp_path / "nowhere", levels=LEVELS)

    def test_a_folder_with_no_files_has_no_fallback(self, tmp_path):
        with pytest.raises(RubricRegistryError, match="fallback rubric"):
            load_rubrics(tmp_path, levels=LEVELS)

    def test_invalid_yaml_names_the_file(self, tmp_path):
        _write(tmp_path, "general", _rubric("general"))
        (tmp_path / "broken.yaml").write_text("id: [unclosed", encoding="utf-8")
        with pytest.raises(
            RubricRegistryError, match=r"broken\.yaml is not valid YAML"
        ):
            load_rubrics(tmp_path, levels=LEVELS)

    def test_an_empty_file_is_refused(self, tmp_path):
        _write(tmp_path, "general", _rubric("general"))
        (tmp_path / "empty.yaml").write_text("", encoding="utf-8")
        with pytest.raises(RubricRegistryError, match="must be a mapping"):
            load_rubrics(tmp_path, levels=LEVELS)

    def test_a_folded_yaml_block_is_read_as_one_line(self, tmp_path):
        text = yaml.safe_dump(_rubric("general")).replace(
            "audience: A candidate in a demo interview.",
            "audience: >\n  A candidate\n  in a demo\n  interview.\n",
        )
        (tmp_path / "general.yaml").write_text(text, encoding="utf-8")
        assert load_rubrics(tmp_path, levels=LEVELS).get("general").audience == (
            "A candidate in a demo interview."
        )


# ── the real files ──────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _fresh_cache():
    get_rubrics.cache_clear()
    yield
    get_rubrics.cache_clear()


class TestShippedRubrics:
    def test_the_default_folder_is_inside_the_app(self):
        assert DEFAULT_RUBRICS_DIR.is_dir()
        assert DEFAULT_RUBRICS_DIR.parts[-3:] == ("app", "llm", "rubrics")

    def test_every_file_loads(self):
        assert FALLBACK_RUBRIC in get_rubrics().ids()

    def test_every_file_is_named_after_a_known_type_or_is_general(self):
        known = {t.id for t in list_interview_types(selectable_only=False)}
        for rubric_id in get_rubrics().ids():
            assert rubric_id in known, f"{rubric_id} is not an interview type"

    def test_no_rubric_belongs_to_a_type_the_app_cannot_run(self):
        runnable = {t.id for t in list_interview_types()}
        runnable.add(FALLBACK_RUBRIC)
        for rubric_id in get_rubrics().ids():
            assert rubric_id in runnable, f"{rubric_id} cannot run yet"

    def test_the_registry_is_loaded_once(self):
        assert get_rubrics() is get_rubrics()

    def test_get_rubric_with_no_type_is_general(self):
        assert get_rubric(None).id == FALLBACK_RUBRIC

    def test_every_shipped_rubric_says_content_is_judged_and_not_identity(self):
        """Each rubric must say, in some form, that content is judged and not delivery or
        identity. The exact words are free; the idea is not."""
        for rubric_id in get_rubrics().ids():
            text = " ".join(get_rubric(rubric_id).fairness_notes).lower()
            assert "content" in text or "said" in text, rubric_id
            assert "name" in text and "gender" in text, rubric_id


class TestGeneralRubric:
    """`general` is what every session scored before Phase 9. It must keep scoring so."""

    def test_it_has_the_four_dimensions_the_evaluator_always_had(self):
        assert get_rubric("general").keys == (
            "communication",
            "technical_knowledge",
            "problem_solving",
            "confidence",
        )

    def test_the_four_count_equally(self):
        # equal weights make the weighted mean the plain mean the evaluator used before
        weights = [d.weight for d in get_rubric("general").dimensions]
        assert weights == [0.25, 0.25, 0.25, 0.25]

    def test_it_starts_at_version_one(self):
        assert get_rubric("general").version == 1
        assert get_rubric("general").ref == "general-v1"

    def test_the_weighted_mean_equals_the_plain_mean(self):
        rubric = get_rubric("general")
        scores = {
            "communication": 8,
            "technical_knowledge": 5,
            "problem_solving": 6.5,
            "confidence": 9,
        }
        weighted = sum(d.weight * scores[d.key] for d in rubric.dimensions)
        assert weighted == pytest.approx(sum(scores.values()) / 4)

    def test_it_has_a_note_for_every_level(self):
        rubric = get_rubric("general")
        assert [lv for lv, _ in rubric.level_notes] == list(LEVEL_IDS)
        for level in LEVEL_IDS:
            assert rubric.level_note(level)

    def test_the_confidence_dimension_is_not_about_tone(self):
        # the evaluator must not reward a confident voice: the file says so
        dimension = get_rubric("general").dimension("confidence")
        assert dimension is not None
        assert "tone" in dimension.not_this.lower()

    def test_technical_knowledge_is_not_about_programming(self):
        dimension = get_rubric("general").dimension("technical_knowledge")
        assert dimension is not None
        assert "outside engineering" in dimension.not_this.lower()

    def test_the_anchors_get_better_from_band_to_band(self):
        # nothing can check quality, but the bands must at least all be different
        for dimension in get_rubric("general").dimensions:
            texts = [text for _, text in dimension.anchors]
            assert len(set(texts)) == len(BANDS), dimension.key
