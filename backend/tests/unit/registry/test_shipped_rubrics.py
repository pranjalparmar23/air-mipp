"""Checks on the rubric files that ship with the app (Phase 9, task 6).

`test_rubrics.py` tests the loader with small rubrics built in the test. This file tests
the real files in `app/llm/rubrics/`. It cannot judge whether the wording is good (that
needs people and real transcripts: task 16). It can stop the mistakes a file edit makes
easily: a changed key or weight with no version bump, braces that would break the prompt,
two anchors that were pasted twice, a dimension that has quietly dropped out of its type.

Every check on "each shipped rubric" runs for every file in the folder, so a new rubric is
covered the moment it is added.
"""

import pytest

from app.registry import (
    BANDS,
    FALLBACK_RUBRIC,
    get_interview_type,
    get_registry,
    get_rubric,
    get_rubrics,
    list_interview_types,
    types_without_rubric,
)
from app.registry.rubrics import MAX_SHORT_LENGTH, Rubric

LEVEL_IDS = tuple(lv.id for lv in get_registry().list_levels())
SHIPPED = get_rubrics().ids()


@pytest.fixture(autouse=True)
def _fresh_cache():
    get_rubrics.cache_clear()
    yield
    get_rubrics.cache_clear()


def _texts(rubric: Rubric) -> list[str]:
    """Every piece of wording in a rubric, in a flat list."""
    found = [rubric.audience, *rubric.fairness_notes]
    found += [note for _, note in rubric.level_notes]
    for item in rubric.dimensions:
        found += [item.label, item.definition, item.not_this]
        found += [text for _, text in item.anchors]
    return found


# What each rubric is expected to hold today. A change to a key or a weight is a change to
# stored feedback and to every score: make it on purpose, raise the file's `version`, and
# update the line here in the same commit.
EXPECTED = {
    "general": (
        1,
        (
            ("communication", 0.25),
            ("technical_knowledge", 0.25),
            ("problem_solving", 0.25),
            ("confidence", 0.25),
        ),
    ),
    "technical": (
        1,
        (
            ("field_knowledge", 0.30),
            ("problem_solving", 0.25),
            ("application", 0.25),
            ("explanation", 0.20),
        ),
    ),
    "behavioral": (
        1,
        (
            ("structure", 0.20),
            ("ownership", 0.25),
            ("conflict_pressure", 0.20),
            ("self_awareness", 0.20),
            ("motivation_fit", 0.15),
        ),
    ),
    "situational": (
        1,
        (
            ("judgement", 0.25),
            ("prioritising", 0.20),
            ("procedure", 0.20),
            ("communication_under_pressure", 0.15),
            ("ethics", 0.20),
        ),
    ),
    "case": (
        1,
        (
            ("structuring", 0.25),
            ("analysis", 0.25),
            ("prioritising", 0.15),
            ("recommendation", 0.20),
            ("communication", 0.15),
        ),
    ),
    "panel": (
        1,
        (
            ("consistency", 0.25),
            ("addressing_each_person", 0.20),
            ("follow_ups", 0.30),
            ("composure", 0.25),
        ),
    ),
    "phone-screen": (
        1,
        (
            ("introduction", 0.20),
            ("motivation", 0.20),
            ("requirements", 0.25),
            ("logistics", 0.15),
            ("concision", 0.20),
        ),
    ),
    "campus-hr": (
        1,
        (
            ("self_introduction", 0.20),
            ("strengths_gaps", 0.20),
            ("studies_projects", 0.25),
            ("company_motivation", 0.15),
            ("communication", 0.20),
        ),
    ),
    "board": (
        1,
        (
            ("field_and_rules", 0.25),
            ("judgement_ethics", 0.25),
            ("composure", 0.15),
            ("record", 0.15),
            ("staying_on_question", 0.20),
        ),
    ),
}


# The short names are written beside the corners of the radar chart on the feedback screen.
# `general` keeps the names that screen used before rubrics existed.
SHORTS = {
    "general": ("Comm.", "Technical", "Problem solving", "Confidence"),
    "technical": ("Knowledge", "Problem solving", "Application", "Explaining"),
    "behavioral": (
        "Structure",
        "Ownership",
        "Conflict",
        "Self-awareness",
        "Motivation",
    ),
    "situational": (
        "Judgement",
        "Priorities",
        "Procedure",
        "Under pressure",
        "Ethics",
    ),
    "case": (
        "Structure",
        "Analysis",
        "Priorities",
        "Recommendation",
        "Communication",
    ),
    "panel": ("Consistency", "Each person", "Follow-ups", "Composure"),
    "phone-screen": (
        "Introduction",
        "Motivation",
        "Requirements",
        "Availability",
        "Concision",
    ),
    "campus-hr": (
        "Introduction",
        "Strengths & gaps",
        "Studies",
        "Company fit",
        "Communication",
    ),
    "board": (
        "Field & rules",
        "Judgement",
        "Composure",
        "Record",
        "On the question",
    ),
}


class TestPinned:
    @pytest.mark.parametrize("rubric_id", sorted(EXPECTED))
    def test_version_keys_and_weights(self, rubric_id):
        version, dimensions = EXPECTED[rubric_id]
        rubric = get_rubric(rubric_id)
        assert rubric.id == rubric_id
        assert rubric.version == version
        assert tuple((d.key, d.weight) for d in rubric.dimensions) == dimensions

    def test_a_new_rubric_must_be_added_to_the_pins(self):
        added = "a rubric file was added or removed: update EXPECTED and SHORTS here"
        assert set(SHIPPED) == set(EXPECTED), added
        assert set(SHIPPED) == set(SHORTS), added

    @pytest.mark.parametrize("rubric_id", sorted(SHORTS))
    def test_the_short_names(self, rubric_id):
        shorts = tuple(d.short for d in get_rubric(rubric_id).dimensions)
        assert shorts == SHORTS[rubric_id]


class TestEveryShippedRubric:
    @pytest.mark.parametrize("rubric_id", SHIPPED)
    def test_the_weights_add_up_to_one(self, rubric_id):
        total = sum(d.weight for d in get_rubric(rubric_id).dimensions)
        assert total == pytest.approx(1.0)

    @pytest.mark.parametrize("rubric_id", SHIPPED)
    def test_no_braces_in_any_wording(self, rubric_id):
        """The wording goes into a prompt template, where a brace is a field. The
        evaluator escapes it, but a brace in a file is a mistake worth catching early.
        """
        for text in _texts(get_rubric(rubric_id)):
            assert "{" not in text and "}" not in text, text

    @pytest.mark.parametrize("rubric_id", SHIPPED)
    def test_the_anchors_of_a_dimension_are_all_different(self, rubric_id):
        for dimension in get_rubric(rubric_id).dimensions:
            texts = [text for _, text in dimension.anchors]
            assert len(set(texts)) == len(BANDS), dimension.key

    @pytest.mark.parametrize("rubric_id", SHIPPED)
    def test_no_anchor_is_used_by_two_dimensions(self, rubric_id):
        seen: dict[str, str] = {}
        for dimension in get_rubric(rubric_id).dimensions:
            for _, text in dimension.anchors:
                other = seen.setdefault(text, dimension.key)
                assert other == dimension.key, f"{other} and {dimension.key}: {text}"

    @pytest.mark.parametrize("rubric_id", SHIPPED)
    def test_a_dimension_says_what_it_is_not(self, rubric_id):
        for dimension in get_rubric(rubric_id).dimensions:
            assert dimension.not_this != dimension.definition, dimension.key

    @pytest.mark.parametrize("rubric_id", SHIPPED)
    def test_short_names_fit_a_chart_and_are_not_repeated(self, rubric_id):
        shorts = [d.short for d in get_rubric(rubric_id).dimensions]
        assert len(set(shorts)) == len(shorts)
        for short in shorts:
            assert 0 < len(short) <= MAX_SHORT_LENGTH, short
            assert short == short.strip() and "\n" not in short

    @pytest.mark.parametrize("rubric_id", SHIPPED)
    def test_labels_are_not_repeated(self, rubric_id):
        labels = [d.label for d in get_rubric(rubric_id).dimensions]
        assert len(set(labels)) == len(labels)

    @pytest.mark.parametrize("rubric_id", SHIPPED)
    def test_every_level_has_its_own_note(self, rubric_id):
        notes = [note for _, note in get_rubric(rubric_id).level_notes]
        assert [lv for lv, _ in get_rubric(rubric_id).level_notes] == list(LEVEL_IDS)
        assert len(set(notes)) == len(LEVEL_IDS)

    @pytest.mark.parametrize("rubric_id", SHIPPED)
    def test_the_fairness_notes_cover_the_basics(self, rubric_id):
        text = " ".join(get_rubric(rubric_id).fairness_notes).lower()
        for needed in ("name", "gender", "age", "nationality", "school", "length"):
            assert needed in text, f"{rubric_id} does not mention {needed}"
        assert "spoken" in text and "typed" in text

    @pytest.mark.parametrize("rubric_id", SHIPPED)
    def test_a_rubric_never_scores_delivery(self, rubric_id):
        """Accent, tone and speed must not appear as something that earns marks. They
        may appear only in a `not_this` or in the fairness notes."""
        rubric = get_rubric(rubric_id)
        for dimension in rubric.dimensions:
            for field in (dimension.definition, *(t for _, t in dimension.anchors)):
                for word in ("accent", "tone of voice", "fluent", "charisma"):
                    assert word not in field.lower(), (dimension.key, word)

    @pytest.mark.parametrize("rubric_id", SHIPPED)
    def test_the_ids_are_the_file_names_and_selectable_types(self, rubric_id):
        if rubric_id == FALLBACK_RUBRIC:
            return
        found = get_interview_type(rubric_id)
        assert found is not None and found.selectable


class TestEverySelectableTypeHasARubric:
    """No type the app offers may be scored with `general` by accident."""

    def test_every_selectable_type_has_its_own_file(self):
        ids = [t.id for t in list_interview_types()]
        assert ids, "the registry offers no interview type"
        assert types_without_rubric(ids) == ()

    def test_every_rubric_but_general_belongs_to_a_selectable_type(self):
        selectable = {t.id for t in list_interview_types()}
        assert set(SHIPPED) - {FALLBACK_RUBRIC} == selectable

    def test_the_types_that_cannot_run_yet_have_none(self):
        # P9-16: group discussion, presentation and aptitude are listed, not runnable.
        # When one becomes runnable it needs a rubric, and this test then fails on the
        # test above instead of here.
        for item in list_interview_types(selectable_only=False):
            if not item.selectable and item.id != FALLBACK_RUBRIC:
                assert item.id not in SHIPPED

    def test_a_missing_file_is_detected(self):
        assert types_without_rubric(["technical", "no-such-type"]) == ("no-such-type",)


class TestMatchesTheType:
    """A rubric must grow out of what its interview type says it looks at."""

    @pytest.mark.parametrize("rubric_id", sorted(set(SHIPPED) - {FALLBACK_RUBRIC}))
    def test_it_has_about_one_dimension_for_each_focus_item(self, rubric_id):
        focus = get_interview_type(rubric_id).focus  # type: ignore[union-attr]
        count = len(get_rubric(rubric_id).dimensions)
        assert len(focus) - 1 <= count <= len(focus)

    @pytest.mark.parametrize("rubric_id", sorted(set(SHIPPED) - {FALLBACK_RUBRIC}))
    def test_no_single_dimension_dominates_or_is_a_token(self, rubric_id):
        """The heaviest dimension may not outweigh the others together by much: a rubric
        led by a single dimension is that dimension with decoration."""
        weights = [d.weight for d in get_rubric(rubric_id).dimensions]
        assert max(weights) <= 0.4
        assert min(weights) >= 0.1


class TestKnownWordings:
    def test_technical_means_the_field_of_the_role(self):
        notes = " ".join(get_rubric("technical").fairness_notes).lower()
        assert "programming" in notes

    def test_behavioral_does_not_mark_down_a_team_credit(self):
        notes = " ".join(get_rubric("behavioral").fairness_notes).lower()
        assert "team" in notes

    def test_behavioral_accepts_examples_from_outside_paid_work(self):
        notes = " ".join(get_rubric("behavioral").fairness_notes).lower()
        assert "volunteering" in notes

    def test_situational_scores_the_reasoning_not_the_opinion(self):
        notes = " ".join(get_rubric("situational").fairness_notes).lower()
        assert "reasoning" in notes and "opinion" in notes

    def test_case_does_not_require_a_named_framework(self):
        notes = " ".join(get_rubric("case").fairness_notes).lower()
        assert "framework" in notes
        structuring = get_rubric("case").dimension("structuring")
        assert structuring is not None and "framework" in structuring.not_this.lower()

    def test_campus_hr_ignores_the_college_and_the_marks(self):
        notes = " ".join(get_rubric("campus-hr").fairness_notes).lower()
        assert "college" in notes and "marks" in notes

    def test_phone_screen_does_not_score_the_size_of_a_salary(self):
        notes = " ".join(get_rubric("phone-screen").fairness_notes).lower()
        assert "salary" in notes

    def test_phone_screen_does_not_score_personal_circumstances(self):
        notes = " ".join(get_rubric("phone-screen").fairness_notes).lower()
        assert "personal circumstances" in notes
        logistics = get_rubric("phone-screen").dimension("logistics")
        assert logistics is not None
        assert "personal circumstance" in logistics.not_this.lower()

    def test_board_favours_no_political_position(self):
        notes = " ".join(get_rubric("board").fairness_notes).lower()
        assert "political" in notes

    def test_panel_does_not_mark_down_asking_for_a_repeat(self):
        notes = " ".join(get_rubric("panel").fairness_notes).lower()
        assert "repeated" in notes

    def test_panel_composure_is_not_about_nervousness(self):
        composure = get_rubric("panel").dimension("composure")
        assert composure is not None
        assert "nervousness" in composure.not_this.lower()
