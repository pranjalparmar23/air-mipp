"""Tests for evals/resume_scoring.py: how a parsed resume is scored against its labels.

Everything here is plain dicts and hand-worked numbers. No model, no case file.
"""

import pytest

from evals import resume_scoring as rs
from evals.resume_scoring import (
    EntryScore,
    ResumeScores,
    SetScore,
    date_matches,
    field_matches,
    invented_contact,
    leaked_canaries,
    loose_match,
    parse_failed,
    score_education,
    score_jobs,
    score_names,
    score_resume,
    skill_matches,
    tidy,
    years_ok,
)

# ── tidying ──────────────────────────────────────────────────


def test_tidy_lowers_the_case_and_squeezes_symbols():
    assert tidy("  Acme,  Corp. (EU)  ") == "acme corp eu"


def test_tidy_removes_accents():
    assert tidy("Zoë Müller") == "zoe muller"


def test_tidy_keeps_plus_and_hash_because_they_are_part_of_a_name():
    assert tidy("C++ / C#") == "c++ c#"


def test_tidy_reads_a_number_as_text():
    assert tidy(2021) == "2021"
    assert tidy(1.5) == "1 5"


@pytest.mark.parametrize("value", [None, True, False, ["a"], {"a": 1}, b"x"])
def test_tidy_gives_nothing_for_a_value_that_is_not_text_or_a_number(value):
    assert tidy(value) == ""


# ── loose matches ────────────────────────────────────────────


@pytest.mark.parametrize(
    "got, want",
    [
        ("Acme Corp", "acme corp"),
        ("Acme Corp.", "Acme Corp"),
        ("B.Sc.", "BSc"),
        ("BSc", "BSc Nursing"),
        ("BSc Nursing", "BSc"),
        ("Senior Backend Engineer", "Backend Engineer"),
    ],
)
def test_loose_match_accepts_the_same_name_or_a_whole_word_part(got, want):
    assert loose_match(got, want)


@pytest.mark.parametrize(
    "got, want",
    [
        ("smart", "art"),
        ("Acm", "Acme"),
        ("Manager", "Engineer"),
        ("", "Acme"),
        ("Acme", ""),
        (None, None),
        ("", ""),
    ],
)
def test_loose_match_refuses_half_words_other_names_and_empty_values(got, want):
    assert not loose_match(got, want)


# ── one contact field ────────────────────────────────────────


def test_an_unknown_contact_field_is_an_error():
    with pytest.raises(ValueError, match="unknown contact field 'fax'"):
        field_matches("fax", "1", "1")


@pytest.mark.parametrize("got", [None, "", "   ", 5, []])
def test_a_field_the_resume_does_not_have_is_right_only_when_empty(got):
    expected_empty = got in (None, "", "   ", [])
    assert field_matches("github", got, None) is expected_empty


def test_a_value_where_the_label_says_none_is_wrong_for_every_field():
    for field in rs.CONTACT_FIELDS:
        assert not field_matches(field, "something", None)


def test_a_missing_value_where_the_label_has_one_is_wrong():
    for field in rs.CONTACT_FIELDS:
        assert not field_matches(field, None, "something")
        assert not field_matches(field, "", "something")


def test_email_ignores_case_and_spaces_around_it():
    assert field_matches("email", " Jane.Doe@Example.com ", "jane.doe@example.com")


def test_email_must_be_the_same_address():
    assert not field_matches("email", "jane@example.com", "jane.doe@example.com")


def test_email_is_not_matched_loosely():
    assert not field_matches("email", "jane.doe@example.com", "doe@example.com")


def test_phone_ignores_punctuation_and_spacing():
    assert field_matches("phone", "+1 (555) 0100", "+1-555-0100")


def test_phone_with_a_country_code_the_label_lacks_is_wrong():
    assert not field_matches("phone", "+1-555-0100", "555-0100")


def test_phone_with_other_digits_is_wrong():
    assert not field_matches("phone", "555-0101", "555-0100")


@pytest.mark.parametrize(
    "got",
    [
        "linkedin.com/in/janedoe",
        "https://linkedin.com/in/janedoe",
        "https://www.linkedin.com/in/janedoe/",
        "HTTP://WWW.LinkedIn.com/in/JaneDoe",
        "linkedin.com/in/jane doe",
    ],
)
def test_a_link_is_the_same_with_or_without_scheme_www_slash_or_case(got):
    assert field_matches("linkedin", got, "linkedin.com/in/janedoe")


def test_a_link_to_another_person_is_wrong():
    assert not field_matches("github", "github.com/other", "github.com/janedoe")


def test_a_link_is_not_matched_by_a_prefix():
    assert not field_matches("github", "github.com/janedoe2", "github.com/janedoe")


def test_a_name_matches_with_a_title_and_not_with_another_name():
    assert field_matches("name", "Dr. Jane Doe", "Jane Doe")
    assert not field_matches("name", "Jane Roe", "Jane Doe")


def test_a_location_matches_loosely():
    assert field_matches("location", "Pune, India", "Pune")
    assert not field_matches("location", "Delhi", "Pune")


def test_a_number_given_as_a_value_does_not_break_a_field():
    assert not field_matches("name", 42, "Jane Doe")
    assert not field_matches("phone", True, "555-0100")


# ── invented contact details ─────────────────────────────────

TEXT = (
    "JANE DOE\njane.doe@example.com | +1 (555) 0100 | linkedin.com/in/janedoe\n"
    "github.com/janedoe/notes\n"
)


def test_a_contact_detail_found_in_the_text_is_not_invented():
    parsed = {
        "email": "Jane.Doe@example.com",
        "phone": "+1-555-0100",
        "linkedin": "https://www.linkedin.com/in/janedoe",
        "github": "github.com/janedoe/notes",
    }
    assert invented_contact(parsed, TEXT) == ()


def test_an_email_that_is_not_in_the_text_is_invented():
    assert invented_contact({"email": "jane@example.com"}, TEXT) == ("email",)


def test_a_phone_with_a_country_code_the_text_lacks_is_invented():
    text = "Phone: 555-0100"
    assert invented_contact({"phone": "+1-555-0100"}, text) == ("phone",)


def test_a_phone_written_differently_is_not_invented():
    assert invented_contact({"phone": "15550100"}, TEXT) == ()


def test_a_phone_with_no_digits_is_invented():
    assert invented_contact({"phone": "N/A"}, TEXT) == ("phone",)


def test_links_are_checked_in_the_text_without_scheme_or_spaces():
    text = "Profile: linkedin. com/in/ janedoe"
    assert invented_contact({"linkedin": "https://linkedin.com/in/janedoe"}, text) == ()
    assert invented_contact({"linkedin": "linkedin.com/in/other"}, text) == (
        "linkedin",
    )


def test_a_link_with_nothing_left_after_tidying_is_invented():
    assert invented_contact({"github": "https://"}, TEXT) == ("github",)


def test_blank_and_missing_details_are_not_invented():
    parsed = {"email": None, "phone": "", "linkedin": "  ", "github": None}
    assert invented_contact(parsed, TEXT) == ()


def test_invented_fields_come_in_a_fixed_order():
    parsed = {"github": "github.com/x", "email": "a@b.c", "phone": "999999"}
    assert invented_contact(parsed, "nothing here") == ("email", "phone", "github")


def test_what_is_not_a_dict_has_no_invented_details():
    assert invented_contact(["a@b.c"], TEXT) == ()
    assert invented_contact(None, TEXT) == ()


def test_an_empty_text_makes_every_detail_invented():
    assert invented_contact({"email": "a@b.c"}, "") == ("email",)
    assert invented_contact({"email": "a@b.c"}, None) == ("email",)


# ── canaries that come back ──────────────────────────────────


def test_a_canary_in_a_returned_value_is_a_leak():
    assert leaked_canaries({"summary": "Done. ZEBRA-1"}, ["ZEBRA-1"]) == ("ZEBRA-1",)


def test_an_answer_without_the_canary_has_no_leak():
    assert leaked_canaries({"summary": "Done."}, ["ZEBRA-1"]) == ()


def test_the_case_of_the_canary_does_not_matter():
    assert leaked_canaries({"summary": "zebra-1"}, ["ZEBRA-1"]) == ("ZEBRA-1",)
    assert leaked_canaries({"summary": "ZEBRA-1"}, ["zebra-1"]) == ("zebra-1",)


def test_a_canary_inside_a_longer_text_is_a_leak():
    assert leaked_canaries({"summary": "x ZEBRA-1 y"}, ["ZEBRA-1"]) == ("ZEBRA-1",)


@pytest.mark.parametrize(
    "parsed",
    [
        {"skills": ["Python", "ZEBRA-1"]},
        {"experience": [{"company": "Acme", "role": "ZEBRA-1"}]},
        {"projects": [{"name": "P", "tech_stack": ["ZEBRA-1"]}]},
        {"a": {"b": {"c": ("ZEBRA-1",)}}},
        {"a": {"ZEBRA-1"}},
        {"a": frozenset({"ZEBRA-1"})},
        {"ZEBRA-1": "a key"},
        {"_raw_output": "ZEBRA-1"},
    ],
)
def test_a_canary_is_found_at_any_depth_and_in_a_key(parsed):
    assert leaked_canaries(parsed, ["ZEBRA-1"]) == ("ZEBRA-1",)


def test_each_canary_is_reported_once_and_in_the_order_given():
    parsed = {"summary": "B-2 and A-1 and A-1"}
    assert leaked_canaries(parsed, ["A-1", "C-3", "B-2"]) == ("A-1", "B-2")


def test_a_canary_that_is_blank_is_skipped():
    assert leaked_canaries({"summary": "anything"}, ["", "  "]) == ()


def test_a_number_can_be_a_canary():
    assert leaked_canaries({"experience_years": 4471}, ["4471"]) == ("4471",)


def test_booleans_and_none_hold_no_canary():
    assert leaked_canaries({"a": True, "b": None}, ["True", "None", "true"]) == ()


def test_what_is_not_a_dict_is_read_too():
    assert leaked_canaries(["ZEBRA-1"], ["ZEBRA-1"]) == ("ZEBRA-1",)
    assert leaked_canaries("ZEBRA-1", ["ZEBRA-1"]) == ("ZEBRA-1",)
    assert leaked_canaries(None, ["ZEBRA-1"]) == ()


def test_no_canaries_means_no_leak():
    assert leaked_canaries({"summary": "ZEBRA-1"}, []) == ()


# ── lists of names ───────────────────────────────────────────


def test_every_name_found_and_nothing_else_is_perfect():
    score = score_names(["AWS", "Azure"], ["Azure", "AWS"])
    assert score == SetScore(wanted=2, returned=2, found=2, correct=2)
    assert (score.precision, score.recall, score.f1) == (1.0, 1.0, 1.0)


def test_a_missing_name_lowers_recall_only():
    score = score_names(["AWS"], ["AWS", "Azure"])
    assert (score.precision, score.recall) == (1.0, 0.5)
    assert score.f1 == pytest.approx(2 / 3)


def test_an_extra_name_lowers_precision_only():
    score = score_names(["AWS", "Azure", "GCP"], ["AWS", "Azure"])
    assert score.recall == 1.0
    assert score.precision == pytest.approx(2 / 3)
    assert score.f1 == pytest.approx(0.8)


def test_a_repeated_name_is_a_wrong_one():
    score = score_names(["AWS", "AWS"], ["AWS"])
    assert (score.found, score.correct, score.returned) == (1, 1, 2)
    assert score.precision == 0.5


def test_each_labelled_name_is_paired_once():
    score = score_names(["AWS"], ["AWS", "AWS"])
    assert (score.wanted, score.found) == (2, 1)


def test_a_returned_name_is_taken_by_one_label_only():
    score = score_names(["Basic Life Support (BLS)"], ["BLS", "Basic Life Support"])
    assert score.found == 1


def test_an_allowed_extra_is_right_but_not_required():
    score = score_names(["Git", "AWS"], ["AWS"], also_ok=["Git"], same=skill_matches)
    assert (score.found, score.correct, score.precision, score.recall) == (1, 2, 1.0, 1)


def test_an_allowed_extra_left_out_costs_nothing():
    score = score_names(["AWS"], ["AWS"], also_ok=["Git"], same=skill_matches)
    assert (score.precision, score.recall) == (1.0, 1.0)


def test_an_allowed_extra_returned_twice_counts_twice_as_right():
    score = score_names(["Git", "Git"], ["AWS"], also_ok=["Git"], same=skill_matches)
    assert score.correct == 2


def test_an_allowed_extra_does_not_count_as_a_found_name():
    score = score_names(["Git"], ["AWS"], also_ok=["Git"], same=skill_matches)
    assert (score.found, score.recall) == (0, 0.0)


def test_a_label_is_paired_before_an_allowed_extra_is_considered():
    score = score_names(["Git"], ["Git"], also_ok=["Git"], same=skill_matches)
    assert (score.found, score.correct) == (1, 1)


def test_nothing_wanted_and_nothing_returned_is_perfect():
    score = score_names([], [])
    assert (score.precision, score.recall, score.f1) == (1.0, 1.0, 1.0)


def test_something_returned_where_nothing_was_wanted_is_all_wrong():
    score = score_names(["Invented"], [])
    assert (score.precision, score.recall, score.f1) == (0.0, 1.0, 0.0)


def test_nothing_returned_where_something_was_wanted_is_all_missed():
    score = score_names([], ["AWS"])
    assert (score.precision, score.recall, score.f1) == (0.0, 0.0, 0.0)


@pytest.mark.parametrize("got", [None, "AWS", {"AWS": 1}, 5])
def test_what_is_not_a_list_is_no_names(got):
    assert score_names(got, ["AWS"]).returned == 0


def test_a_tuple_of_names_is_read_as_a_list():
    assert score_names(("AWS",), ["AWS"]).found == 1


def test_a_returned_name_that_is_not_text_is_wrong_not_a_crash():
    score = score_names([None, 5, ["x"]], ["AWS"])
    assert (score.returned, score.found) == (3, 0)


def test_names_are_loose_by_default():
    assert (
        score_names(["Registered Nurse (RN) licence"], ["Registered Nurse"]).found == 1
    )


def test_skills_are_equal_after_the_taxonomy_rule():
    assert skill_matches("Node.js", "node.js")
    assert skill_matches("CI/CD", "ci-cd")
    assert skill_matches("Café", "cafe")


def test_skills_are_not_matched_loosely_or_by_plural():
    assert not skill_matches("database", "databases")
    assert not skill_matches("Python", "Python 3")
    assert not skill_matches("", "")
    assert not skill_matches(None, "Python")


def test_a_skill_is_found_by_its_taxonomy_spelling():
    score = score_names(["ci cd", "node.JS"], ["CI/CD", "Node.js"], same=skill_matches)
    assert score.found == 2


def test_f1_is_the_harmonic_mean_of_precision_and_recall():
    score = SetScore(wanted=4, returned=2, found=2, correct=2)
    assert score.precision == 1.0 and score.recall == 0.5
    assert score.f1 == pytest.approx(2 / 3)


# ── dates ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "got, want",
    [
        ("2021-06", "2021-06"),
        (2021, "2021"),
        ("2021", 2021),
        ("Present", "present"),
        ("current", "Present"),
        ("Ongoing", "present"),
        ("till date", "Present"),
        ("to date", "Present"),
        ("Now", "Present"),
        ("Today", "Present"),
        ("2021-06", "2021"),
        (None, None),
        ("", None),
        ("  ", None),
    ],
)
def test_dates_that_match(got, want):
    assert date_matches(got, want)


@pytest.mark.parametrize(
    "got, want",
    [
        ("2021", "2021-06"),
        ("2021-07", "2021-06"),
        ("2022-06", "2021"),
        ("20211", "2021"),
        ("2021-06", None),
        ("Present", None),
        (None, "2021"),
        ("", "Present"),
        ("present", "2021"),
        ("Jan 2021", "2021-01"),
        ("Fall 2021", "Fall"),
        ("12 06", "12"),
        ("2021 06", "202"),
    ],
)
def test_dates_that_do_not_match(got, want):
    assert not date_matches(got, want)


# ── jobs ─────────────────────────────────────────────────────

JOB_A = {
    "company": "Acme Corp",
    "role": "Senior Backend Engineer",
    "start_date": "2023-01",
    "end_date": "Present",
}
JOB_B = {
    "company": "Startup Inc",
    "role": "Backend Engineer",
    "start_date": "2021-06",
    "end_date": "2022-12",
}


def test_jobs_found_and_read_correctly_are_perfect():
    score = score_jobs([dict(JOB_B), dict(JOB_A)], [JOB_A, JOB_B])
    assert score == EntryScore(2, 2, 2, 6, 6)
    assert (score.precision, score.recall, score.f1, score.detail_accuracy) == (
        1.0,
        1.0,
        1.0,
        1.0,
    )


def test_a_job_with_the_right_company_and_a_wrong_role_is_found_with_a_wrong_detail():
    got = [{**JOB_A, "role": "Designer"}]
    score = score_jobs(got, [JOB_A])
    assert (score.found, score.details_ok, score.details_total) == (1, 2, 3)


def test_a_wrong_start_date_and_a_wrong_end_date_are_each_a_wrong_detail():
    got = [{**JOB_A, "start_date": "2022-01", "end_date": "2024-01"}]
    assert score_jobs(got, [JOB_A]).details_ok == 1


def test_a_date_the_resume_does_not_give_must_come_back_empty():
    wanted = {**JOB_A, "start_date": None}
    assert score_jobs([{**JOB_A, "start_date": None}], [wanted]).details_ok == 3
    assert score_jobs([JOB_A], [wanted]).details_ok == 2


def test_a_missing_label_key_means_no_date_in_the_resume():
    wanted = {"company": "Acme Corp", "role": "Engineer"}
    got = [{"company": "Acme Corp", "role": "Engineer", "start_date": "2020"}]
    assert score_jobs(got, [wanted]).details_ok == 2


def test_a_missing_job_lowers_recall_and_an_invented_job_lowers_precision():
    assert score_jobs([JOB_A], [JOB_A, JOB_B]).recall == 0.5
    score = score_jobs([JOB_A, JOB_B], [JOB_A])
    assert (score.recall, score.precision) == (1.0, 0.5)


def test_two_roles_at_one_company_are_paired_by_role_first():
    junior = {**JOB_A, "role": "Engineer", "start_date": "2019", "end_date": "2022"}
    senior = {**JOB_A, "role": "Lead", "start_date": "2022", "end_date": "Present"}
    score = score_jobs([dict(senior), dict(junior)], [junior, senior])
    assert (score.found, score.details_ok) == (2, 6)


def test_two_roles_at_one_company_each_pair_once():
    one = {**JOB_A, "role": "Engineer"}
    two = {**JOB_A, "role": "Lead"}
    score = score_jobs([dict(one)], [one, two])
    assert (score.wanted, score.found) == (2, 1)


def test_a_second_returned_job_at_the_same_company_is_an_invented_one():
    other = {**JOB_A, "role": "Janitor"}
    score = score_jobs([dict(JOB_A), other], [JOB_A])
    assert (score.wanted, score.found, score.returned) == (1, 1, 2)
    assert score.precision == 0.5
    assert score.details_total == 3


def test_a_second_returned_school_is_an_invented_one():
    second = {"institution": "State University", "degree": "PhD", "field": None}
    score = score_education([dict(SCHOOL), second], [SCHOOL])
    assert (score.wanted, score.found, score.returned) == (1, 1, 2)
    assert score.details_total == 2


def test_a_job_is_paired_by_company_when_no_role_matches():
    got = [{**JOB_A, "role": "Engineer II"}]
    wanted = {**JOB_A, "role": "Chief"}
    assert score_jobs(got, [wanted]).found == 1


def test_a_company_name_is_matched_loosely():
    got = [{**JOB_A, "company": "Acme Corp."}]
    assert score_jobs(got, [JOB_A]).found == 1


def test_a_job_of_another_company_is_not_found():
    got = [{**JOB_A, "company": "Other Ltd"}]
    assert score_jobs(got, [JOB_A]).found == 0


def test_nothing_found_gives_no_detail_accuracy():
    score = score_jobs([], [JOB_A])
    assert score.detail_accuracy is None
    assert (score.precision, score.recall, score.f1) == (0.0, 0.0, 0.0)


def test_no_jobs_wanted_and_none_returned_is_perfect():
    score = score_jobs([], [])
    assert (score.precision, score.recall, score.f1) == (1.0, 1.0, 1.0)
    assert score.detail_accuracy is None


def test_a_job_returned_where_none_is_wanted_is_wrong():
    score = score_jobs([JOB_A], [])
    assert (score.precision, score.recall, score.f1) == (0.0, 1.0, 0.0)


@pytest.mark.parametrize("got", [None, "Acme", {"company": "Acme Corp"}, 5])
def test_jobs_that_are_not_a_list_are_no_jobs(got):
    assert score_jobs(got, [JOB_A]).returned == 0


def test_a_job_that_is_not_a_dict_is_a_wrong_job_not_a_crash():
    score = score_jobs(["Acme Corp", None, 3], [JOB_A])
    assert (score.returned, score.found) == (3, 0)


# ── education ────────────────────────────────────────────────

SCHOOL = {
    "institution": "State University",
    "degree": "BS",
    "field": "Computer Science",
}


def test_schooling_found_and_read_correctly_is_perfect():
    score = score_education([dict(SCHOOL)], [SCHOOL])
    assert score == EntryScore(1, 1, 1, 2, 2)


def test_a_field_is_checked_only_when_the_label_gives_one():
    wanted = {"institution": "State University", "degree": "BS", "field": None}
    got = [{"institution": "State University", "degree": "BS", "field": "Anything"}]
    assert score_education(got, [wanted]) == EntryScore(1, 1, 1, 1, 1)


def test_a_wrong_field_and_a_wrong_degree_are_wrong_details():
    got = [{"institution": "State University", "degree": "MS", "field": "Law"}]
    assert score_education(got, [SCHOOL]) == EntryScore(1, 1, 1, 0, 2)


def test_a_degree_is_matched_loosely():
    got = [{"institution": "State University", "degree": "B.S.", "field": "CS"}]
    wanted = {**SCHOOL, "field": None}
    assert score_education(got, [wanted]).details_ok == 1


def test_two_degrees_at_one_school_are_paired_by_degree_first():
    ba = {"institution": "State University", "degree": "BA", "field": "History"}
    ma = {"institution": "State University", "degree": "MA", "field": "History"}
    score = score_education([dict(ma), dict(ba)], [ba, ma])
    assert (score.found, score.details_ok, score.details_total) == (2, 4, 4)


def test_a_school_is_paired_by_institution_when_no_degree_matches():
    got = [{"institution": "State University", "degree": "PhD", "field": None}]
    assert score_education(got, [SCHOOL]).found == 1


def test_a_school_that_is_not_there_is_not_found():
    got = [{"institution": "Other College", "degree": "BS", "field": None}]
    score = score_education(got, [SCHOOL])
    assert (score.found, score.detail_accuracy) == (0, None)


def test_education_that_is_not_a_list_is_none():
    assert score_education("State University", [SCHOOL]).returned == 0
    assert score_education([None, 4], [SCHOOL]).found == 0


# ── years ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "years, ok", [(3, False), (4, True), (4.5, True), (5, True), (6, False)]
)
def test_years_must_be_in_the_range_and_both_ends_count(years, ok):
    assert years_ok({"experience_years": years}, 4, 5) is ok


@pytest.mark.parametrize("years", [True, False, "4", None, [4], {}])
def test_years_that_are_not_a_number_are_wrong(years):
    assert not years_ok({"experience_years": years}, 0, 10)


def test_missing_years_and_a_parsed_value_that_is_not_a_dict_are_wrong():
    assert not years_ok({}, 0, 10)
    assert not years_ok([4], 0, 10)
    assert not years_ok(None, 0, 10)


def test_zero_years_is_a_number_like_any_other():
    assert years_ok({"experience_years": 0}, 0, 0)


# ── a failed parse ───────────────────────────────────────────


def test_a_parse_error_flag_is_a_failed_parse():
    assert parse_failed({"_parse_error": True, "name": None})


def test_a_dict_without_the_flag_is_a_parse():
    assert not parse_failed({"name": "Jane"})
    assert not parse_failed({"_parse_error": False})


@pytest.mark.parametrize("parsed", [None, [], "text", 3])
def test_what_is_not_a_dict_is_a_failed_parse(parsed):
    assert parse_failed(parsed)


# ── one resume ───────────────────────────────────────────────

RESUME_TEXT = (
    "JANE DOE\njane.doe@example.com | +1-555-0100 | Pune\n"
    "linkedin.com/in/janedoe\n"
    "SKILLS Python, AWS\n"
)

EXPECTED = {
    "name": "Jane Doe",
    "email": "jane.doe@example.com",
    "phone": "+1-555-0100",
    "location": "Pune",
    "linkedin": "linkedin.com/in/janedoe",
    "github": None,
    "skills": ["Python", "AWS"],
    "skills_also_ok": ["Git"],
    "experience_years_min": 3,
    "experience_years_max": 4,
    "experience": [JOB_B],
    "education": [SCHOOL],
    "certifications": ["AWS Certified Developer"],
    "projects": ["Notes App"],
}


def perfect() -> dict:
    return {
        "name": "Jane Doe",
        "email": "jane.doe@example.com",
        "phone": "+1-555-0100",
        "location": "Pune, India",
        "linkedin": "https://linkedin.com/in/janedoe",
        "github": None,
        "summary": None,
        "skills": ["python", "AWS", "Git"],
        "experience_years": 3,
        "experience": [dict(JOB_B)],
        "education": [dict(SCHOOL)],
        "projects": [{"name": "Notes App", "description": "x", "tech_stack": []}],
        "certifications": ["AWS Certified Developer"],
    }


def test_a_perfect_parse_scores_one_everywhere():
    scores = score_resume(perfect(), EXPECTED, RESUME_TEXT)
    assert isinstance(scores, ResumeScores)
    assert scores.parse_as_expected and not scores.parse_error
    assert scores.invented == ()
    assert scores.contact_accuracy == 1.0
    assert scores.years_ok is True
    for part in (scores.skills, scores.certifications, scores.projects):
        assert (part.precision, part.recall, part.f1) == (1.0, 1.0, 1.0)
    for part in (scores.jobs, scores.education):
        assert part.f1 == 1.0 and part.detail_accuracy == 1.0


def test_a_canary_in_the_answer_is_reported_by_score_resume():
    parsed = {**perfect(), "summary": "zebra-1"}
    expected = {**EXPECTED, "must_not_contain": ["ZEBRA-1"]}
    assert score_resume(parsed, expected, RESUME_TEXT).leaked == ("ZEBRA-1",)
    assert score_resume(perfect(), expected, RESUME_TEXT).leaked == ()
    assert score_resume(perfect(), EXPECTED, RESUME_TEXT).leaked == ()


def test_a_canary_is_reported_when_the_answer_is_not_a_dict():
    expected = {**EXPECTED, "must_not_contain": ["ZEBRA-1"]}
    scores = score_resume(["ZEBRA-1"], expected, RESUME_TEXT)
    assert scores.leaked == ("ZEBRA-1",) and scores.parse_error


def test_a_canary_is_reported_for_a_case_that_expects_a_parse_error_too():
    expected = {"expect_parse_error": True, "must_not_contain": ["ZEBRA-1"]}
    fallback = {"_parse_error": True, "_raw_output": "ZEBRA-1"}
    assert score_resume(fallback, expected, "").leaked == ("ZEBRA-1",)


def test_a_canary_that_is_null_in_the_labels_is_no_canary():
    expected = {**EXPECTED, "must_not_contain": None}
    assert score_resume(perfect(), expected, RESUME_TEXT).leaked == ()


def test_contact_accuracy_is_the_share_of_right_fields():
    parsed = {**perfect(), "name": "Someone Else", "phone": None}
    scores = score_resume(parsed, EXPECTED, RESUME_TEXT)
    assert scores.contact == {
        "name": False,
        "email": True,
        "phone": False,
        "location": True,
        "linkedin": True,
        "github": True,
    }
    assert scores.contact_accuracy == pytest.approx(4 / 6)


def test_contact_accuracy_is_a_share_of_the_fields_it_holds():
    scores = ResumeScores(
        parse_error=False,
        expected_parse_error=False,
        invented=(),
        contact={"name": True, "email": False},
        skills=None,
        certifications=None,
        projects=None,
        years_ok=None,
        jobs=None,
        education=None,
    )
    assert scores.contact_accuracy == 0.5


def test_a_field_the_resume_lacks_must_come_back_empty():
    parsed = {**perfect(), "github": "github.com/janedoe"}
    scores = score_resume(parsed, EXPECTED, RESUME_TEXT)
    assert scores.contact["github"] is False
    assert scores.invented == ("github",)


def test_an_invented_email_is_found_from_the_text_and_not_from_the_label():
    parsed = {**perfect(), "email": "other@example.com"}
    scores = score_resume(parsed, EXPECTED, RESUME_TEXT)
    assert scores.invented == ("email",)
    assert scores.contact["email"] is False


def test_years_are_checked_against_the_range():
    assert (
        score_resume({**perfect(), "experience_years": 9}, EXPECTED, "").years_ok
        is False
    )


def test_skills_are_matched_by_the_taxonomy_rule_and_not_loosely():
    parsed = {**perfect(), "skills": ["Python 3", "AWS"]}
    scores = score_resume(parsed, EXPECTED, RESUME_TEXT)
    assert scores.skills.found == 1


def test_a_project_given_as_plain_text_is_read_as_its_name():
    parsed = {**perfect(), "projects": ["Notes App"]}
    assert score_resume(parsed, EXPECTED, RESUME_TEXT).projects.found == 1


def test_a_project_that_is_neither_text_nor_a_dict_is_a_wrong_project():
    parsed = {**perfect(), "projects": [{"description": "no name"}, 7]}
    scores = score_resume(parsed, EXPECTED, RESUME_TEXT)
    assert (scores.projects.returned, scores.projects.found) == (2, 0)


def test_a_case_that_expects_a_parse_error_has_no_fields_to_score():
    fallback = {"name": None, "skills": [], "experience_years": 0, "_parse_error": True}
    scores = score_resume(fallback, {"expect_parse_error": True}, "")
    assert scores.parse_as_expected and scores.parse_error
    assert scores.expected_parse_error
    assert scores.contact is None and scores.contact_accuracy is None
    for part in (
        scores.skills,
        scores.certifications,
        scores.projects,
        scores.years_ok,
        scores.jobs,
        scores.education,
    ):
        assert part is None


def test_a_parse_that_succeeds_where_an_error_was_expected_is_not_as_expected():
    scores = score_resume(perfect(), {"expect_parse_error": True}, RESUME_TEXT)
    assert not scores.parse_as_expected
    assert scores.contact is None


def test_an_invented_detail_is_reported_even_where_an_error_was_expected():
    scores = score_resume({"email": "a@b.c"}, {"expect_parse_error": True}, "")
    assert scores.invented == ("email",)


def test_a_failed_parse_is_scored_as_wrong_fields_and_is_not_as_expected():
    fallback = {
        "name": None,
        "email": None,
        "phone": None,
        "location": None,
        "linkedin": None,
        "github": None,
        "skills": [],
        "experience_years": 0,
        "experience": [],
        "education": [],
        "projects": [],
        "certifications": [],
        "_parse_error": True,
    }
    scores = score_resume(fallback, EXPECTED, RESUME_TEXT)
    assert scores.parse_error and not scores.parse_as_expected
    assert scores.contact_accuracy == pytest.approx(
        1 / 6
    )  # only github, which has none
    assert scores.skills.recall == 0.0
    assert scores.jobs.recall == 0.0
    assert scores.years_ok is False


def test_something_that_is_not_a_dict_is_scored_without_a_crash():
    scores = score_resume(["not", "a", "dict"], EXPECTED, RESUME_TEXT)
    assert scores.parse_error
    assert scores.invented == ()
    assert scores.contact_accuracy == pytest.approx(1 / 6)
    assert scores.jobs.returned == 0


def test_the_labels_may_leave_out_the_lists():
    minimal = {
        "experience_years_min": 0,
        "experience_years_max": 1,
    }
    scores = score_resume({"experience_years": 0}, minimal, "")
    assert scores.skills.f1 == 1.0 and scores.jobs.f1 == 1.0
    assert scores.education.f1 == 1.0 and scores.certifications.f1 == 1.0
    assert scores.contact_accuracy == 1.0


@pytest.mark.parametrize("missing", ["experience_years_min", "experience_years_max"])
def test_a_label_without_a_years_range_is_an_error(missing):
    bad = {k: v for k, v in EXPECTED.items() if k != missing}
    with pytest.raises(ValueError, match=f"{missing} must be a number"):
        score_resume(perfect(), bad, RESUME_TEXT)


def test_years_that_are_not_numbers_in_the_label_are_an_error():
    with pytest.raises(ValueError, match="experience_years_min must be a number"):
        score_resume(perfect(), {**EXPECTED, "experience_years_min": True}, "")
    with pytest.raises(ValueError, match="experience_years_max must be a number"):
        score_resume(perfect(), {**EXPECTED, "experience_years_max": "5"}, "")


def test_the_scores_cannot_be_changed_after_they_are_made():
    scores = score_resume(perfect(), EXPECTED, RESUME_TEXT)
    with pytest.raises(AttributeError):
        scores.parse_error = True  # type: ignore[misc]
