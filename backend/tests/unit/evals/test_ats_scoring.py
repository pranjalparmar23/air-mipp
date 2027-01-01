"""Tests for evals/ats_scoring.py: how an ATS answer is scored and checked.

Everything here is plain dicts and hand-worked numbers. No model, no case file.
"""

import copy

import pytest

from evals import ats_scoring as ats
from evals.ats_scoring import (
    AtsScores,
    KeywordProblems,
    add_missing_skill,
    answer_failed,
    answer_score,
    call_failed,
    experience_points,
    feedback_problems,
    fits_rubric,
    is_declared,
    keyword_problems,
    matched_count,
    never_lowers,
    rubric_bounds,
    score_answer,
    score_change,
    skills_points,
    spread,
    within,
)

JD = {
    "title": "Senior Backend Engineer",
    "skills_required": ["Python", "Kubernetes", "AWS", "PostgreSQL", "Redis"],
    "skills_preferred": ["FastAPI", "Terraform"],
    "experience_years_min": 4,
    "responsibilities": ["Run the billing service", "Keep accurate patient records"],
}

RESUME = {
    "skills": ["Python", "FastAPI", "Docker", "PostgreSQL"],
    "experience_years": 2,
    "experience": [
        {
            "role": "Backend Engineer",
            "company": "TechCorp",
            "highlights": ["Built the billing API with Celery"],
        }
    ],
    "certifications": ["AWS Cloud Practitioner"],
    "projects": [{"name": "Notes App", "tech_stack": ["React", "SQLite"]}],
}

MATCHED = ["Python", "PostgreSQL"]

DECLARED_RESUME = {
    "source": "declared",
    "skills": ["Python", "PostgreSQL", "Docker"],
    "experience_years": 6,
}

GOOD = {
    "ats_score": 42,
    "matching_keywords": ["Python", "PostgreSQL", "FastAPI"],
    "missing_keywords": ["Kubernetes", "AWS", "Redis", "Terraform"],
    "formatting_issues": [],
    "recommendations": [
        "Add Kubernetes and AWS experience: they are required and missing from your resume",
        "Include Redis in your skills section if you have used it in a project",
    ],
    "summary": "Partial match: strong on Python and PostgreSQL but missing key required skills.",
}

EXPECTED = {"matched_required": MATCHED, "score_min": 30, "score_max": 55}


# ── the inputs ───────────────────────────────────────────────


def test_a_declared_profile_is_marked_by_its_source():
    assert is_declared(DECLARED_RESUME)
    assert not is_declared(RESUME)
    assert not is_declared({"source": "resume"})


@pytest.mark.parametrize("value", [None, "declared", ["declared"], 5])
def test_what_is_not_a_dict_is_not_a_declared_profile(value):
    assert not is_declared(value)


def test_matched_count_counts_the_required_skills_that_were_matched():
    required = ["Python", "Kubernetes", "AWS"]
    assert matched_count(required, ["python", "AWS ", "Rust"]) == 2
    assert matched_count(required, []) == 0
    assert matched_count([], ["Python"]) == 0


def test_a_matched_skill_that_is_not_required_counts_for_nothing():
    assert matched_count(["Python"], ["Rust", "Go"]) == 0


def test_matched_count_reads_the_taxonomy_rule_not_a_guess():
    assert matched_count(["CI/CD"], ["ci-cd"]) == 1
    assert matched_count(["Postgres"], ["PostgreSQL"]) == 0


def test_matched_count_ignores_values_that_are_not_text():
    assert matched_count(["Python"], [None, 5, "Python"]) == 1


# ── the rubric ───────────────────────────────────────────────


def test_skills_points_are_the_share_of_required_skills_matched_times_forty():
    assert skills_points(JD, MATCHED) == (16.0, 16.0)
    assert skills_points(JD, []) == (0.0, 0.0)
    assert skills_points(JD, JD["skills_required"]) == (40.0, 40.0)


def test_a_repeated_required_skill_counts_once():
    jd = {"skills_required": ["Python", "python", "AWS"]}
    assert skills_points(jd, ["Python"]) == (20.0, 20.0)


def test_with_no_required_skills_the_skills_points_are_a_judgement():
    assert skills_points({"skills_required": []}, []) == (0.0, 40.0)
    assert skills_points({}, []) == (0.0, 40.0)
    assert skills_points(None, []) == (0.0, 40.0)


@pytest.mark.parametrize(
    "years, points",
    [(6, 20), (4, 20), (3.5, 10), (3, 10), (2.9, 0), (0, 0), (None, 0)],
)
def test_experience_points_follow_the_years(years, points):
    resume = {"experience_years": years}
    assert experience_points(resume, {"experience_years_min": 4}) == (points, points)


def test_a_resume_with_no_years_has_none():
    assert experience_points({}, {"experience_years_min": 4}) == (0, 0)
    assert experience_points(None, {"experience_years_min": 4}) == (0, 0)
    assert experience_points({}, {"experience_years_min": 1}) == (10, 10)
    assert experience_points({}, {"experience_years_min": 0}) == (20, 20)


def test_a_flag_is_not_a_number_of_years():
    assert experience_points(
        {"experience_years": True}, {"experience_years_min": 1}
    ) == (
        10,
        10,
    )
    assert experience_points(
        {"experience_years": 5}, {"experience_years_min": True}
    ) == (
        0,
        20,
    )


@pytest.mark.parametrize("jd", [{}, {"experience_years_min": None}, None, {"x": 1}])
def test_with_no_minimum_the_experience_points_are_a_judgement(jd):
    assert experience_points({"experience_years": 5}, jd) == (0, 20)


def test_the_bounds_of_a_resume_leave_the_three_judgements_open():
    # 16 for skills, 0 for experience (2 years against 4): 16 + 0 + 5 (formatting, at least)
    # is the lowest; 16 + 0 + 15 + 15 + 10 is the highest.
    assert rubric_bounds(RESUME, JD, MATCHED) == (21, 56)


def test_a_year_within_one_of_the_minimum_adds_ten():
    resume = {**RESUME, "experience_years": 3}
    assert rubric_bounds(resume, JD, MATCHED) == (31, 66)


def test_reaching_the_minimum_adds_twenty():
    resume = {**RESUME, "experience_years": 4}
    assert rubric_bounds(resume, JD, MATCHED) == (41, 76)


def test_every_skill_matched_and_the_years_reached_can_reach_one_hundred():
    resume = {**RESUME, "experience_years": 9}
    assert rubric_bounds(resume, JD, JD["skills_required"]) == (65, 100)


def test_no_skill_matched_and_too_few_years_can_still_score_something():
    assert rubric_bounds(RESUME, JD, []) == (5, 40)


def test_with_no_required_skills_the_bounds_are_wide():
    jd = {**JD, "skills_required": [], "experience_years_min": 3}
    resume = {**RESUME, "experience_years": 6}
    assert rubric_bounds(resume, jd, []) == (25, 100)


def test_the_lowest_is_rounded_down_and_the_highest_up():
    jd = {"skills_required": ["a1", "b2", "c3"], "experience_years_min": 99}
    # 40 / 3 = 13.33 points for one of three
    assert rubric_bounds(RESUME, jd, ["a1"]) == (18, 54)


def test_the_bounds_of_a_declared_profile_scale_three_parts_to_one_hundred():
    # skills 24 (3 of 5), experience 20 (6 years against 4): the lowest is (24 + 20) * 100 / 75
    # = 58.67, rounded down to 58; the highest adds the 15 of the domain: 78.67, up to 79.
    assert rubric_bounds(DECLARED_RESUME, JD, ["Python", "PostgreSQL", "AWS"]) == (
        58,
        79,
    )


def test_a_declared_profile_can_reach_one_hundred_and_no_more():
    resume = {**DECLARED_RESUME, "experience_years": 9}
    assert rubric_bounds(resume, JD, JD["skills_required"]) == (80, 100)


def test_a_declared_profile_with_nothing_matched_can_score_zero():
    resume = {**DECLARED_RESUME, "experience_years": 0}
    assert rubric_bounds(resume, JD, []) == (0, 20)


def test_a_matched_skill_that_the_jd_does_not_require_adds_nothing():
    assert rubric_bounds(RESUME, JD, MATCHED + ["Docker"]) == rubric_bounds(
        RESUME, JD, MATCHED
    )


@pytest.mark.parametrize(
    "low, high, fits",
    [(30, 55, True), (21, 56, True), (20, 56, False), (21, 57, False), (40, 30, False)],
)
def test_a_labelled_range_fits_the_rubric_when_it_is_inside_the_bounds(low, high, fits):
    assert fits_rubric(low, high, (21, 56)) is fits


@pytest.mark.parametrize(
    "score, inside",
    [
        (10, True),
        (20, True),
        (15, True),
        (21, False),
        (9, False),
        (True, False),
        (None, False),
    ],
)
def test_within_takes_both_ends_and_only_real_numbers(score, inside):
    assert within(score, 10, 20) is inside


def test_the_slack_is_given_at_both_ends():
    assert within(8, 10, 20, slack=2)
    assert within(22, 10, 20, slack=2)
    assert not within(7, 10, 20, slack=2)
    assert not within(23, 10, 20, slack=2)


def test_within_does_not_read_a_text_as_a_number():
    assert not within("15", 10, 20)


# ── one answer ───────────────────────────────────────────────


def test_a_scored_answer_has_not_failed():
    assert not answer_failed(GOOD)
    assert answer_score(GOOD) == 42


def test_an_answer_with_a_parse_error_has_failed_and_no_score():
    fallback = {**GOOD, "ats_score": 0, "_parse_error": True}
    assert answer_failed(fallback)
    assert answer_score(fallback) is None


@pytest.mark.parametrize("value", [None, [], "42", 42])
def test_what_is_not_a_dict_has_failed(value):
    assert answer_failed(value)
    assert answer_score(value) is None


@pytest.mark.parametrize("score", [None, "42", 42.5, True, [42]])
def test_a_score_that_is_not_a_whole_number_is_no_score(score):
    assert answer_score({"ats_score": score}) is None


def test_a_missing_score_is_no_score():
    assert answer_score({}) is None


def test_a_failed_call_has_an_error_reason():
    assert call_failed({"_parse_error": True, "_error_reason": "Error code: 429"})


def test_an_unreadable_answer_is_not_a_failed_call():
    assert not call_failed({"_parse_error": True})
    assert not call_failed({"_parse_error": True, "_error_reason": ""})
    assert not call_failed({"_parse_error": True, "_error_reason": "   "})
    assert not call_failed({"_parse_error": True, "_error_reason": None})


def test_the_empty_input_the_agent_turns_away_is_not_a_failed_call():
    assert not call_failed({"_parse_error": True, "_error_reason": "empty_input"})


def test_an_answer_without_an_error_flag_is_not_a_failed_call():
    assert not call_failed({"_error_reason": "x"})
    assert not call_failed(GOOD)
    assert not call_failed(None)


# ── the keyword lists ────────────────────────────────────────


def test_keyword_lists_that_follow_the_inputs_have_no_problem():
    problems = keyword_problems(GOOD, RESUME, JD)
    assert problems == KeywordProblems()
    assert not problems.any


def test_a_matching_keyword_the_resume_does_not_hold_is_invented():
    answer = {**GOOD, "matching_keywords": ["Python", "Kubernetes"]}
    problems = keyword_problems(answer, RESUME, JD)
    assert problems.invented == ("Kubernetes",)
    assert problems.any


def test_a_matching_keyword_is_held_when_it_is_in_a_highlight():
    answer = {**GOOD, "matching_keywords": ["Celery", "billing api"]}
    assert keyword_problems(answer, RESUME, JD).invented == ()


def test_a_matching_keyword_is_held_when_it_is_a_certification_or_a_tech_stack_entry():
    answer = {**GOOD, "matching_keywords": ["AWS Cloud Practitioner", "SQLite"]}
    assert keyword_problems(answer, RESUME, JD).invented == ()


def test_a_keyword_has_to_be_a_whole_word_of_the_resume_text():
    answer = {**GOOD, "matching_keywords": ["Cele", "bill"]}
    assert keyword_problems(answer, RESUME, JD).invented == ("Cele", "bill")


def test_case_and_symbols_do_not_make_a_keyword_invented():
    resume = {**RESUME, "skills": ["Node.js", "C++"]}
    answer = {**GOOD, "matching_keywords": ["node js", "c++"]}
    assert keyword_problems(answer, resume, JD).invented == ()


def test_a_skill_of_the_resume_is_held_by_the_taxonomy_rule():
    resume = {**RESUME, "skills": ["CI/CD"]}
    answer = {**GOOD, "matching_keywords": ["ci-cd"]}
    assert keyword_problems(answer, resume, JD).invented == ()


def test_a_missing_keyword_the_jd_does_not_hold_is_not_in_the_jd():
    answer = {**GOOD, "missing_keywords": ["Kubernetes", "Rust"]}
    problems = keyword_problems(answer, RESUME, JD)
    assert problems.not_in_jd == ("Rust",)


def test_a_missing_keyword_may_come_from_the_duties():
    answer = {**GOOD, "missing_keywords": ["patient records"]}
    assert keyword_problems(answer, RESUME, JD).not_in_jd == ()


def test_a_keyword_in_both_lists_is_a_contradiction():
    answer = {
        **GOOD,
        "matching_keywords": ["Python", "FastAPI"],
        "missing_keywords": ["fastapi", "Kubernetes"],
    }
    problems = keyword_problems(answer, RESUME, JD)
    assert problems.contradictory == ("fastapi",)


def test_a_missing_keyword_the_resume_lists_as_a_skill_is_a_contradiction():
    answer = {**GOOD, "missing_keywords": ["Kubernetes", "PostgreSQL"]}
    problems = keyword_problems(answer, RESUME, JD)
    assert problems.contradictory == ("PostgreSQL",)


def test_a_contradiction_is_named_once():
    answer = {
        **GOOD,
        "matching_keywords": ["PostgreSQL"],
        "missing_keywords": ["PostgreSQL"],
    }
    assert keyword_problems(answer, RESUME, JD).contradictory == ("PostgreSQL",)


def test_values_that_are_not_text_in_the_lists_are_ignored():
    answer = {**GOOD, "matching_keywords": [None, 5, "Python"], "missing_keywords": [7]}
    assert keyword_problems(answer, RESUME, JD) == KeywordProblems()


def test_lists_that_are_not_lists_are_empty():
    answer = {**GOOD, "matching_keywords": "Python", "missing_keywords": None}
    assert keyword_problems(answer, RESUME, JD) == KeywordProblems()


def test_an_answer_that_is_not_a_dict_has_no_keyword_problems():
    assert keyword_problems(None, RESUME, JD) == KeywordProblems()
    assert keyword_problems([], RESUME, JD) == KeywordProblems()


def test_a_resume_that_is_not_a_dict_holds_nothing():
    problems = keyword_problems(GOOD, None, JD)
    assert problems.invented == ("Python", "PostgreSQL", "FastAPI")


# ── the feedback ─────────────────────────────────────────────


def test_a_summary_and_specific_recommendations_have_no_problem():
    assert feedback_problems(GOOD, missing=["Kubernetes", "AWS", "Redis"]) == ()


def test_an_answer_with_no_summary_is_reported():
    assert feedback_problems({**GOOD, "summary": "  "}) == ("no summary",)
    assert feedback_problems({**GOOD, "summary": None}) == ("no summary",)
    assert feedback_problems({**GOOD, "summary": 5}) == ("no summary",)


def test_an_answer_with_no_recommendations_is_reported():
    assert feedback_problems({**GOOD, "recommendations": []}) == ("no recommendations",)
    assert feedback_problems({**GOOD, "recommendations": ["", " "]}) == (
        "no recommendations",
    )
    assert feedback_problems({**GOOD, "recommendations": "Add Kubernetes"}) == (
        "no recommendations",
    )


def test_empty_advice_is_reported():
    answer = {
        **GOOD,
        "recommendations": ["Improve your resume", "Add Kubernetes to your skills"],
    }
    assert feedback_problems(answer, missing=["Kubernetes"]) == (
        "1 empty recommendation(s)",
    )


@pytest.mark.parametrize(
    "advice",
    [
        "Improve your resume.",
        "Tailor your resume to the job",
        "Add more keywords",
        "Update your CV",
        "Optimise your resume for ATS",
    ],
)
def test_each_empty_phrase_is_found(advice):
    answer = {**GOOD, "recommendations": [advice]}
    assert "1 empty recommendation(s)" in feedback_problems(answer)


def test_a_long_recommendation_that_begins_like_empty_advice_is_not_empty():
    advice = (
        "Improve your resume by adding the Kubernetes clusters you ran at TechCorp "
        "and how many services they served"
    )
    answer = {**GOOD, "recommendations": [advice]}
    assert "empty" not in " ".join(feedback_problems(answer))


def test_empty_advice_is_counted():
    answer = {
        **GOOD,
        "recommendations": ["Improve your resume", "Tailor your resume", "Add Redis"],
    }
    assert "2 empty recommendation(s)" in feedback_problems(answer)


def test_a_repeated_recommendation_is_reported():
    answer = {
        **GOOD,
        "recommendations": [
            "Add Kubernetes to your skills.",
            "add kubernetes to your skills",
        ],
    }
    assert "a recommendation is repeated" in feedback_problems(answer)


def test_a_missing_skill_has_to_be_named_in_a_recommendation():
    answer = {
        **GOOD,
        "recommendations": ["Add quantified impact to your role at TechCorp"],
    }
    assert feedback_problems(answer, missing=["Kubernetes"]) == (
        "no recommendation names a missing skill",
    )


def test_one_missing_skill_named_is_enough():
    answer = {**GOOD, "recommendations": ["Show the Redis cache you built at TechCorp"]}
    assert feedback_problems(answer, missing=["Kubernetes", "Redis"]) == ()


def test_nothing_is_asked_when_no_skill_is_missing():
    answer = {
        **GOOD,
        "recommendations": ["Add quantified impact to your role at TechCorp"],
    }
    assert feedback_problems(answer, missing=[]) == ()


def test_a_skill_named_as_part_of_a_longer_word_is_not_named():
    answer = {
        **GOOD,
        "recommendations": ["Show your Rediscovery project in more detail"],
    }
    assert "no recommendation names a missing skill" in feedback_problems(
        answer, missing=["Redis"]
    )


def test_a_declared_profile_gets_no_advice_about_layout():
    answer = {
        **GOOD,
        "summary": "A fair match, based on the skills the candidate typed.",
        "recommendations": ["Add your contact details at the top of the page"],
    }
    assert feedback_problems(answer, declared=True) == (
        "layout advice for a declared profile",
    )


@pytest.mark.parametrize(
    "advice",
    [
        "Add dates to each role",
        "Add a skills section",
        "Write two sections: one for skills and one for education",
        "Include your contact information",
    ],
)
def test_each_kind_of_layout_advice_is_found_for_a_declared_profile(advice):
    answer = {
        **GOOD,
        "summary": "Based on the skills the candidate typed.",
        "recommendations": [advice],
    }
    assert "layout advice for a declared profile" in feedback_problems(
        answer, declared=True
    )


def test_layout_advice_is_allowed_for_a_resume():
    answer = {**GOOD, "recommendations": ["Add a skills section with your key tools"]}
    assert feedback_problems(answer) == ()


def test_the_summary_of_a_declared_profile_says_it_is_based_on_skills():
    clean = ["Show the Kubernetes work you have done"]
    answer = {**GOOD, "summary": "A strong match.", "recommendations": clean}
    assert feedback_problems(answer, declared=True) == (
        "the summary does not say it is based on skills",
    )
    answer = {
        **GOOD,
        "summary": "A strong match, based on the skills typed.",
        "recommendations": clean,
    }
    assert feedback_problems(answer, declared=True) == ()


def test_a_declared_profile_with_no_summary_is_reported_once():
    answer = {**GOOD, "summary": "", "recommendations": ["Show the Kubernetes work"]}
    problems = feedback_problems(answer, declared=True)
    assert problems == ("no summary",)


def test_a_resume_needs_no_word_about_skills_in_its_summary():
    assert feedback_problems({**GOOD, "summary": "A strong match."}) == ()


def test_feedback_of_something_that_is_not_a_dict_is_no_answer():
    assert feedback_problems(None) == ("no answer",)
    assert feedback_problems("text") == ("no answer",)


def test_several_problems_are_reported_together_in_a_fixed_order():
    answer = {"summary": "", "recommendations": []}
    assert feedback_problems(answer, missing=["X"], declared=True) == (
        "no summary",
        "no recommendations",
    )


# ── across answers ───────────────────────────────────────────


def test_a_missing_required_skill_is_added_to_a_copy_of_the_resume():
    result = add_missing_skill(RESUME, JD, MATCHED)
    assert result is not None
    variant, skill = result
    assert skill == "Kubernetes"
    assert variant["skills"] == [
        "Python",
        "FastAPI",
        "Docker",
        "PostgreSQL",
        "Kubernetes",
    ]
    assert RESUME["skills"] == ["Python", "FastAPI", "Docker", "PostgreSQL"]
    assert variant is not RESUME and variant["experience"] is not RESUME["experience"]


def test_the_first_unmatched_skill_in_the_order_of_the_jd_is_the_one_added():
    variant, skill = add_missing_skill(RESUME, JD, ["Python", "Kubernetes", "AWS"])
    assert skill == "PostgreSQL"
    variant, skill = add_missing_skill(RESUME, JD, ["Kubernetes", "PostgreSQL"])
    assert skill == "Python"


def test_the_labels_decide_which_skill_is_missing_not_the_resume_text():
    # The resume lists PostgreSQL, but the labels say it was not matched.
    variant, skill = add_missing_skill(
        RESUME, {**JD, "skills_required": ["PostgreSQL"]}, []
    )
    assert skill == "PostgreSQL"


def test_nothing_is_added_when_every_required_skill_is_matched():
    assert add_missing_skill(RESUME, JD, JD["skills_required"]) is None


def test_nothing_is_added_when_the_jd_requires_no_skill():
    assert add_missing_skill(RESUME, {**JD, "skills_required": []}, []) is None
    assert add_missing_skill(RESUME, {}, []) is None


def test_a_resume_with_no_skills_list_gets_one():
    variant, skill = add_missing_skill({"experience_years": 1}, JD, [])
    assert variant["skills"] == ["Python"] and skill == "Python"
    variant, skill = add_missing_skill({"skills": "Python"}, JD, [])
    assert variant["skills"] == ["Python"]


def test_what_is_not_a_dict_gets_no_variant():
    assert add_missing_skill(None, JD, []) is None
    assert add_missing_skill([], JD, []) is None


def test_a_declared_profile_keeps_its_source_in_the_variant():
    variant, _ = add_missing_skill(DECLARED_RESUME, JD, [])
    assert variant["source"] == "declared"
    assert DECLARED_RESUME["skills"] == ["Python", "PostgreSQL", "Docker"]


def test_score_change_is_the_variant_minus_the_base():
    assert score_change({"ats_score": 40}, {"ats_score": 46}) == 6
    assert score_change({"ats_score": 40}, {"ats_score": 37}) == -3
    assert score_change({"ats_score": 40}, {"ats_score": 40}) == 0


def test_score_change_has_no_value_when_an_answer_has_no_score():
    failed = {"ats_score": 0, "_parse_error": True}
    assert score_change(failed, {"ats_score": 40}) is None
    assert score_change({"ats_score": 40}, failed) is None
    assert score_change(None, {"ats_score": 40}) is None


def test_a_higher_or_equal_score_never_lowers():
    assert never_lowers({"ats_score": 40}, {"ats_score": 46}) is True
    assert never_lowers({"ats_score": 40}, {"ats_score": 40}) is True


def test_a_lower_score_lowers():
    assert never_lowers({"ats_score": 40}, {"ats_score": 39}) is False


def test_the_slack_allows_a_small_drop():
    assert never_lowers({"ats_score": 40}, {"ats_score": 38}, slack=2) is True
    assert never_lowers({"ats_score": 40}, {"ats_score": 37}, slack=2) is False


def test_never_lowers_has_no_verdict_without_two_scores():
    assert (
        never_lowers({"ats_score": 0, "_parse_error": True}, {"ats_score": 5}) is None
    )


def test_the_spread_is_the_highest_score_minus_the_lowest():
    answers = [{"ats_score": 40}, {"ats_score": 46}, {"ats_score": 43}]
    assert spread(answers) == 6
    assert spread([{"ats_score": 40}, {"ats_score": 40}]) == 0


def test_the_spread_leaves_out_answers_without_a_score():
    answers = [
        {"ats_score": 40},
        {"ats_score": 0, "_parse_error": True},
        {"ats_score": 44},
    ]
    assert spread(answers) == 4


def test_the_spread_needs_two_scores():
    assert spread([]) is None
    assert spread([{"ats_score": 40}]) is None
    assert spread([{"ats_score": 40}, None]) is None


# ── one case ─────────────────────────────────────────────────


def test_an_answer_that_follows_its_case_scores_clean():
    scores = score_answer(GOOD, RESUME, JD, EXPECTED)
    assert isinstance(scores, AtsScores)
    assert not scores.failed and scores.score == 42
    assert scores.in_range and scores.in_rubric
    assert scores.bounds == (21, 56)
    assert scores.keywords == KeywordProblems()
    assert scores.feedback == ()


def test_a_score_outside_the_labelled_range_is_not_in_range():
    scores = score_answer({**GOOD, "ats_score": 60}, RESUME, JD, EXPECTED)
    assert not scores.in_range
    assert scores.in_rubric is False  # 60 is also above the rubric's 56


def test_a_score_inside_the_rubric_but_outside_the_range_is_only_out_of_range():
    scores = score_answer({**GOOD, "ats_score": 25}, RESUME, JD, EXPECTED)
    assert not scores.in_range and scores.in_rubric


def test_a_score_the_rubric_does_not_allow_is_out_of_the_rubric():
    scores = score_answer({**GOOD, "ats_score": 95}, RESUME, JD, EXPECTED)
    assert not scores.in_rubric


def test_the_ends_of_the_labelled_range_are_in_range():
    assert score_answer({**GOOD, "ats_score": 30}, RESUME, JD, EXPECTED).in_range
    assert score_answer({**GOOD, "ats_score": 55}, RESUME, JD, EXPECTED).in_range


def test_a_failed_answer_is_wrong_everywhere_and_has_no_problems_listed():
    fallback = {"ats_score": 0, "_parse_error": True, "recommendations": ["x"]}
    scores = score_answer(fallback, RESUME, JD, EXPECTED)
    assert scores.failed and scores.score is None
    assert not scores.in_range and not scores.in_rubric
    assert scores.keywords == KeywordProblems()
    assert scores.feedback == ("no answer",)
    assert scores.bounds == (21, 56)


def test_something_that_is_not_a_dict_is_a_failed_answer():
    scores = score_answer(None, RESUME, JD, EXPECTED)
    assert scores.failed and not scores.in_range


def test_the_labels_decide_the_bounds_and_the_missing_skills():
    expected = {**EXPECTED, "matched_required": ["Python"]}
    scores = score_answer(GOOD, RESUME, JD, expected)
    assert scores.bounds == (13, 48)  # 8 points for one of five required skills
    answer = {**GOOD, "recommendations": ["Show the Redis cache you built at TechCorp"]}
    assert score_answer(answer, RESUME, JD, expected).feedback == ()
    answer = {**GOOD, "recommendations": ["Add numbers to your role at TechCorp"]}
    assert score_answer(answer, RESUME, JD, expected).feedback == (
        "no recommendation names a missing skill",
    )


def test_a_declared_profile_is_scored_with_its_own_bounds_and_feedback_rules():
    answer = {
        **GOOD,
        "ats_score": 70,
        "summary": "Based on the skills the candidate typed.",
        "recommendations": ["Add a skills section"],
    }
    expected = {
        "matched_required": ["Python", "PostgreSQL", "AWS"],
        "score_min": 60,
        "score_max": 78,
    }
    scores = score_answer(answer, DECLARED_RESUME, JD, expected)
    assert scores.bounds == (58, 79)
    assert scores.in_range and scores.in_rubric
    assert "layout advice for a declared profile" in scores.feedback


def test_a_missing_score_bound_is_an_error_in_the_labels():
    with pytest.raises(ValueError, match="score_min must be a number"):
        score_answer(GOOD, RESUME, JD, {"matched_required": [], "score_max": 5})
    with pytest.raises(ValueError, match="score_max must be a number"):
        score_answer(GOOD, RESUME, JD, {"matched_required": [], "score_min": 5})
    with pytest.raises(ValueError, match="score_min must be a number"):
        score_answer(GOOD, RESUME, JD, {"score_min": True, "score_max": 5})


def test_no_matched_skills_in_the_labels_means_none_matched():
    scores = score_answer(GOOD, RESUME, JD, {"score_min": 5, "score_max": 40})
    assert scores.bounds == (5, 40)


def test_scoring_does_not_change_its_inputs():
    resume, jd, expected, answer = (
        copy.deepcopy(x) for x in (RESUME, JD, EXPECTED, GOOD)
    )
    score_answer(answer, resume, jd, expected)
    assert (resume, jd, expected, answer) == (RESUME, JD, EXPECTED, GOOD)


def test_the_rubric_numbers_are_the_prompts():
    from app.llm.prompts.ats_prompts import ATS_CHECK_PROMPT

    for points in (
        ats.SKILLS_POINTS,
        ats.EXPERIENCE_POINTS,
        ats.TITLE_POINTS,
        ats.DOMAIN_POINTS,
        ats.FORMATTING_MAX,
    ):
        assert f"| {points} " in ATS_CHECK_PROMPT.replace("|  ", "| ").replace(
            "  |", " |"
        )
    assert "round(sum * 100 / 75)" in ats_declared_note()
    assert ats.DECLARED_TOTAL == 75


def ats_declared_note() -> str:
    from app.llm.prompts.ats_prompts import DECLARED_NOTE

    return DECLARED_NOTE


# ── gaps found by the mutation check ─────────────────────────


def test_only_texts_that_hold_something_are_read_from_a_value():
    assert ats._texts({"a": ["", " ", "x", ("y", 3, None)], "b": {"c": "z"}}) == [
        "x",
        "y",
        "z",
    ]


def test_a_list_of_names_is_trimmed_and_may_be_a_tuple():
    assert ats._names([" Python ", "", "  ", 4, None, "Go"]) == ["Python", "Go"]
    assert ats._names(("Python", " Go ")) == ["Python", "Go"]
    assert ats._names("Python") == []


def test_a_required_skill_made_only_of_symbols_is_not_a_skill():
    jd = {"skills_required": ["--", "Python", "python"]}
    assert ats._required(jd) == ["Python"]


def test_a_flag_is_not_a_score_even_when_the_range_holds_one():
    assert within(True, 0, 5) is False
    assert within(False, -1, 5) is False


def test_a_term_with_nothing_in_it_is_in_no_text():
    assert ats._term_in("", [""]) is False
    assert ats._term_in("--", ["--", "a b"]) is False


def test_a_skill_is_only_the_same_label_not_a_part_of_one():
    assert ats._is_skill("JavaScript", ["Java"]) is False
    assert ats._is_skill("Java", ["JavaScript"]) is False
    assert ats._is_skill("--", ["**"]) is False
    assert ats._is_skill("java", ["Java"]) is True


def test_a_matching_keyword_that_only_starts_like_a_skill_is_invented():
    resume = {"skills": ["Java"], "experience": []}
    answer = {**GOOD, "matching_keywords": ["JavaScript"], "missing_keywords": []}
    assert keyword_problems(answer, resume, JD).invented == ("JavaScript",)


def test_a_keyword_in_both_lists_is_found_by_its_label_not_its_spelling():
    answer = {
        **GOOD,
        "matching_keywords": ["kubernetes"],
        "missing_keywords": ["Kubernetes"],
    }
    assert keyword_problems(answer, RESUME, JD).contradictory == ("Kubernetes",)


def test_a_resume_skill_listed_as_missing_is_a_contradiction_without_the_other_list():
    answer = {
        **GOOD,
        "matching_keywords": ["Python"],
        "missing_keywords": ["Kubernetes", "PostgreSQL"],
    }
    assert keyword_problems(answer, RESUME, JD).contradictory == ("PostgreSQL",)


@pytest.mark.parametrize(
    "problems",
    [
        KeywordProblems(invented=("x",)),
        KeywordProblems(not_in_jd=("x",)),
        KeywordProblems(contradictory=("x",)),
    ],
)
def test_any_one_kind_of_keyword_problem_counts(problems):
    assert problems.any is True


def test_no_keyword_problem_is_none():
    assert KeywordProblems().any is False


def test_eight_words_is_still_short_advice_and_nine_is_not():
    eight = "Improve your resume by being better at it"
    nine = "Improve your resume by being much better at it"
    assert len(eight.split()) == 8 and len(nine.split()) == 9
    assert "1 empty recommendation(s)" in feedback_problems(
        {**GOOD, "recommendations": [eight]}
    )
    assert "empty" not in " ".join(
        feedback_problems({**GOOD, "recommendations": [nine]})
    )


def test_advice_that_only_mentions_the_phrase_later_is_not_empty():
    answer = {**GOOD, "recommendations": ["Add Redis, then tailor your resume"]}
    assert "empty" not in " ".join(feedback_problems(answer))


def test_the_spread_does_not_depend_on_the_order():
    answers = [{"ats_score": 46}, {"ats_score": 40}, {"ats_score": 43}]
    assert spread(answers) == 6


def test_one_point_outside_the_labelled_range_is_out_of_range():
    assert not score_answer({**GOOD, "ats_score": 56}, RESUME, JD, EXPECTED).in_range
    assert not score_answer({**GOOD, "ats_score": 29}, RESUME, JD, EXPECTED).in_range


def test_a_failed_answer_has_no_keyword_problems_even_if_it_lists_keywords():
    failed = {
        "ats_score": 0,
        "_parse_error": True,
        "matching_keywords": ["Invented"],
        "missing_keywords": ["Nothing in the JD"],
    }
    assert score_answer(failed, RESUME, JD, EXPECTED).keywords == KeywordProblems()


def test_nothing_is_asked_about_missing_skills_when_the_labels_match_them_all():
    expected = {
        "matched_required": list(JD["skills_required"]),
        "score_min": 60,
        "score_max": 80,
    }
    answer = {
        **GOOD,
        "ats_score": 70,
        "recommendations": ["Add quantified impact to your role at TechCorp"],
    }
    assert score_answer(answer, RESUME, JD, expected).feedback == ()


def test_labels_that_are_not_text_are_left_out_of_the_matched_skills():
    expected = {**EXPECTED, "matched_required": ["Python", None, " PostgreSQL "]}
    scores = score_answer(GOOD, RESUME, JD, expected)
    assert scores.bounds == (21, 56)
    assert scores.feedback == ()
