"""Checks on the interviewer guide files that ship with the app (Phase 9, task 7).

`test_interviewers.py` tests the loader with small guides built in the test. This file
tests the real files in `app/llm/interviewers/`. It cannot judge whether the wording makes
a good interviewer (that needs real transcripts: task 16). It can stop the mistakes a file
edit makes easily: a file for a type that does not exist, a panel guide with no voices, a
line pasted into two guides, a personal topic written as something to ask, a wording that
quietly assumes the role is software.

Every check on "each shipped guide" runs for every file in the folder, so a new guide is
covered the moment it is added.
"""

import re

import pytest

from app.registry import (
    FALLBACK_GUIDE,
    get_interview_type,
    get_interviewer_guide,
    get_interviewer_guides,
    get_registry,
    list_interview_types,
    types_without_guide,
)
from app.registry.interviewers import InterviewerGuide

LEVEL_IDS = tuple(lv.id for lv in get_registry().list_levels())
SHIPPED = get_interviewer_guides().ids()

# What each guide is expected to hold today: its version, and the names of its panel
# voices in order. Changing the order changes who asks which question, and a new version
# is stored with nothing yet, but wording changes should be deliberate: make them on
# purpose, raise the file's `version`, and update the line here in the same commit.
EXPECTED = {
    "general": (1, ()),
    "technical": (1, ()),
    "behavioral": (1, ()),
    "situational": (1, ()),
    "case": (1, ()),
    "panel": (1, ("Hiring manager", "HR representative", "Subject expert")),
    "phone-screen": (1, ()),
    "campus-hr": (1, ()),
    "board": (1, ("Chair", "Subject expert", "Independent member")),
}

# Topics an interviewer must never ask about. They may be written in a guide only to say
# "do not ask about this": that is, inside `avoid`, and nowhere else.
PERSONAL_TOPICS = re.compile(
    r"\b(caste|religion|marriage|marital|pregnan\w*|nationality|salary|earns|earned)\b",
    re.IGNORECASE,
)

# The guides are for any field. Role-specific wording comes from the family hint, so a
# guide that says "code" or "developer" would push every other field towards software.
SOFTWARE_WORDS = (
    "software",
    "programming",
    "coding",
    "algorithm",
    "database",
    "developer",
    "engineer",
    "debug",
    " api",
)


def _texts(guide: InterviewerGuide, *, with_avoid: bool = True) -> list[str]:
    """Every piece of wording in a guide, in a flat list."""
    found = [guide.persona, guide.style, guide.opening, guide.next_question]
    if with_avoid:
        found += list(guide.avoid)
    found += [v.name for v in guide.voices] + [v.concern for v in guide.voices]
    found += [note for _, note in guide.level_notes]
    return found


class TestPinned:
    @pytest.mark.parametrize("guide_id", sorted(EXPECTED))
    def test_version_and_voices(self, guide_id):
        version, voices = EXPECTED[guide_id]
        guide = get_interviewer_guide(guide_id)
        assert guide.id == guide_id
        assert guide.version == version
        assert tuple(v.name for v in guide.voices) == voices

    def test_a_new_guide_must_be_added_to_the_pins(self):
        added = "a guide file was added or removed: update EXPECTED here"
        assert set(SHIPPED) == set(EXPECTED), added

    def test_the_fallback_guide_is_shipped_and_is_a_single_interviewer(self):
        guide = get_interviewer_guide(FALLBACK_GUIDE)
        assert guide.id == "general"
        assert guide.voices == ()


class TestEveryShippedGuide:
    @pytest.mark.parametrize("guide_id", SHIPPED)
    def test_every_level_has_its_own_note(self, guide_id):
        guide = get_interviewer_guide(guide_id)
        notes = [note for _, note in guide.level_notes]
        assert [level for level, _ in guide.level_notes] == list(LEVEL_IDS)
        assert len(set(notes)) == len(LEVEL_IDS)

    @pytest.mark.parametrize("guide_id", SHIPPED)
    def test_no_line_is_repeated_inside_a_guide(self, guide_id):
        guide = get_interviewer_guide(guide_id)
        texts = _texts(guide)
        assert len(set(texts)) == len(texts)

    @pytest.mark.parametrize("guide_id", SHIPPED)
    def test_the_guide_forbids_two_questions_at_once(self, guide_id):
        avoid = " ".join(get_interviewer_guide(guide_id).avoid).lower()
        assert "two questions" in avoid

    @pytest.mark.parametrize("guide_id", SHIPPED)
    def test_the_guide_asks_for_one_question_at_a_time(self, guide_id):
        guide = get_interviewer_guide(guide_id)
        text = f"{guide.style} {guide.persona}".lower()
        assert any(
            phrase in text for phrase in ("one question", "each question", "at a time")
        ), guide_id

    @pytest.mark.parametrize("guide_id", SHIPPED)
    def test_a_personal_topic_appears_only_in_avoid(self, guide_id):
        guide = get_interviewer_guide(guide_id)
        for text in _texts(guide, with_avoid=False):
            assert not PERSONAL_TOPICS.search(text), (guide_id, text)

    def test_the_personal_topic_check_matches_whole_words_only(self):
        assert PERSONAL_TOPICS.search("Ask what they earned before.")
        assert PERSONAL_TOPICS.search("Ask about their Religion.")
        assert not PERSONAL_TOPICS.search("Ask what the candidate learned.")

    @pytest.mark.parametrize("guide_id", SHIPPED)
    def test_no_guide_assumes_the_role_is_software(self, guide_id):
        for text in _texts(get_interviewer_guide(guide_id)):
            for word in SOFTWARE_WORDS:
                assert word not in f" {text.lower()}", (guide_id, word, text)

    def test_no_wording_is_shared_between_two_guides(self):
        seen: dict[str, str] = {}
        for guide_id in SHIPPED:
            guide = get_interviewer_guide(guide_id)
            texts = [guide.persona, guide.style, guide.opening, guide.next_question]
            texts += [note for _, note in guide.level_notes]
            for text in texts:
                other = seen.setdefault(text, guide_id)
                assert other == guide_id, f"{other} and {guide_id}: {text}"


class TestMatchesTheType:
    """A guide belongs to a real interview type and follows how that type is delivered."""

    @pytest.mark.parametrize("guide_id", sorted(set(SHIPPED) - {FALLBACK_GUIDE}))
    def test_the_file_is_for_a_selectable_type(self, guide_id):
        found = get_interview_type(guide_id)
        assert found is not None and found.selectable

    @pytest.mark.parametrize("guide_id", SHIPPED)
    def test_a_panel_delivery_has_voices_and_no_other_delivery_has(self, guide_id):
        found = get_interview_type(guide_id)
        assert found is not None
        guide = get_interviewer_guide(guide_id)
        assert guide.is_panel == (found.delivery == "panel"), guide_id

    @pytest.mark.parametrize("guide_id", [g for g in SHIPPED if g != FALLBACK_GUIDE])
    def test_a_panel_guide_voices_the_panel_in_its_persona(self, guide_id):
        guide = get_interviewer_guide(guide_id)
        if guide.is_panel:
            assert "panel" in guide.persona.lower() or "board" in guide.persona.lower()


class TestEverySelectableTypeHasAGuide:
    """No type the app offers may run with `general` by accident."""

    def test_every_selectable_type_has_its_own_file(self):
        ids = [t.id for t in list_interview_types()]
        assert ids, "the registry offers no interview type"
        assert types_without_guide(ids) == ()

    def test_every_guide_but_general_belongs_to_a_selectable_type(self):
        selectable = {t.id for t in list_interview_types()}
        assert set(SHIPPED) - {FALLBACK_GUIDE} == selectable

    def test_the_types_that_cannot_run_yet_have_none(self):
        # P9-16: group discussion, presentation and aptitude are listed, not runnable.
        # When one becomes runnable it needs a guide, and this test then fails on the
        # test above instead of here.
        for item in list_interview_types(selectable_only=False):
            if not item.selectable and item.id != FALLBACK_GUIDE:
                assert item.id not in SHIPPED

    def test_the_guides_and_the_rubrics_cover_the_same_types(self):
        from app.registry import get_rubrics

        assert set(SHIPPED) == set(get_rubrics().ids())

    def test_a_missing_file_is_detected(self):
        assert types_without_guide(["technical", "no-such-type"]) == ("no-such-type",)


class TestKnownWordings:
    def test_the_case_guide_keeps_one_case_and_ends_on_a_recommendation(self):
        guide = get_interviewer_guide("case")
        text = guide.next_question.lower()
        assert "same case" in text
        assert "final question asks for the recommendation" in text

    def test_the_case_is_never_presented_as_a_real_event(self):
        avoid = " ".join(get_interviewer_guide("case").avoid).lower()
        assert "real event" in avoid

    def test_the_board_guide_does_not_name_a_law_as_fact(self):
        avoid = " ".join(get_interviewer_guide("board").avoid).lower()
        assert "reference material" in avoid

    def test_the_board_never_says_whether_an_answer_was_right(self):
        guide = get_interviewer_guide("board")
        assert "right or wrong" in " ".join(guide.avoid).lower()
        assert "do not react" in guide.style.lower()

    def test_the_technical_guide_never_teaches_during_the_interview(self):
        avoid = " ".join(get_interviewer_guide("technical").avoid).lower()
        assert "teaching" in avoid

    def test_the_phone_screen_never_asks_for_pay_history(self):
        avoid = " ".join(get_interviewer_guide("phone-screen").avoid).lower()
        assert "earn" in avoid

    def test_the_campus_guide_does_not_ask_about_family_background(self):
        avoid = " ".join(get_interviewer_guide("campus-hr").avoid).lower()
        assert "family background" in avoid and "caste" in avoid

    def test_the_behavioural_guide_leaves_hypotheticals_to_the_situational(self):
        avoid = " ".join(get_interviewer_guide("behavioral").avoid).lower()
        assert "situational" in avoid
        assert (
            "past experience"
            in " ".join(get_interviewer_guide("situational").avoid).lower()
        )

    def test_the_panel_checks_consistency_across_members(self):
        text = get_interviewer_guide("panel").next_question.lower()
        assert "consistency" in text

    def test_the_technical_guide_means_the_field_of_the_role(self):
        assert "field" in get_interviewer_guide("technical").persona.lower()
