"""Checks on the interviewer guide files that ship with the app (Phase 9, task 7).

These read the real files in `app/llm/interviewers/`. They hold the facts that must not
change by accident: the fallback guide exists, and every file passes the loader.
"""

from app.registry import (
    FALLBACK_GUIDE,
    get_interviewer_guide,
    get_interviewer_guides,
    get_registry,
)

LEVEL_IDS = tuple(lv.id for lv in get_registry().list_levels())


def test_the_fallback_guide_is_shipped_and_is_a_single_interviewer():
    guide = get_interviewer_guide(FALLBACK_GUIDE)
    assert guide.id == "general"
    assert guide.version == 1
    assert guide.voices == ()


def test_every_shipped_guide_has_a_note_for_every_level_and_some_avoid_lines():
    registry = get_interviewer_guides()
    assert registry.ids()
    for guide_id in registry.ids():
        guide = registry.get(guide_id)
        assert guide.id == guide_id
        assert tuple(level for level, _ in guide.level_notes) == LEVEL_IDS
        assert guide.avoid


def test_the_general_guide_asks_for_one_question_at_a_time():
    # The tracker and the old prompt both rely on a single question per turn.
    guide = get_interviewer_guide("general")
    assert "one question" in guide.style.lower()
