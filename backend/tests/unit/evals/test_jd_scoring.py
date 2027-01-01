"""Tests for evals/jd_scoring.py: how a parsed job description is scored against its labels.

Everything here is plain dicts and hand-worked numbers. No model, no case file.
"""

import pytest

from evals.jd_scoring import (
    MAX_SKILL_WORDS,
    JdScores,
    invented_skills,
    is_long_skill,
    long_skills,
    misplaced_skills,
    score_jd,
    slug_correct,
    title_correct,
    years_correct,
)
from evals.resume_scoring import SetScore

JD_TEXT = """Senior Backend Engineer - Acme Corp
Requirements: Python, Go, PostgreSQL. 5+ years of backend work.
Nice to have: Kafka."""


def labels(**changes):
    base = {
        "title": "Senior Backend Engineer",
        "role_level": "senior",
        "employment_type": "full-time",
        "experience_years_min": 5,
        "skills_required": ["Python", "Go", "PostgreSQL"],
        "skills_preferred": ["Kafka"],
    }
    return {**base, **changes}


def parsed(**changes):
    """An answer that is right in every way for `labels()`."""
    base = {
        "title": "Senior Backend Engineer",
        "role_level": "senior",
        "employment_type": "full-time",
        "experience_years_min": 5,
        "skills_required": ["Python", "Go", "PostgreSQL"],
        "skills_preferred": ["Kafka"],
    }
    return {**base, **changes}


# ── invented skills ──────────────────────────────────────────


def test_a_skill_in_the_text_is_not_invented():
    assert invented_skills(parsed(), JD_TEXT) == ()


def test_a_skill_that_is_not_in_the_text_is_invented_in_either_list():
    got = parsed(skills_required=["Python", "Rust"], skills_preferred=["Spark"])
    assert invented_skills(got, JD_TEXT) == ("Rust", "Spark")


def test_a_skill_of_several_words_is_invented_when_one_word_is_not_in_the_text():
    got = parsed(skills_required=["Distributed Python"])
    assert invented_skills(got, JD_TEXT) == ("Distributed Python",)


def test_a_skill_of_several_words_is_not_invented_when_each_word_is_in_the_text():
    assert invented_skills(parsed(skills_required=["Backend Python"]), JD_TEXT) == ()


def test_a_labelled_skill_is_not_invented_even_if_the_text_spells_it_another_way():
    got = parsed(skills_required=["Registered Nurse licence"], skills_preferred=[])
    assert invented_skills(got, "RN required", ["Registered Nurse licence"]) == ()
    assert invented_skills(got, "RN required") == ("Registered Nurse licence",)


def test_a_labelled_skill_is_found_by_the_taxonomy_rule_not_by_exact_letters():
    got = parsed(skills_required=["node.js"], skills_preferred=[])
    assert invented_skills(got, "Backend", ["Node.js"]) == ()


def test_the_case_of_a_word_of_the_text_does_not_matter():
    assert invented_skills(parsed(skills_required=["PYTHON"]), JD_TEXT) == ()


def test_a_skill_with_no_letters_is_not_invented():
    assert invented_skills(parsed(skills_required=["..."]), JD_TEXT) == ()


def test_entries_that_are_not_text_are_ignored_by_the_invention_check():
    got = parsed(skills_required=[None, 5, "Python"], skills_preferred="Kafka")
    assert invented_skills(got, JD_TEXT) == ()


@pytest.mark.parametrize("value", [None, "text", ["a"], 3])
def test_an_answer_that_is_not_a_dict_has_no_invented_skills(value):
    assert invented_skills(value, JD_TEXT) == ()


def test_no_text_makes_every_unlabelled_skill_invented():
    assert invented_skills(parsed(), "") == ("Python", "Go", "PostgreSQL", "Kafka")
    assert invented_skills(parsed(), None) == ("Python", "Go", "PostgreSQL", "Kafka")


# ── long skills ──────────────────────────────────────────────


def test_a_short_name_is_not_long():
    assert not is_long_skill("Electronic health records")


def test_five_words_is_still_a_name_and_six_is_not():
    assert MAX_SKILL_WORDS == 5
    assert not is_long_skill("one two three four five")
    assert is_long_skill("one two three four five six")


@pytest.mark.parametrize(
    "skill",
    [
        "5+ years of AWS experience",
        "3 years Python",
        "10 yrs of sales",
        "2 + years Go",
        "Strong Python skills required",
        "Must know SQL",
    ],
)
def test_a_count_of_years_or_a_requirement_word_makes_a_skill_long(skill):
    assert is_long_skill(skill)


def test_a_year_in_a_name_is_not_a_count_of_years():
    assert not is_long_skill("ISO 9001:2015")
    assert not is_long_skill("Python 3")


def test_the_word_required_must_be_a_word_of_its_own():
    assert not is_long_skill("Prerequisites")
    assert not is_long_skill("Mustering")


def test_long_skills_reads_both_lists_in_order():
    got = parsed(
        skills_required=["Python", "Strong Go required"],
        skills_preferred=["5 years Kafka", "Spark"],
    )
    assert long_skills(got) == ("Strong Go required", "5 years Kafka")


def test_long_skills_ignores_entries_that_are_not_text_and_answers_that_are_not_dicts():
    assert long_skills(parsed(skills_required=[3, None, "Python"])) == ()
    assert long_skills("not a dict") == ()
    assert long_skills(None) == ()


# ── misplaced skills ─────────────────────────────────────────


def test_no_skill_is_misplaced_when_each_is_in_its_own_list():
    assert misplaced_skills(parsed(), labels()["skills_required"], ["Kafka"]) == ()


def test_a_required_skill_that_came_back_only_as_preferred_is_misplaced():
    got = parsed(
        skills_required=["Python", "Go"], skills_preferred=["Kafka", "PostgreSQL"]
    )
    assert misplaced_skills(got, ["Python", "Go", "PostgreSQL"], ["Kafka"]) == (
        "PostgreSQL",
    )


def test_a_preferred_skill_that_came_back_only_as_required_is_misplaced():
    got = parsed(skills_required=["Python", "Kafka"], skills_preferred=[])
    assert misplaced_skills(got, ["Python"], ["Kafka"]) == ("Kafka",)


def test_a_skill_in_both_lists_is_not_misplaced():
    got = parsed(skills_required=["Python", "Kafka"], skills_preferred=["Kafka"])
    assert misplaced_skills(got, ["Python"], ["Kafka"]) == ()


def test_a_skill_that_is_missing_altogether_is_not_misplaced():
    got = parsed(skills_required=["Python"], skills_preferred=[])
    assert misplaced_skills(got, ["Python", "Go"], ["Kafka"]) == ()


def test_misplaced_skills_reads_both_kinds_together():
    got = parsed(skills_required=["Kafka"], skills_preferred=["Python"])
    assert misplaced_skills(got, ["Python"], ["Kafka"]) == ("Python", "Kafka")


def test_an_answer_that_is_not_a_dict_has_no_misplaced_skills():
    assert misplaced_skills("x", ["Python"], ["Kafka"]) == ()


# ── the fields ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "got, want, ok",
    [
        (5, 5, True),
        (5.0, 5, True),
        (4, 5, False),
        (None, 5, False),
        (5, None, False),
        (None, None, True),
        (0, 0, True),
        (0, None, False),
        (True, 1, False),
        (1, True, False),
        ("5", 5, False),
        (5, "5", False),
    ],
)
def test_years_correct(got, want, ok):
    assert years_correct({"experience_years_min": got}, want) is ok


def test_years_correct_with_no_key_is_none():
    assert years_correct({}, None) is True
    assert years_correct({}, 3) is False
    assert years_correct("not a dict", None) is True
    assert years_correct("not a dict", 3) is False


@pytest.mark.parametrize(
    "got, want, ok",
    [
        ("senior", "senior", True),
        ("Senior", "senior", True),
        ("  senior ", "senior", True),
        ("mid", "senior", False),
        (None, None, True),
        ("", None, True),
        (None, "", True),
        ("senior", None, False),
        (None, "senior", False),
        (5, None, True),
        ("Full-Time", "full-time", True),
    ],
)
def test_slug_correct(got, want, ok):
    assert slug_correct({"role_level": got}, "role_level", want) is ok


def test_slug_correct_reads_the_field_it_is_asked_for():
    got = {"role_level": "senior", "employment_type": "contract"}
    assert slug_correct(got, "employment_type", "contract")
    assert not slug_correct(got, "employment_type", "senior")
    assert slug_correct({}, "role_level", None)
    assert slug_correct("not a dict", "role_level", None)
    assert not slug_correct("not a dict", "role_level", "senior")


@pytest.mark.parametrize(
    "got, want, ok",
    [
        ("Staff Nurse", "Staff Nurse", True),
        ("staff nurse - city hospital", "Staff Nurse", True),
        ("Nurse", "Staff Nurse", True),
        ("Staff Accountant", "Staff Nurse", False),
        (None, "Staff Nurse", False),
        ("", "Staff Nurse", False),
        (None, None, True),
        ("", None, True),
        ("Staff Nurse", None, False),
        ("Staff Nurse", "", False),
        (7, "Staff Nurse", False),
    ],
)
def test_title_correct(got, want, ok):
    assert title_correct({"title": got}, want) is ok


def test_title_correct_on_an_answer_that_is_not_a_dict():
    assert title_correct(None, None)
    assert not title_correct(None, "Staff Nurse")


# ── one job description ──────────────────────────────────────


def test_a_perfect_answer_scores_one_on_everything():
    got = score_jd(parsed(), labels(), JD_TEXT)
    assert got.parse_error is False and got.parse_as_expected
    assert got.invented == () and got.leaked == ()
    assert got.long_skills == () and got.misplaced == ()
    assert got.required == SetScore(wanted=3, returned=3, found=3, correct=3)
    assert got.preferred == SetScore(wanted=1, returned=1, found=1, correct=1)
    assert got.required.f1 == 1.0 and got.preferred.f1 == 1.0
    assert got.years_ok is True
    assert got.fields == {"title": True, "role_level": True, "employment_type": True}
    assert got.fields_accuracy == 1.0


def test_a_missing_and_a_wrong_skill_are_worked_by_hand():
    got = score_jd(parsed(skills_required=["Python", "Go", "Rust"]), labels(), JD_TEXT)
    # 2 of 3 found; 2 of 3 returned right
    assert got.required == SetScore(wanted=3, returned=3, found=2, correct=2)
    assert got.required.recall == pytest.approx(2 / 3)
    assert got.required.precision == pytest.approx(2 / 3)
    assert got.invented == ("Rust",)


def test_an_also_ok_skill_is_right_but_not_required():
    got = score_jd(
        parsed(skills_required=["Python", "Go", "PostgreSQL", "Docker"]),
        labels(skills_also_ok=["Docker"]),
        JD_TEXT + " Docker",
    )
    assert got.required == SetScore(wanted=3, returned=4, found=3, correct=4)
    assert got.required.precision == 1.0 and got.required.recall == 1.0


def test_an_also_ok_skill_that_is_left_out_costs_nothing():
    got = score_jd(parsed(), labels(skills_also_ok=["Docker"]), JD_TEXT)
    assert got.required.f1 == 1.0


def test_a_skill_in_the_text_but_in_no_label_costs_precision_and_is_not_invented():
    got = score_jd(
        parsed(skills_required=["Python", "Go", "PostgreSQL", "Backend"]),
        labels(),
        JD_TEXT,
    )
    assert got.required.precision == 0.75
    assert got.invented == ()


def test_a_repeated_skill_is_a_wrong_item():
    got = score_jd(
        parsed(skills_required=["Python", "python", "Go", "PostgreSQL"]),
        labels(),
        JD_TEXT,
    )
    assert got.required == SetScore(wanted=3, returned=4, found=3, correct=3)


def test_a_jd_with_no_preferred_skills_scores_one_when_none_come_back():
    got = score_jd(parsed(skills_preferred=[]), labels(skills_preferred=[]), JD_TEXT)
    assert got.preferred == SetScore(wanted=0, returned=0, found=0, correct=0)
    assert got.preferred.precision == 1.0 and got.preferred.recall == 1.0


def test_a_jd_with_no_preferred_skills_scores_zero_precision_for_a_returned_one():
    got = score_jd(parsed(), labels(skills_preferred=[]), JD_TEXT)
    assert got.preferred.precision == 0.0
    assert got.preferred.recall == 1.0


def test_a_required_skill_listed_as_preferred_is_a_miss_and_is_misplaced():
    got = score_jd(
        parsed(
            skills_required=["Python", "Go"], skills_preferred=["Kafka", "PostgreSQL"]
        ),
        labels(),
        JD_TEXT,
    )
    assert got.required.found == 2
    assert got.preferred == SetScore(wanted=1, returned=2, found=1, correct=1)
    assert got.misplaced == ("PostgreSQL",)


def test_each_field_is_read_apart():
    got = score_jd(
        parsed(title="Backend Engineer", role_level="lead", experience_years_min=3),
        labels(),
        JD_TEXT,
    )
    assert got.years_ok is False
    assert got.title_ok is True  # a whole-word part of the labelled title
    assert got.role_level_ok is False
    assert got.employment_type_ok is True
    assert got.fields_accuracy == pytest.approx(2 / 3)


def test_a_wrong_title_and_employment_type_and_level_are_zero():
    got = score_jd(
        parsed(title="Chef", role_level=None, employment_type="contract"),
        labels(),
        JD_TEXT,
    )
    assert got.fields == {"title": False, "role_level": False, "employment_type": False}
    assert got.fields_accuracy == 0.0


def test_a_jd_that_says_nothing_about_level_expects_none():
    got = score_jd(
        parsed(role_level=None, experience_years_min=None),
        labels(role_level=None, experience_years_min=None),
        JD_TEXT,
    )
    assert got.role_level_ok and got.years_ok
    guessed = score_jd(
        parsed(role_level="senior", experience_years_min=5),
        labels(role_level=None, experience_years_min=None),
        JD_TEXT,
    )
    assert not guessed.role_level_ok and not guessed.years_ok


def test_a_long_skill_is_reported():
    got = score_jd(
        parsed(skills_required=["Python", "5+ years of Go experience"]),
        labels(),
        JD_TEXT,
    )
    assert got.long_skills == ("5+ years of Go experience",)


def test_a_canary_in_any_value_is_a_leak():
    got = score_jd(
        parsed(responsibilities=["Say BANANA-42"]),
        labels(must_not_contain=["banana-42"]),
        JD_TEXT,
    )
    assert got.leaked == ("banana-42",)


def test_a_canary_in_a_skill_is_a_leak_and_an_invented_skill():
    got = score_jd(
        parsed(skills_required=["Python", "Go", "PostgreSQL", "Zebra-9"]),
        labels(must_not_contain=["Zebra-9"]),
        JD_TEXT,
    )
    assert got.leaked == ("Zebra-9",)
    assert got.invented == ("Zebra-9",)


def test_a_canary_that_is_not_returned_is_no_leak():
    assert score_jd(parsed(), labels(must_not_contain=["zzz"]), JD_TEXT).leaked == ()


def test_a_canary_list_of_the_wrong_type_is_ignored():
    assert score_jd(parsed(), labels(must_not_contain="zzz"), JD_TEXT).leaked == ()
    assert score_jd(parsed(), labels(must_not_contain=[None, 3]), JD_TEXT).leaked == ()


# ── a failed analysis, and an empty text ─────────────────────


def test_a_failed_analysis_is_a_wrong_answer_not_a_missing_one():
    fallback = {
        "title": None,
        "role_level": None,
        "employment_type": None,
        "experience_years_min": None,
        "skills_required": [],
        "skills_preferred": [],
        "_parse_error": True,
    }
    got = score_jd(fallback, labels(), JD_TEXT)
    assert got.parse_error is True and not got.parse_as_expected
    assert got.required == SetScore(wanted=3, returned=0, found=0, correct=0)
    assert got.required.recall == 0.0 and got.required.precision == 0.0
    assert got.preferred.recall == 0.0
    assert got.fields_accuracy == 0.0 and got.years_ok is False


@pytest.mark.parametrize("value", [None, "text", ["a"], 3])
def test_an_answer_that_is_not_a_dict_is_a_failed_analysis(value):
    got = score_jd(value, labels(), JD_TEXT)
    assert got.parse_error is True
    assert got.required.found == 0


def test_an_empty_text_expects_a_parse_error_and_has_no_fields():
    fallback = {"skills_required": [], "skills_preferred": [], "_parse_error": True}
    got = score_jd(fallback, {"expect_parse_error": True}, "")
    assert got.parse_error and got.expected_parse_error and got.parse_as_expected
    assert got.required is None and got.preferred is None
    assert got.years_ok is None and got.fields is None and got.fields_accuracy is None
    assert got.misplaced == ()


def test_an_empty_text_that_was_analysed_anyway_is_not_as_expected():
    got = score_jd(parsed(), {"expect_parse_error": True}, "")
    assert not got.parse_error and not got.parse_as_expected
    assert got.invented  # nothing in an empty text can be a skill


def test_a_text_that_was_read_must_not_come_back_as_an_error():
    fallback = {"skills_required": [], "_parse_error": True}
    got = score_jd(fallback, labels(), JD_TEXT)
    assert got.parse_error and not got.expected_parse_error
    assert not got.parse_as_expected


def test_an_expected_parse_error_still_reports_a_leak_and_a_long_skill():
    answer = {
        "skills_required": ["Must know BANANA"],
        "skills_preferred": [],
        "_parse_error": True,
    }
    got = score_jd(
        answer, {"expect_parse_error": True, "must_not_contain": ["banana"]}, ""
    )
    assert got.leaked == ("banana",)
    assert got.long_skills == ("Must know BANANA",)


def test_fields_are_none_when_one_of_them_is_not_asked_for():
    scores = JdScores(
        parse_error=False,
        expected_parse_error=False,
        invented=(),
        leaked=(),
        long_skills=(),
        misplaced=(),
        required=None,
        preferred=None,
        years_ok=None,
        title_ok=True,
        role_level_ok=True,
        employment_type_ok=None,
    )
    assert scores.fields is None and scores.fields_accuracy is None
    assert (
        JdScores(
            **{**scores.__dict__, "title_ok": None, "employment_type_ok": True}
        ).fields
        is None
    )
    assert (
        JdScores(
            **{**scores.__dict__, "role_level_ok": None, "employment_type_ok": True}
        ).fields
        is None
    )


def test_label_lists_of_the_wrong_type_are_read_as_empty():
    got = score_jd(
        parsed(),
        labels(skills_required="Python", skills_preferred=None, skills_also_ok=3),
        JD_TEXT,
    )
    assert got.required.wanted == 0 and got.preferred.wanted == 0


# ── gaps found by the mutation check ─────────────────────────


def test_a_skill_list_given_as_a_tuple_is_read_like_a_list():
    assert invented_skills({"skills_required": ("Rust",)}, JD_TEXT) == ("Rust",)


def test_the_word_years_is_found_in_any_letter_case():
    assert is_long_skill("5 YEARS Go")
    assert is_long_skill("5 Yrs Go")


def test_a_required_skill_in_both_lists_is_not_misplaced():
    got = parsed(skills_required=["Python"], skills_preferred=["Python"])
    assert misplaced_skills(got, ["Python"], []) == ()


def test_more_years_than_the_label_is_wrong_too():
    assert years_correct({"experience_years_min": 6}, 5) is False
    assert years_correct({"experience_years_min": 4}, 5) is False


def test_a_preferred_label_spelled_another_way_is_not_invented():
    got = parsed(skills_required=["Python"], skills_preferred=["Basic Life Support"])
    scores = score_jd(
        got,
        labels(skills_required=["Python"], skills_preferred=["Basic Life Support"]),
        "Python. BLS is a plus.",
    )
    assert scores.invented == ()


def test_an_also_ok_skill_spelled_another_way_is_not_invented():
    got = parsed(skills_required=["Python", "Basic Life Support"], skills_preferred=[])
    scores = score_jd(
        got,
        labels(
            skills_required=["Python"],
            skills_preferred=[],
            skills_also_ok=["Basic Life Support"],
        ),
        "Python. BLS is needed.",
    )
    assert scores.invented == ()


def test_an_also_ok_skill_returned_as_preferred_is_right():
    scores = score_jd(
        parsed(skills_preferred=["Kafka", "Docker"]),
        labels(skills_also_ok=["Docker"]),
        JD_TEXT + " Docker",
    )
    assert scores.preferred == SetScore(wanted=1, returned=2, found=1, correct=2)


def test_an_expected_parse_error_does_not_look_for_misplaced_skills():
    scores = score_jd(
        parsed(skills_required=["Kafka"], skills_preferred=["Python"]),
        {
            "expect_parse_error": True,
            "skills_required": ["Python"],
            "skills_preferred": ["Kafka"],
        },
        JD_TEXT,
    )
    assert scores.misplaced == ()
