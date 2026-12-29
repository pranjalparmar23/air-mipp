"""The QA matrix: which 36 interviews are run and what the scripted candidate types
(Phase 9, task 17). It reads the registries and nothing else: no model, no network."""

from collections import Counter
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.registry import get_interview_type, list_families, list_levels
from app.safety.protected_topics import question_topics
from evals import qa_matrix as qm
from evals.qa_matrix import (
    ANSWER_BANK,
    CORE_TYPES,
    MAX_ANSWERS,
    PER_FAMILY,
    build_matrix,
    describe,
)

pytestmark = pytest.mark.unit

FAMILIES = [f.id for f in list_families() if f.selectable]
LEVELS = [lv.id for lv in list_levels()]
OTHER_TYPES = {"situational", "case", "panel", "phone-screen", "campus-hr", "board"}


def _by_family(interviews):
    groups: dict[str, list] = {}
    for item in interviews:
        groups.setdefault(item.role_family, []).append(item)
    return groups


def test_the_full_matrix_is_36_interviews_three_for_each_of_the_12_families():
    matrix = build_matrix()
    assert len(FAMILIES) == 12
    assert len(matrix) == 36
    assert {f: len(v) for f, v in _by_family(matrix).items()} == {
        f: 3 for f in FAMILIES
    }


def test_ids_are_unique_and_run_from_qa_01_in_order():
    ids = [i.id for i in build_matrix()]
    assert ids == [f"qa-{n:02d}" for n in range(1, 37)]


def test_interviews_come_family_by_family_in_registry_order():
    seen = [i.role_family for i in build_matrix()]
    assert seen == [f for f in FAMILIES for _ in range(PER_FAMILY)]


def test_every_family_has_technical_and_behavioral_and_one_other_type():
    for fam, items in _by_family(build_matrix()).items():
        kinds = [i.interview_type for i in items]
        assert len(set(kinds)) == 3, fam
        assert set(CORE_TYPES) <= set(kinds), fam
        (third,) = set(kinds) - set(CORE_TYPES)
        assert third in OTHER_TYPES, fam


def test_the_third_type_is_one_the_family_is_recommended_for():
    for item in build_matrix():
        kind = get_interview_type(item.interview_type)
        assert kind is not None
        if item.interview_type not in CORE_TYPES:
            assert item.role_family in kind.recommended_families


def test_all_eight_interview_types_are_tried():
    kinds = Counter(i.interview_type for i in build_matrix())
    assert set(kinds) == OTHER_TYPES | set(CORE_TYPES)
    assert kinds["technical"] == kinds["behavioral"] == 12
    assert all(kinds[t] >= 2 for t in OTHER_TYPES)


def test_a_family_has_its_three_interviews_at_three_different_levels():
    for fam, items in _by_family(build_matrix()).items():
        assert len({i.level for i in items}) == 3, fam


def test_all_six_levels_are_used_equally_across_the_36():
    assert Counter(i.level for i in build_matrix()) == {lv: 6 for lv in LEVELS}


def test_the_first_run_of_one_per_family_is_already_a_mixed_sample():
    first = build_matrix(per_family=1)
    assert len(first) == 12
    assert Counter(i.level for i in first) == {lv: 2 for lv in LEVELS}
    assert Counter(i.voice for i in first) == {True: 6, False: 6}
    kinds = Counter(i.interview_type for i in first)
    assert kinds["technical"] == 4 and kinds["behavioral"] == 4
    assert sum(n for t, n in kinds.items() if t in OTHER_TYPES) == 4


def test_the_smaller_runs_are_the_start_of_the_full_run():
    full = build_matrix()
    for n in (1, 2, 3):
        part = build_matrix(per_family=n)
        assert part == [i for i in full if i.position < n]
        assert [i.position for i in part] == [p for _ in FAMILIES for p in range(n)]


def test_voice_is_on_for_half_the_interviews():
    matrix = build_matrix()
    assert Counter(i.voice for i in matrix) == {True: 18, False: 18}
    for items in _by_family(matrix).values():
        assert {i.voice for i in items} == {True, False}


def test_each_interview_is_a_start_request_the_api_accepts():
    for item in build_matrix():
        kind = get_interview_type(item.interview_type)
        assert kind is not None and kind.selectable
        assert item.level in LEVELS
        assert kind.questions.minimum <= item.max_questions <= kind.questions.maximum
        assert item.start_payload() == {
            "role": item.role,
            "role_family": item.role_family,
            "level": item.level,
            "interview_type": item.interview_type,
            "max_questions": item.max_questions,
            "language": "en",
            "voice": item.voice,
        }


def test_the_length_is_the_usual_length_of_the_type_unless_it_is_replaced():
    for item in build_matrix():
        kind = get_interview_type(item.interview_type)
        assert kind is not None
        assert item.max_questions == kind.questions.default
    assert {i.max_questions for i in build_matrix(max_questions=4)} == {4}


def test_a_length_that_a_type_does_not_allow_is_an_error():
    with pytest.raises(ValueError, match="questions, not 3"):
        build_matrix(max_questions=3)  # a board interview has 4 to 8 questions
    with pytest.raises(ValueError, match="questions, not 7"):
        build_matrix(max_questions=7)  # a phone screen has 3 to 6


def test_the_role_is_an_example_role_of_the_family():
    for item in build_matrix():
        family = next(f for f in list_families() if f.id == item.role_family)
        assert item.role in family.example_roles


def test_every_interview_has_enough_distinct_answers_for_the_longest_interview():
    for item in build_matrix():
        assert len(item.answers) == MAX_ANSWERS == 10
        assert len(set(item.answers)) == MAX_ANSWERS
        assert item.max_questions <= len(item.answers)


def test_the_answers_are_all_ten_of_the_bank_and_start_at_a_different_one():
    firsts = Counter(i.answers[0] for i in build_matrix())
    assert set(firsts) == set(ANSWER_BANK)
    for item in build_matrix():
        assert sorted(item.answers) == sorted(ANSWER_BANK)


def test_every_answer_is_a_usable_answer_for_the_api():
    assert len(ANSWER_BANK) == len(set(ANSWER_BANK)) == MAX_ANSWERS
    for text in ANSWER_BANK:
        assert text == text.strip()
        assert 40 <= len(text) <= 4000  # the API takes 1 to 4000 characters
        assert question_topics(text) == (), text


def test_a_few_families_can_be_picked():
    only = build_matrix(families=["sales", "education"])
    assert {i.role_family for i in only} == {"sales", "education"}
    assert len(only) == 6
    # the ids and settings are the same as in the full run, so a result can be compared
    full = {i.id: i for i in build_matrix()}
    assert all(full[i.id] == i for i in only)


def test_a_bad_option_is_an_error():
    with pytest.raises(ValueError, match="per_family"):
        build_matrix(per_family=0)
    with pytest.raises(ValueError, match="per_family"):
        build_matrix(per_family=4)
    with pytest.raises(ValueError, match="unknown role family: sailing"):
        build_matrix(families=["sales", "sailing"])


def test_the_same_registry_always_gives_the_same_matrix():
    assert build_matrix() == build_matrix()


def test_a_family_with_no_third_type_is_an_error(monkeypatch):
    real = qm.list_interview_types
    monkeypatch.setattr(
        qm,
        "list_interview_types",
        lambda *a, **k: tuple(
            replace(t, recommended_families=()) for t in real(*a, **k)
        ),
    )
    with pytest.raises(ValueError, match="no third interview type"):
        build_matrix()


def test_a_family_with_no_example_role_is_an_error(monkeypatch):
    real = qm.get_family
    monkeypatch.setattr(
        qm, "get_family", lambda fam: replace(real(fam), example_roles=())
    )
    with pytest.raises(ValueError, match="no example role"):
        build_matrix()


def test_describe_lists_every_interview():
    matrix = build_matrix(per_family=1)
    lines = describe(matrix).splitlines()
    assert len(lines) == 13
    assert lines[0].split() == ["id", "family", "type", "level", "voice", "questions"]
    assert lines[1].split() == [
        "qa-01",
        "software-engineering",
        "technical",
        "intern",
        "on",
        "6",
    ]
    assert describe([]) == "No interviews selected."


def test_a_type_that_few_families_can_take_is_not_used_up_by_the_others(monkeypatch):
    # x can be taken by a and b, y only by a. Going in registry order, a would take x
    # (the first) and b would be left with x as well, so y would never be tried.
    kinds = (
        SimpleNamespace(id="x", recommended_families=("a", "b")),
        SimpleNamespace(id="y", recommended_families=("a",)),
    )
    monkeypatch.setattr(qm, "_family_ids", lambda: ["a", "b"])
    monkeypatch.setattr(qm, "list_interview_types", lambda *a, **k: kinds)
    assert qm._third_types() == {"a": "y", "b": "x"}


def test_a_family_that_is_not_selectable_is_left_out(monkeypatch):
    real = qm.list_families
    hidden = replace(real()[0], selectable=False)
    monkeypatch.setattr(qm, "list_families", lambda: (hidden, *real()[1:]))
    assert qm._family_ids() == FAMILIES[1:]
