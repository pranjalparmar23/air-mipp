"""Tests for the interviewer guide registry (Phase 9, task 7, step 1).

The loader is checked with small guides built here, so a test does not depend on the
wording of the real files. The real files are checked in `test_shipped_interviewers.py`.
"""

import copy
from pathlib import Path

import pytest
import yaml

from app.registry import (
    FALLBACK_GUIDE,
    GuideRegistryError,
    InterviewerGuide,
    get_interviewer_guide,
    get_interviewer_guides,
    get_registry,
    load_interviewer_guides,
    types_without_guide,
)
from app.registry.interviewers import (
    MAX_AVOID,
    MAX_LINE_LENGTH,
    MAX_VOICE_NAME_LENGTH,
    MAX_VOICES,
    MIN_VOICES,
    GuideRegistry,
    build_guide,
    build_guides,
)

LEVELS = get_registry().list_levels()
LEVEL_IDS = tuple(lv.id for lv in LEVELS)

TEXT_FIELDS = ("persona", "style", "opening", "next_question")


def _voice(name: str) -> dict:
    return {"name": name, "concern": f"What {name} cares about."}


def _guide(guide_id: str = "demo", voices: int = 0) -> dict:
    return {
        "id": guide_id,
        "version": 1,
        "persona": "A demo interviewer.",
        "style": "One question at a time.",
        "opening": "Start with the background.",
        "next_question": "Probe once, then move on.",
        "avoid": ["Asking two questions at once."],
        "voices": [_voice(f"Voice {i + 1}") for i in range(voices)],
        "level_notes": {level: f"Note for {level}." for level in LEVEL_IDS},
    }


def _build(data: dict, expected_id: str | None = "demo") -> InterviewerGuide:
    return build_guide(data, expected_id=expected_id, levels=LEVELS)


def _write(folder: Path, name: str, data: dict) -> None:
    (folder / f"{name}.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")


def test_the_limits_are_the_ones_the_design_chose():
    # The tests above read the limits from the module, so they would follow a change.
    # These numbers are a decision (see the guide authoring skill): changing one is a
    # change to every guide file's room, so it should be deliberate.
    assert MIN_VOICES == 2
    assert MAX_VOICES == 5
    assert MAX_AVOID == 8
    assert MAX_LINE_LENGTH == 400
    assert MAX_VOICE_NAME_LENGTH == 30


# ── a valid guide ───────────────────────────────────────────────────────────


class TestBuildGuide:
    def test_a_valid_guide_is_built(self):
        guide = _build(_guide())
        assert guide.id == "demo"
        assert guide.version == 1
        assert guide.persona == "A demo interviewer."
        assert guide.style == "One question at a time."
        assert guide.opening == "Start with the background."
        assert guide.next_question == "Probe once, then move on."
        assert guide.avoid == ("Asking two questions at once.",)
        assert guide.voices == ()
        assert guide.is_panel is False

    def test_ref_is_the_id_and_version(self):
        data = _guide()
        data["version"] = 3
        assert _build(data).ref == "demo-v3"

    def test_a_guide_is_immutable(self):
        guide = _build(_guide())
        with pytest.raises(AttributeError):
            guide.persona = "changed"  # type: ignore[misc]

    def test_the_input_is_not_changed(self):
        data = _guide(voices=2)
        before = copy.deepcopy(data)
        _build(data)
        assert data == before

    def test_the_id_may_be_omitted_from_the_check(self):
        assert _build(_guide("anything"), expected_id=None).id == "anything"

    def test_the_file_must_be_a_mapping(self):
        for bad in (None, [], "text", 3):
            with pytest.raises(GuideRegistryError, match="must be a mapping"):
                _build(bad)  # type: ignore[arg-type]


class TestIdAndKeys:
    def test_the_id_must_match_the_file_name(self):
        with pytest.raises(GuideRegistryError, match="does not match the file name"):
            _build(_guide("other"), expected_id="demo")

    @pytest.mark.parametrize("bad", ["Demo", "-demo", "de mo", "", "d_emo", 3, None])
    def test_a_bad_id_is_refused(self, bad):
        data = _guide()
        data["id"] = bad
        with pytest.raises(GuideRegistryError, match="id must be"):
            _build(data, expected_id=None)

    def test_an_unknown_key_is_refused(self):
        data = _guide()
        data["extra"] = 1
        with pytest.raises(GuideRegistryError, match="unknown key.*extra"):
            _build(data)

    @pytest.mark.parametrize(
        "key",
        [
            "version",
            "persona",
            "style",
            "opening",
            "next_question",
            "avoid",
            "voices",
            "level_notes",
        ],
    )
    def test_a_missing_key_is_refused(self, key):
        data = _guide()
        del data[key]
        with pytest.raises(GuideRegistryError, match=f"missing key.*{key}"):
            _build(data)

    @pytest.mark.parametrize("bad", [0, -1, True, False, "1", 1.5, None])
    def test_the_version_must_be_a_whole_number(self, bad):
        data = _guide()
        data["version"] = bad
        with pytest.raises(GuideRegistryError, match="'version' must be a whole"):
            _build(data)


# ── the text lines ──────────────────────────────────────────────────────────


class TestTextFields:
    @pytest.mark.parametrize("field", TEXT_FIELDS)
    @pytest.mark.parametrize("bad", ["", "   ", "\n", None, 3, ["a"]])
    def test_an_empty_or_non_text_line_is_refused(self, field, bad):
        data = _guide()
        data[field] = bad
        with pytest.raises(GuideRegistryError, match=f"'{field}' must be a non-empty"):
            _build(data)

    @pytest.mark.parametrize("field", TEXT_FIELDS)
    def test_a_line_that_is_too_long_is_refused(self, field):
        data = _guide()
        data[field] = "x" * (MAX_LINE_LENGTH + 1)
        with pytest.raises(GuideRegistryError, match="characters or fewer"):
            _build(data)

    @pytest.mark.parametrize("field", TEXT_FIELDS)
    def test_a_line_at_the_limit_is_kept(self, field):
        data = _guide()
        data[field] = "x" * MAX_LINE_LENGTH
        assert getattr(_build(data), field) == "x" * MAX_LINE_LENGTH

    def test_white_space_is_squeezed_to_one_line(self):
        data = _guide()
        data["persona"] = "  A  kind\n   interviewer.\n"
        assert _build(data).persona == "A kind interviewer."

    @pytest.mark.parametrize("brace", ["{", "}", "{name}"])
    def test_a_curly_brace_is_refused_in_every_text_place(self, brace):
        places = []
        for field in TEXT_FIELDS:
            data = _guide()
            data[field] = f"text {brace} text"
            places.append(data)
        data = _guide()
        data["avoid"] = [f"text {brace}"]
        places.append(data)
        data = _guide(voices=2)
        data["voices"][1]["concern"] = f"cares {brace}"
        places.append(data)
        data = _guide(voices=2)
        data["voices"][0]["name"] = f"Boss {brace}"
        places.append(data)
        data = _guide()
        data["level_notes"]["mid"] = f"note {brace}"
        places.append(data)
        assert len(places) == len(TEXT_FIELDS) + 4
        for data in places:
            with pytest.raises(GuideRegistryError, match="curly brace"):
                _build(data)


class TestAvoid:
    @pytest.mark.parametrize("bad", [None, "text", {}, []])
    def test_avoid_must_be_a_non_empty_list(self, bad):
        data = _guide()
        data["avoid"] = bad
        with pytest.raises(GuideRegistryError, match="'avoid' must be a list"):
            _build(data)

    def test_too_many_lines_are_refused(self):
        data = _guide()
        data["avoid"] = [f"line {i}" for i in range(MAX_AVOID + 1)]
        with pytest.raises(GuideRegistryError, match="'avoid' must be a list"):
            _build(data)

    def test_the_most_lines_allowed_are_kept_in_order(self):
        data = _guide()
        data["avoid"] = [f"line {i}" for i in range(MAX_AVOID)]
        assert _build(data).avoid == tuple(f"line {i}" for i in range(MAX_AVOID))

    @pytest.mark.parametrize("bad", ["", "  ", None, 3])
    def test_every_line_must_be_text(self, bad):
        data = _guide()
        data["avoid"] = ["fine", bad]
        with pytest.raises(GuideRegistryError, match="'avoid' must be a non-empty"):
            _build(data)


# ── voices ──────────────────────────────────────────────────────────────────


class TestVoices:
    def test_no_voices_is_a_single_interviewer(self):
        guide = _build(_guide(voices=0))
        assert guide.voices == ()
        assert guide.is_panel is False

    @pytest.mark.parametrize("count", [MIN_VOICES, 3, MAX_VOICES])
    def test_a_panel_of_two_to_five_is_built_in_order(self, count):
        guide = _build(_guide(voices=count))
        assert guide.is_panel is True
        assert [v.name for v in guide.voices] == [
            f"Voice {i + 1}" for i in range(count)
        ]
        assert guide.voices[0].concern == "What Voice 1 cares about."

    @pytest.mark.parametrize("count", [1, MAX_VOICES + 1])
    def test_a_panel_of_the_wrong_size_is_refused(self, count):
        with pytest.raises(GuideRegistryError, match="'voices' must be empty or have"):
            _build(_guide(voices=count))

    @pytest.mark.parametrize("bad", [None, "text", {}, 3])
    def test_voices_must_be_a_list(self, bad):
        data = _guide()
        data["voices"] = bad
        with pytest.raises(GuideRegistryError, match="'voices' must be a list"):
            _build(data)

    def test_a_voice_must_be_a_mapping(self):
        data = _guide(voices=2)
        data["voices"][1] = "Boss"
        with pytest.raises(GuideRegistryError, match="voice 2.*must be a mapping"):
            _build(data)

    def test_an_unknown_voice_key_is_refused(self):
        data = _guide(voices=2)
        data["voices"][0]["role"] = "x"
        with pytest.raises(GuideRegistryError, match="voice 1.*unknown key.*role"):
            _build(data)

    @pytest.mark.parametrize("key", ["name", "concern"])
    def test_a_missing_voice_key_is_refused(self, key):
        data = _guide(voices=2)
        del data["voices"][1][key]
        with pytest.raises(GuideRegistryError, match=f"voice 2.*missing key.*{key}"):
            _build(data)

    def test_a_voice_name_may_not_be_empty(self):
        data = _guide(voices=2)
        data["voices"][0]["name"] = " "
        with pytest.raises(GuideRegistryError, match="'name' must be a non-empty"):
            _build(data)

    def test_a_voice_name_may_not_contain_a_colon(self):
        data = _guide(voices=2)
        data["voices"][0]["name"] = "Boss: HR"
        with pytest.raises(GuideRegistryError, match="must not contain a colon"):
            _build(data)

    def test_a_voice_name_has_a_length_limit(self):
        data = _guide(voices=2)
        data["voices"][0]["name"] = "x" * (MAX_VOICE_NAME_LENGTH + 1)
        with pytest.raises(GuideRegistryError, match="'name' must be 30 characters"):
            _build(data)
        data["voices"][0]["name"] = "x" * MAX_VOICE_NAME_LENGTH
        assert len(_build(data).voices[0].name) == MAX_VOICE_NAME_LENGTH

    def test_two_voices_may_not_share_a_name_even_in_another_case(self):
        data = _guide(voices=2)
        data["voices"][1]["name"] = "VOICE 1"
        with pytest.raises(GuideRegistryError, match="appears twice"):
            _build(data)

    def test_the_voice_concern_may_not_be_empty(self):
        data = _guide(voices=2)
        data["voices"][1]["concern"] = ""
        with pytest.raises(GuideRegistryError, match="'concern' must be a non-empty"):
            _build(data)


class TestVoiceFor:
    def test_a_single_interviewer_has_no_voice(self):
        guide = _build(_guide())
        assert guide.voice_for(1) is None
        assert guide.voice_for(5) is None

    def test_the_voices_take_turns_and_start_again(self):
        guide = _build(_guide(voices=3))
        names = [guide.voice_for(n).name for n in range(1, 8)]  # type: ignore[union-attr]
        assert names == [
            "Voice 1",
            "Voice 2",
            "Voice 3",
            "Voice 1",
            "Voice 2",
            "Voice 3",
            "Voice 1",
        ]

    @pytest.mark.parametrize("number", [0, -1, -50])
    def test_a_number_below_one_is_the_first_voice(self, number):
        guide = _build(_guide(voices=3))
        assert guide.voice_for(number) == guide.voices[0]


# ── level notes ─────────────────────────────────────────────────────────────


class TestLevelNotes:
    def test_the_notes_follow_the_order_of_the_levels(self):
        data = _guide()
        data["level_notes"] = {
            level: f"Note for {level}." for level in reversed(LEVEL_IDS)
        }
        assert tuple(level for level, _ in _build(data).level_notes) == LEVEL_IDS

    def test_a_missing_level_is_refused(self):
        data = _guide()
        del data["level_notes"]["senior"]
        with pytest.raises(GuideRegistryError, match="missing senior"):
            _build(data)

    def test_an_unknown_level_is_refused(self):
        data = _guide()
        data["level_notes"]["wizard"] = "x"
        with pytest.raises(GuideRegistryError, match="unknown wizard"):
            _build(data)

    @pytest.mark.parametrize("bad", [None, [], "text"])
    def test_level_notes_must_be_a_mapping(self, bad):
        data = _guide()
        data["level_notes"] = bad
        with pytest.raises(GuideRegistryError, match="'level_notes' must be a mapping"):
            _build(data)

    def test_a_level_note_may_not_be_empty(self):
        data = _guide()
        data["level_notes"]["lead"] = ""
        with pytest.raises(GuideRegistryError, match="level_notes.lead"):
            _build(data)

    def test_level_note_looks_up_one_level(self):
        guide = _build(_guide())
        assert guide.level_note("senior") == "Note for senior."
        assert guide.level_note(" Senior ") == "Note for senior."

    @pytest.mark.parametrize("level", [None, "", "wizard"])
    def test_level_note_is_empty_for_none_or_unknown(self, level):
        assert _build(_guide()).level_note(level) == ""


# ── the registry and loading ────────────────────────────────────────────────


class TestRegistry:
    def _registry(self) -> GuideRegistry:
        return build_guides(
            {"general": _guide("general"), "panel": _guide("panel", voices=3)},
            levels=LEVELS,
        )

    def test_ids_are_sorted(self):
        assert self._registry().ids() == ("general", "panel")

    def test_has_ignores_case_and_space_and_none(self):
        registry = self._registry()
        assert registry.has(" Panel ") is True
        assert registry.has("technical") is False
        assert registry.has(None) is False
        assert registry.has("") is False

    def test_get_returns_the_guide_of_the_type(self):
        assert self._registry().get("PANEL").id == "panel"

    @pytest.mark.parametrize("type_id", [None, "", "  ", "unknown"])
    def test_get_falls_back_to_general(self, type_id):
        assert self._registry().get(type_id).id == FALLBACK_GUIDE

    def test_the_fallback_guide_is_required(self):
        with pytest.raises(GuideRegistryError, match="fallback guide 'general'"):
            build_guides({"panel": _guide("panel")}, levels=LEVELS)

    def test_a_file_whose_id_does_not_match_its_name_is_refused(self):
        with pytest.raises(GuideRegistryError, match="does not match the file name"):
            build_guides(
                {"general": _guide("general"), "panel": _guide("board")}, levels=LEVELS
            )

    def test_types_without_guide_keeps_the_given_order(self):
        registry = self._registry()
        assert types_without_guide(["technical", "panel", "board"], registry) == (
            "technical",
            "board",
        )
        assert types_without_guide(["panel", "general"], registry) == ()
        assert types_without_guide([], registry) == ()


class TestLoad:
    def test_every_yaml_file_is_loaded_and_other_files_are_ignored(self, tmp_path):
        _write(tmp_path, "general", _guide("general"))
        _write(tmp_path, "panel", _guide("panel", voices=2))
        (tmp_path / "notes.txt").write_text("not a guide", encoding="utf-8")
        registry = load_interviewer_guides(tmp_path)
        assert registry.ids() == ("general", "panel")
        assert registry.get("panel").is_panel is True

    def test_the_folder_may_be_given_as_text(self, tmp_path):
        _write(tmp_path, "general", _guide("general"))
        assert load_interviewer_guides(str(tmp_path)).ids() == ("general",)

    def test_an_empty_file_is_refused_as_not_a_mapping(self, tmp_path):
        _write(tmp_path, "general", _guide("general"))
        (tmp_path / "panel.yaml").write_text("", encoding="utf-8")
        with pytest.raises(
            GuideRegistryError, match="guide 'panel'.*must be a mapping"
        ):
            load_interviewer_guides(tmp_path)

    def test_a_missing_folder_is_refused(self, tmp_path):
        with pytest.raises(GuideRegistryError, match="is not a directory"):
            load_interviewer_guides(tmp_path / "nope")

    def test_an_empty_folder_has_no_fallback(self, tmp_path):
        with pytest.raises(GuideRegistryError, match="fallback guide"):
            load_interviewer_guides(tmp_path)

    def test_broken_yaml_is_refused_with_the_file_name(self, tmp_path):
        _write(tmp_path, "general", _guide("general"))
        (tmp_path / "bad.yaml").write_text("a: [unclosed", encoding="utf-8")
        with pytest.raises(GuideRegistryError, match="bad.yaml is not valid YAML"):
            load_interviewer_guides(tmp_path)

    def test_a_rule_break_in_one_file_names_the_guide(self, tmp_path):
        _write(tmp_path, "general", _guide("general"))
        broken = _guide("panel")
        broken["avoid"] = []
        _write(tmp_path, "panel", broken)
        with pytest.raises(GuideRegistryError, match="guide 'panel'"):
            load_interviewer_guides(tmp_path)

    def test_the_levels_can_be_given(self, tmp_path):
        _write(tmp_path, "general", _guide("general"))
        with pytest.raises(GuideRegistryError, match="level_notes"):
            load_interviewer_guides(tmp_path, levels=LEVELS[:3])


class TestCachedLookups:
    def test_get_interviewer_guide_uses_the_shipped_files(self):
        assert get_interviewer_guide(None).id == FALLBACK_GUIDE
        assert get_interviewer_guide("no-such-type").id == FALLBACK_GUIDE

    def test_the_registry_is_loaded_once(self):
        assert get_interviewer_guides() is get_interviewer_guides()
