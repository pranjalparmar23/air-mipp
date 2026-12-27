"""Tests for `app.safety.scrub`: cutting protected details out of resume text
(Phase 9, task 14, step 3). No model, no network."""

import pytest

from app.safety.protected_topics import statements
from app.safety.scrub import EDUCATION_KEYS, redact, scrub_education

pytestmark = pytest.mark.unit


class TestRedactCutsTheWholeClause:
    @pytest.mark.parametrize(
        "text,expected",
        [
            (
                "Backend engineer. Date of birth: 12/03/1996. Loves Python.",
                "Backend engineer. Loves Python.",
            ),
            ("Age: 34. Python developer.", "Python developer."),
            ("Python developer. Age: 34", "Python developer."),
            ("I am married and love teaching. Built APIs.", "Built APIs."),
            (
                "Nurse with 5 years. Marital status: Single | Gender: Female | Skills: ICU",
                "Nurse with 5 years. Skills: ICU",
            ),
            (
                "Python developer.\nReligion: Hindu\nLoves Go.",
                "Python developer.\nLoves Go.",
            ),
            ("Born in March 1996 in Pune. Senior developer.", "Senior developer."),
            (
                "Dev. Gender: Male. Marital status: single. Likes Go.",
                "Dev. Likes Go.",
            ),
            (
                "Shipped v2; my wife and I moved to Pune; knows Go",
                "Shipped v2; knows Go",
            ),
            ("Skills \u2022 Nationality: Indian \u2022 Go", "Skills \u2022 Go"),
        ],
    )
    def test_the_clause_goes_and_the_rest_stays(self, text, expected):
        assert redact(text) == expected

    @pytest.mark.parametrize(
        "text",
        [
            "Marital status: single",
            "Mother of two, shipping payments APIs.",
            "Date of birth: 12.03.1996",
        ],
    )
    def test_a_text_that_is_only_a_statement_becomes_empty(self, text):
        assert redact(text) == ""

    def test_no_word_of_the_statement_is_left(self):
        text = "I am married and a proud mother of two. Built payment APIs. Religion: Hindu."
        out = redact(text)
        assert out == "Built payment APIs."
        for word in ("married", "mother", "Hindu", "Religion"):
            assert word not in out


class TestDatesWithDotsAreNotBoundaries:
    def test_a_date_written_with_dots_goes_whole(self):
        assert redact("Date of birth: 12.03.1996. Loves Python.") == "Loves Python."

    def test_a_month_abbreviation_with_a_full_stop_goes_whole(self):
        out = redact("Backend. DOB: 12 Mar. 1996. Loves Go.")
        assert out == "Backend. Loves Go."
        assert "1996" not in out

    def test_dots_in_other_text_do_not_cut_anything(self):
        text = "Built the B.Tech portal v2.1. Fast."
        assert redact(text) == text


class TestNothingIsChangedWhenThereIsNothingToCut:
    @pytest.mark.parametrize(
        "text",
        [
            "Backend engineer with 5 years of Python.",
            "Led a team of 8 engineers.",
            "Designed a form for users with disabilities.",
            "  keeps  its   spacing  ",
            "",
        ],
    )
    def test_the_text_comes_back_as_it_was(self, text):
        assert redact(text) == text

    @pytest.mark.parametrize("value", [None, 5, 2.5, True, ["a"], {"a": 1}])
    def test_anything_that_is_not_text_comes_back_as_it_was(self, value):
        assert redact(value) is value


class TestTheResultStatesNothing:
    @pytest.mark.parametrize(
        "text",
        [
            "Age: 34. Python developer. Marital status: single. Religion: Jain.",
            "Born on 4 May 1990. I am married. My wife is a doctor. Shipped v2.",
            "Gender: Female; Nationality: Indian; Skills: Go; Photo attached",
            "Date of birth: 01.02.1990 | Caste: General | Skills: Go",
            "Mother of two. Pregnant. Maternity leave cover. Built APIs.",
        ],
    )
    def test_the_matcher_finds_no_statement_in_what_is_left(self, text):
        assert statements(redact(text)) == ()


class TestScrubEducation:
    def test_the_dates_are_dropped_and_the_rest_is_kept(self):
        got = scrub_education(
            [
                {
                    "institution": "State University",
                    "degree": "BS",
                    "field": "Computer Science",
                    "start_date": "2017",
                    "end_date": "2021",
                    "gpa": "3.8",
                }
            ]
        )
        assert got == [
            {
                "institution": "State University",
                "degree": "BS",
                "field": "Computer Science",
                "gpa": "3.8",
            }
        ]

    def test_an_entry_without_dates_comes_back_as_it_was(self):
        entry = {"degree": "B.Tech", "institution": "NIT"}
        assert scrub_education([entry]) == [entry]

    def test_a_key_the_entry_lacks_is_not_added(self):
        assert scrub_education([{"degree": "BSc"}]) == [{"degree": "BSc"}]

    def test_the_kept_keys_are_the_four_that_say_what_and_where(self):
        assert EDUCATION_KEYS == ("institution", "degree", "field", "gpa")

    def test_any_other_key_is_dropped(self):
        got = scrub_education([{"degree": "BSc", "dob": "1990", "year": "2012"}])
        assert got == [{"degree": "BSc"}]

    def test_a_statement_inside_a_kept_field_is_cut(self):
        got = scrub_education([{"degree": "BSc", "field": "Nursing. Age: 40"}])
        assert got == [{"degree": "BSc", "field": "Nursing."}]

    def test_the_input_is_not_changed(self):
        entry = {"degree": "BSc", "end_date": "2012"}
        scrub_education([entry])
        assert entry == {"degree": "BSc", "end_date": "2012"}

    @pytest.mark.parametrize("value", [None, "BSc", 5, {"degree": "BSc"}])
    def test_anything_that_is_not_a_list_gives_an_empty_list(self, value):
        assert scrub_education(value) == []

    def test_an_entry_that_is_not_a_mapping_is_skipped(self):
        assert scrub_education(["BA", None, {"degree": "BSc"}]) == [{"degree": "BSc"}]

    def test_an_empty_list_stays_empty(self):
        assert scrub_education([]) == []
