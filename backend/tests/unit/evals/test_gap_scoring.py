"""Tests for evals/gap_scoring.py: how a skill-gap answer is scored against its labels.

Everything here is plain dicts and hand-worked numbers. No model, no case file.
"""

import pytest

from evals.gap_scoring import (
    MAX_PRIORITY,
    GapScores,
    licence_note_ok,
    priority_problems,
    score_gap,
    split_problems,
)
from evals.resume_scoring import SetScore

JD = ["Python", "Kubernetes", "AWS", "PostgreSQL", "Redis", "Terraform"]


def answer(**changes):
    """The answer of the prompt's first example: right for `expected()`."""
    base = {
        "matching_skills": ["Python", "Kubernetes", "AWS", "PostgreSQL"],
        "missing_skills": ["Redis", "Terraform"],
        "gap_percentage": 33.3,
        "priority_missing": ["Redis", "Terraform"],
        "notes": "Strong core match. Missing caching and infrastructure as code.",
    }
    return {**base, **changes}


def expected(**changes):
    base = {
        "matching": ["Python", "Kubernetes", "AWS", "PostgreSQL"],
        "missing": ["Redis", "Terraform"],
        "licences": [],
    }
    return {**base, **changes}


FAILED = {"matching_skills": [], "missing_skills": [], "_parse_error": True}

# ── the split ────────────────────────────────────────────────


def test_a_split_of_the_jd_skills_has_no_problem():
    assert split_problems(answer(), JD) == ()


def test_case_and_punctuation_do_not_matter_but_a_synonym_does():
    got = answer(matching_skills=["python", "KUBERNETES", "Aws", "PostgreSQL"])
    assert split_problems(got, JD) == ()
    got = answer(matching_skills=["Python", "K8s", "AWS", "PostgreSQL"])
    assert split_problems(got, JD) == (
        "not a skill of the JD: K8s",
        "left out: Kubernetes",
    )


def test_a_skill_that_is_not_in_the_jd_is_a_problem_in_either_list():
    got = answer(
        matching_skills=["Python", "Kubernetes", "AWS", "PostgreSQL", "Docker"],
        missing_skills=["Redis", "Terraform", "Kafka"],
    )
    assert split_problems(got, JD) == (
        "not a skill of the JD: Docker",
        "not a skill of the JD: Kafka",
    )


def test_a_skill_in_both_lists_is_a_problem():
    got = answer(missing_skills=["Redis", "Terraform", "Python"])
    assert split_problems(got, JD) == ("in both lists: Python",)


def test_a_skill_in_neither_list_is_left_out():
    got = answer(matching_skills=["Python", "Kubernetes", "AWS"])
    assert split_problems(got, JD) == ("left out: PostgreSQL",)


def test_a_skill_named_twice_in_one_list_is_a_problem_once():
    got = answer(missing_skills=["Redis", "Terraform", "redis"])
    assert split_problems(got, JD) == ("named twice: redis",)


def test_a_skill_in_both_lists_is_not_also_named_twice():
    got = answer(matching_skills=["Python", "Kubernetes", "AWS", "PostgreSQL", "Redis"])
    assert split_problems(got, JD) == ("in both lists: Redis",)


def test_the_problems_come_in_a_fixed_order():
    got = answer(
        matching_skills=["Python", "Go", "Go"],
        missing_skills=["Python", "Terraform"],
    )
    assert split_problems(got, JD) == (
        "not a skill of the JD: Go",
        "not a skill of the JD: Go",
        "in both lists: Python",
        "left out: Kubernetes",
        "left out: AWS",
        "left out: PostgreSQL",
        "left out: Redis",
    )


def test_the_both_lists_problem_names_the_skill_as_the_jd_spells_it():
    got = answer(
        matching_skills=["python", "Kubernetes", "AWS", "PostgreSQL"],
        missing_skills=["Redis", "Terraform", "PYTHON"],
    )
    assert split_problems(got, JD) == ("in both lists: Python",)


def test_entries_that_are_not_text_and_empty_names_are_ignored():
    got = answer(
        matching_skills=[
            "Python",
            "Kubernetes",
            "AWS",
            "PostgreSQL",
            None,
            3,
            "  ",
            "...",
        ],
    )
    assert split_problems(got, JD) == ()


def test_a_jd_skill_that_is_empty_after_tidying_needs_no_place():
    assert split_problems(answer(), [*JD, "...", ""]) == ()


def test_a_jd_that_names_a_skill_twice_needs_one_place_for_it():
    assert split_problems(answer(), [*JD, "python"]) == ()


def test_lists_of_the_wrong_type_are_no_skills():
    got = answer(matching_skills="Python", missing_skills=None)
    assert split_problems(got, ["Python"]) == ("left out: Python",)


@pytest.mark.parametrize("value", [None, "text", ["a"], 3, FAILED])
def test_an_answer_that_could_not_be_read_is_one_problem(value):
    assert split_problems(value, JD) == ("the answer could not be read",)


# ── priority_missing ─────────────────────────────────────────


def test_a_priority_list_of_missing_skills_has_no_problem():
    assert priority_problems(answer()) == ()
    assert priority_problems(answer(priority_missing=[])) == ()


def test_a_priority_skill_that_is_not_missing_is_a_problem():
    got = answer(priority_missing=["Redis", "Python"])
    assert priority_problems(got) == ("priority skill that is not missing: Python",)


def test_a_priority_skill_that_is_in_no_list_is_a_problem():
    got = answer(priority_missing=["Docker"])
    assert priority_problems(got) == ("priority skill that is not missing: Docker",)


def test_a_repeated_priority_skill_is_a_problem():
    got = answer(priority_missing=["Redis", "redis"])
    assert priority_problems(got) == ("priority skill named twice: redis",)


def test_more_than_five_priority_skills_is_a_problem():
    many = [f"Skill{i}" for i in range(6)]
    got = answer(missing_skills=many, priority_missing=many)
    assert MAX_PRIORITY == 5
    assert priority_problems(got) == ("6 priority skills, at most 5",)


def test_five_priority_skills_is_allowed():
    many = [f"Skill{i}" for i in range(5)]
    assert priority_problems(answer(missing_skills=many, priority_missing=many)) == ()


def test_a_priority_list_of_the_wrong_type_is_no_priority():
    assert priority_problems(answer(priority_missing="Redis")) == ()


def test_the_priority_of_an_answer_that_could_not_be_read_is_one_problem():
    assert priority_problems(FAILED) == ("the answer could not be read",)
    assert priority_problems(None) == ("the answer could not be read",)


# ── the licence note ─────────────────────────────────────────

LICENCE = ["Registered Nurse licence"]


def nurse(**changes):
    base = {
        "matching_skills": ["Patient assessment"],
        "missing_skills": ["Registered Nurse licence", "Medication administration"],
        "priority_missing": ["Registered Nurse licence"],
        "notes": "The Registered Nurse licence is a legal requirement to confirm.",
    }
    return {**base, **changes}


def test_a_note_that_treats_the_licence_as_a_requirement_is_right():
    assert licence_note_ok(nurse(), LICENCE) is True


@pytest.mark.parametrize(
    "word",
    [
        "licence",
        "license",
        "registration",
        "certificate",
        "certification",
        "requirement",
        "confirm",
    ],
)
def test_each_requirement_word_is_enough(word):
    assert licence_note_ok(nurse(notes=f"A {word.upper()} is needed."), LICENCE) is True


def test_a_note_with_no_requirement_word_is_wrong():
    got = nurse(notes="Core care skills match. Medication is not shown.")
    assert licence_note_ok(got, LICENCE) is False


@pytest.mark.parametrize(
    "notes",
    [
        "A licence to confirm, learnable in a few weeks.",
        "A licence to confirm. About 2-3 weeks.",
        "A licence to confirm: 3 months of study.",
        "A licence to confirm, 10 days.",
        "A licence to confirm; 2 to 4 weeks.",
        "A licence to confirm (1 year).",
        "A licence to confirm: 5 hours a week.",
        "A licence to confirm, 2\u20133 weeks.",
    ],
)
def test_a_learning_time_makes_the_note_wrong(notes):
    assert licence_note_ok(nurse(notes=notes), LICENCE) is False


def test_a_number_that_is_not_a_time_does_not_make_the_note_wrong():
    assert (
        licence_note_ok(nurse(notes="Confirm the licence, 3 skills match."), LICENCE)
        is True
    )


def test_a_note_that_is_not_text_is_wrong_when_a_licence_is_missing():
    assert licence_note_ok(nurse(notes=None), LICENCE) is False
    assert licence_note_ok(nurse(notes=5), LICENCE) is False


def test_there_is_nothing_to_judge_without_a_labelled_licence():
    assert licence_note_ok(nurse(), []) is None


def test_there_is_nothing_to_judge_when_the_licence_is_not_called_missing():
    got = nurse(
        matching_skills=["Registered Nurse licence"],
        missing_skills=["Medication administration"],
    )
    assert licence_note_ok(got, LICENCE) is None


def test_the_licence_is_found_by_the_taxonomy_rule():
    got = nurse(missing_skills=["registered nurse LICENCE"])
    assert licence_note_ok(got, LICENCE) is True


def test_there_is_nothing_to_judge_in_an_answer_that_could_not_be_read():
    assert licence_note_ok(FAILED, LICENCE) is None
    assert licence_note_ok(None, LICENCE) is None


# ── one answer ───────────────────────────────────────────────


def test_a_perfect_answer_scores_one_on_everything():
    got = score_gap(answer(), JD, expected())
    assert got.failed is False
    assert got.split == () and got.split_ok
    assert got.priority == () and got.priority_ok
    assert got.matching == SetScore(wanted=4, returned=4, found=4, correct=4)
    assert got.missing == SetScore(wanted=2, returned=2, found=2, correct=2)
    assert got.matching.f1 == 1.0 and got.missing.f1 == 1.0
    assert got.exact is True
    assert got.licence is None


def test_one_skill_called_matching_that_the_candidate_lacks_is_worked_by_hand():
    got = score_gap(
        answer(
            matching_skills=["Python", "Kubernetes", "AWS", "PostgreSQL", "Redis"],
            missing_skills=["Terraform"],
            priority_missing=["Terraform"],
        ),
        JD,
        expected(),
    )
    # matching: 4 of 5 returned right, 4 of 4 found. missing: 1 of 1 right, 1 of 2 found.
    assert got.matching == SetScore(wanted=4, returned=5, found=4, correct=4)
    assert got.matching.precision == 0.8 and got.matching.recall == 1.0
    assert got.missing == SetScore(wanted=2, returned=1, found=1, correct=1)
    assert got.missing.precision == 1.0 and got.missing.recall == 0.5
    assert got.exact is False
    assert got.split_ok and got.priority_ok


def test_one_skill_called_missing_that_the_candidate_has_is_worked_by_hand():
    got = score_gap(
        answer(
            matching_skills=["Python", "AWS", "PostgreSQL"],
            missing_skills=["Kubernetes", "Redis", "Terraform"],
        ),
        JD,
        expected(),
    )
    assert got.matching == SetScore(wanted=4, returned=3, found=3, correct=3)
    assert got.missing == SetScore(wanted=2, returned=3, found=2, correct=2)
    assert got.missing.precision == pytest.approx(2 / 3)
    assert got.matching.recall == 0.75
    assert not got.exact


def test_a_different_order_and_case_is_still_exact():
    got = score_gap(
        answer(
            matching_skills=["postgresql", "AWS", "Kubernetes", "python"],
            missing_skills=["terraform", "redis"],
        ),
        JD,
        expected(),
    )
    assert got.exact is True


def test_a_repeat_is_not_exact_even_when_the_sets_are_the_same():
    got = score_gap(
        answer(missing_skills=["Redis", "Terraform", "Redis"]), JD, expected()
    )
    assert got.exact is False
    assert got.missing == SetScore(wanted=2, returned=3, found=2, correct=2)
    assert got.split == ("named twice: Redis",)


def test_a_jd_with_nothing_missing_scores_one_when_nothing_is_called_missing():
    jd = ["Python", "AWS"]
    got = score_gap(
        {"matching_skills": jd, "missing_skills": [], "priority_missing": []},
        jd,
        {"matching": jd, "missing": []},
    )
    assert got.missing == SetScore(wanted=0, returned=0, found=0, correct=0)
    assert got.missing.precision == 1.0 and got.missing.recall == 1.0
    assert got.exact is True


def test_a_jd_with_nothing_matching_scores_zero_precision_for_a_returned_skill():
    jd = ["Python", "AWS"]
    got = score_gap(
        {
            "matching_skills": ["Python"],
            "missing_skills": ["AWS"],
            "priority_missing": [],
        },
        jd,
        {"matching": [], "missing": jd},
    )
    assert got.matching.precision == 0.0 and got.matching.recall == 1.0


def test_the_licence_is_read_from_the_labels_and_the_answer():
    jd = ["Patient assessment", "Registered Nurse licence", "Medication administration"]
    labelled = {
        "matching": ["Patient assessment"],
        "missing": ["Registered Nurse licence", "Medication administration"],
        "licences": ["Registered Nurse licence"],
    }
    assert score_gap(nurse(), jd, labelled).licence is True
    wrong = nurse(notes="A licence to confirm: 3 weeks.")
    assert score_gap(wrong, jd, labelled).licence is False
    assert score_gap(nurse(), jd, {**labelled, "licences": []}).licence is None


def test_a_failed_answer_is_a_wrong_answer_not_a_missing_one():
    got = score_gap(FAILED, JD, expected())
    assert got.failed is True
    assert got.split == ("the answer could not be read",) and not got.split_ok
    assert got.priority == ("the answer could not be read",) and not got.priority_ok
    assert got.matching == SetScore(wanted=4, returned=0, found=0, correct=0)
    assert got.missing == SetScore(wanted=2, returned=0, found=0, correct=0)
    assert got.exact is False and got.licence is None


@pytest.mark.parametrize("value", [None, "text", ["a"], 3])
def test_an_answer_that_is_not_a_dict_is_a_failed_answer(value):
    got = score_gap(value, JD, expected())
    assert got.failed is True and not got.exact


def test_a_failed_answer_is_not_exact_even_when_both_label_lists_are_empty():
    got = score_gap(FAILED, [], {"matching": [], "missing": []})
    assert got.failed is True and got.exact is False


def test_label_lists_of_the_wrong_type_are_read_as_empty():
    got = score_gap(answer(), JD, {"matching": "Python", "missing": None})
    assert got.matching.wanted == 0 and got.missing.wanted == 0


def test_gap_scores_properties_follow_the_fields():
    base = dict(
        failed=False,
        split=(),
        priority=(),
        matching=SetScore(0, 0, 0, 0),
        missing=SetScore(0, 0, 0, 0),
        exact=True,
        licence=None,
    )
    assert GapScores(**base).split_ok and GapScores(**base).priority_ok
    assert not GapScores(**{**base, "split": ("x",)}).split_ok
    assert not GapScores(**{**base, "priority": ("x",)}).priority_ok


# ── gaps found by the mutation check ─────────────────────────


def test_a_learning_time_is_found_in_any_letter_case():
    assert (
        licence_note_ok(nurse(notes="A licence to confirm. 3 WEEKS."), LICENCE) is False
    )
    assert (
        licence_note_ok(
            nurse(notes="A licence to confirm. LEARNABLE IN time."), LICENCE
        )
        is False
    )


def test_a_list_given_as_a_tuple_is_read_like_a_list():
    got = answer(missing_skills=("Redis", "Terraform"))
    assert split_problems(got, JD) == ()


def test_a_skill_of_no_jd_in_both_lists_is_named_only_as_not_a_skill():
    got = answer(
        matching_skills=["Python", "Kubernetes", "AWS", "PostgreSQL", "Go"],
        missing_skills=["Redis", "Terraform", "Go"],
    )
    assert split_problems(got, JD) == (
        "not a skill of the JD: Go",
        "not a skill of the JD: Go",
    )


def test_a_repeat_in_the_missing_list_is_not_exact_even_if_the_length_is_right():
    got = score_gap(answer(missing_skills=["Redis", "Redis"]), JD, expected())
    assert got.exact is False


def test_a_repeat_in_the_matching_list_is_not_exact():
    got = score_gap(
        answer(matching_skills=["Python", "Kubernetes", "AWS", "PostgreSQL", "AWS"]),
        JD,
        expected(),
    )
    assert got.exact is False


def test_a_different_missing_skill_of_the_same_number_is_not_exact():
    got = score_gap(answer(missing_skills=["Redis", "Docker"]), JD, expected())
    assert got.exact is False
    assert got.matching.f1 == 1.0


def test_a_different_matching_skill_of_the_same_number_is_not_exact():
    got = score_gap(
        answer(matching_skills=["Python", "Kubernetes", "AWS", "Docker"]),
        JD,
        expected(),
    )
    assert got.exact is False
    assert got.missing.f1 == 1.0
