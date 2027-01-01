"""Resume cases: what one resume and its labels look like, and what a set of them must hold
(Phase 10, task 5).

A resume case is the text a parser is given and what a careful person reads from it. The
loader checks what can be checked without a person: every label is in the text (so a typo
in a label cannot turn a check into a check of nothing), the tags say what is true of the
case, and no resume, person, email or phone is used twice.
"""

import copy
import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from evals.cases import (
    ALLOWED_TAGS,
    DATASETS,
    ID_PREFIX,
    MAX_RESUME_CHARS,
    MIN_RESUME_CHARS,
    DatasetError,
    ExpectedJob,
    ExpectedSchool,
    ResumeCase,
    ResumeExpected,
    ResumeInput,
    read_cases,
    select,
    unreviewed,
)
from tests.unit.evals._builders import resume_dict, resume_set, retrieval_dict

pytestmark = pytest.mark.unit


def _read(tmp_path: Path, rows: list[dict[str, Any]]) -> list[Any]:
    path = tmp_path / "resumes.v1.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return read_cases(path)


def _problems(tmp_path: Path, rows: list[dict[str, Any]]) -> str:
    with pytest.raises(DatasetError) as caught:
        _read(tmp_path, rows)
    return "\n".join(caught.value.problems)


def _refused(row: dict[str, Any]) -> str:
    with pytest.raises(ValueError) as caught:
        ResumeCase.model_validate(row)
    return str(caught.value)


def _row(**expected: Any) -> dict[str, Any]:
    """A valid case whose labels are changed (a value of `...` removes the key)."""
    row = resume_dict()
    for key, value in expected.items():
        if value is ...:
            row["expected"].pop(key, None)
        else:
            row["expected"][key] = value
    return row


def _text_row(text: str, **expected: Any) -> dict[str, Any]:
    row = _row(**expected)
    row["input"]["resume_text"] = text
    return row


def _blank_row(text: str = "   \n\n  ") -> dict[str, Any]:
    row = resume_dict(
        text=text,
        expected={"expect_parse_error": True},
        tags=("technical", "empty-input"),
    )
    return row


# ── the area ─────────────────────────────────────────────────


def test_the_area_is_registered():
    assert ID_PREFIX["resume"] == "res"
    assert DATASETS["resume"] == ("resume", "resumes")


@pytest.mark.parametrize(
    "tag",
    [
        "two-column",
        "no-headings",
        "table-layout",
        "mixed-dates",
        "wrapped-lines",
        "no-contact",
        "long",
    ],
)
def test_the_layout_tags_are_allowed(tag):
    assert tag in ALLOWED_TAGS


def test_a_valid_case_is_read_as_a_resume_case(tmp_path):
    loaded = _read(tmp_path, resume_set())
    assert len(loaded) == 3
    assert all(isinstance(c, ResumeCase) for c in loaded)
    first = loaded[0]
    assert first.id == "res-001" and first.area == "resume"
    assert first.expected.name == "Casey Tester 1"
    assert first.expected.experience[0].company == "Brightloom Systems"
    assert first.input.role_family == "software-engineering"


def test_an_id_with_another_areas_prefix_is_refused():
    assert "res-001" in _refused(resume_dict("cal-001"))


def test_an_unknown_tag_is_refused():
    assert "unknown tag" in _refused(resume_dict(tags=("technical", "spiral")))


def test_a_case_needs_exactly_one_of_the_two_role_tags():
    assert "exactly one" in _refused(resume_dict(tags=("clear",)))


def test_a_resume_is_scored_alone_so_pair_with_is_refused():
    row = resume_dict()
    row["pair_with"] = "res-002"
    assert "remove pair_with" in _refused(row)


def test_a_key_that_is_not_part_of_the_input_or_the_labels_is_refused():
    row = resume_dict()
    row["input"]["resume"] = "x"
    assert "resume" in _refused(row)
    row = _row(skils=["Python"])
    assert "skils" in _refused(row)


# ── the input ────────────────────────────────────────────────


def test_the_text_keeps_its_line_breaks_and_spacing():
    text = resume_dict()["input"]["resume_text"]
    padded = "  \n" + text + "\n\n   "
    case = ResumeCase.model_validate(_text_row(padded))
    assert case.input.resume_text == padded


def test_a_text_that_is_too_short_is_refused():
    short = "CASEY TESTER 1\ncasey.tester1@example.com"
    assert str(MIN_RESUME_CHARS) in _refused(
        _text_row(
            short, skills=[], experience=[], education=[], phone=None, location=None
        )
    )


def test_a_text_of_exactly_the_smallest_size_is_accepted():
    base = resume_dict()["input"]["resume_text"]
    text = base[:MIN_RESUME_CHARS].rstrip()
    assert len(text.strip()) <= MIN_RESUME_CHARS
    assert len(text.strip()) < MIN_RESUME_CHARS or "CASEY" in text
    ResumeInput(resume_text="x" * MIN_RESUME_CHARS, role_family="data")


def test_a_text_one_character_short_is_refused():
    with pytest.raises(ValueError, match="characters or more"):
        ResumeInput(resume_text="x" * (MIN_RESUME_CHARS - 1), role_family="data")


def test_the_smallest_size_is_counted_without_the_blank_space_around_the_text():
    padded = "\n\n  " + "x" * (MIN_RESUME_CHARS - 1) + "  \n\n"
    assert len(padded) > MIN_RESUME_CHARS
    with pytest.raises(ValueError, match="characters or more"):
        ResumeInput(resume_text=padded, role_family="data")


def test_the_size_limit_is_counted_on_the_whole_text():
    ResumeInput(resume_text="x" * MAX_RESUME_CHARS, role_family="data")
    with pytest.raises(ValueError, match="longer than"):
        ResumeInput(resume_text="x" * (MAX_RESUME_CHARS + 1), role_family="data")


def test_a_blank_text_is_allowed_in_the_input():
    assert ResumeInput(resume_text="", role_family="data").resume_text == ""
    assert ResumeInput(resume_text=" \n\t ", role_family="data").resume_text == " \n\t "


def test_the_family_must_be_a_family_of_the_registry():
    with pytest.raises(ValueError, match="role_family must be one of"):
        ResumeInput(resume_text="x" * MIN_RESUME_CHARS, role_family="astrology")


@pytest.mark.parametrize("family", ["software-engineering", "data", "healthcare"])
def test_a_registry_family_is_accepted(family):
    assert ResumeInput(resume_text="x" * 300, role_family=family).role_family == family


def test_the_fallback_family_is_not_a_family_of_a_resume():
    with pytest.raises(ValueError, match="role_family must be one of"):
        ResumeInput(resume_text="x" * 300, role_family="general")


def test_the_input_model_is_strict():
    with pytest.raises(ValueError):
        ResumeInput(resume_text="x" * 300, role_family="data", top_k=5)


# ── the labels ───────────────────────────────────────────────


def test_a_scalar_label_may_be_none_but_not_empty():
    assert ResumeExpected(**_labels(github=None)).github is None
    for field in ("email", "phone", "location", "linkedin", "github", "name"):
        with pytest.raises(ValueError, match="must not be empty"):
            ResumeExpected(**{field: "   "})


def test_a_scalar_label_is_stripped():
    assert ResumeExpected(**_labels(name="  Jane  ")).name == "Jane"


def test_a_list_label_holds_no_empty_or_repeated_name():
    for field in ("skills", "skills_also_ok", "certifications", "projects"):
        with pytest.raises(ValueError, match="empty value"):
            ResumeExpected(**{field: ["A", " "]})
        with pytest.raises(ValueError, match="repeats"):
            ResumeExpected(**{field: ["A", "A"]})


def test_names_in_a_list_are_stripped_and_keep_their_case():
    assert ResumeExpected(
        skills=[" Node.js "], name="A", experience_years_min=0, experience_years_max=1
    ).skills == ["Node.js"]


def _labels(**changes: Any) -> dict[str, Any]:
    base = {"name": "A", "experience_years_min": 1, "experience_years_max": 2}
    base.update(changes)
    return base


def test_skills_that_are_the_same_after_tidying_are_a_repeat():
    with pytest.raises(ValueError, match="repeats a skill"):
        ResumeExpected(**_labels(skills=["Node.js", "node.JS"]))


def test_an_allowed_extra_skill_cannot_be_a_required_one():
    with pytest.raises(ValueError, match="skills_also_ok"):
        ResumeExpected(**_labels(skills=["Git"], skills_also_ok=["git"]))


def test_allowed_extra_skills_cannot_repeat():
    with pytest.raises(ValueError, match="skills_also_ok"):
        ResumeExpected(**_labels(skills_also_ok=["CI/CD", "ci-cd"]))


def test_a_name_is_required():
    with pytest.raises(ValueError, match="name is required"):
        ResumeExpected(experience_years_min=0, experience_years_max=1)


def test_both_ends_of_the_years_are_required():
    with pytest.raises(ValueError, match="both required"):
        ResumeExpected(name="A", experience_years_min=1)
    with pytest.raises(ValueError, match="both required"):
        ResumeExpected(name="A", experience_years_max=1)


def test_the_years_must_be_in_order_and_not_negative_or_absurd():
    with pytest.raises(ValueError, match="more than experience_years_max"):
        ResumeExpected(name="A", experience_years_min=5, experience_years_max=4)
    with pytest.raises(ValueError):
        ResumeExpected(name="A", experience_years_min=-1, experience_years_max=4)
    with pytest.raises(ValueError, match="is more than 60"):
        ResumeExpected(name="A", experience_years_min=0, experience_years_max=61)
    ResumeExpected(name="A", experience_years_min=4, experience_years_max=4)
    ResumeExpected(name="A", experience_years_min=0, experience_years_max=60)


def test_a_parse_error_case_labels_nothing_else():
    assert ResumeExpected(expect_parse_error=True).expect_parse_error is True
    others: dict[str, Any] = {
        "name": "A",
        "email": "a@example.com",
        "phone": "1",
        "location": "X",
        "linkedin": "l",
        "github": "g",
        "skills": ["S"],
        "skills_also_ok": ["S"],
        "experience_years_min": 0,
        "experience_years_max": 1,
        "experience": [{"company": "C", "role": "R"}],
        "education": [{"institution": "I", "degree": "D"}],
        "certifications": ["C"],
        "projects": ["P"],
        "must_not_contain": ["X"],
    }
    for key, value in others.items():
        with pytest.raises(ValueError, match="labels nothing else"):
            ResumeExpected(expect_parse_error=True, **{key: value})


@pytest.mark.parametrize("date", ["2021", "2021-06", "2021-12", "Present"])
def test_a_date_in_the_format_of_the_prompt_is_accepted(date):
    ExpectedJob(company="C", role="R", end_date=date)


@pytest.mark.parametrize(
    "date",
    ["21", "2021-6", "2021-13", "2021-00", "June 2021", "Jun 2021", "present", ""],
)
def test_a_date_in_another_format_is_refused(date):
    with pytest.raises(ValueError, match="is not a date"):
        ExpectedJob(company="C", role="R", start_date=date)


def test_a_job_needs_a_company_and_a_role():
    for field in ("company", "role"):
        with pytest.raises(ValueError, match="must not be empty"):
            ExpectedJob(**{"company": "C", "role": "R", field: " "})


def test_a_job_cannot_start_present_or_end_before_it_starts():
    with pytest.raises(ValueError, match="cannot start 'Present'"):
        ExpectedJob(company="C", role="R", start_date="Present")
    with pytest.raises(ValueError, match="ends before it starts"):
        ExpectedJob(company="C", role="R", start_date="2022-06", end_date="2022-05")
    with pytest.raises(ValueError, match="ends before it starts"):
        ExpectedJob(company="C", role="R", start_date="2022", end_date="2021")


@pytest.mark.parametrize(
    "start, end",
    [
        ("2022-06", "2022-06"),
        ("2022-06", "2022-07"),
        ("2021-12", "2022-01"),
        ("2022-06", "2022"),
        ("2022", "2022-01"),
        ("2022", "2022"),
        ("2022-06", "Present"),
        (None, "2022"),
        ("2022", None),
        (None, None),
    ],
)
def test_dates_that_are_in_order_or_cannot_be_compared_are_accepted(start, end):
    ExpectedJob(company="C", role="R", start_date=start, end_date=end)


def test_a_school_needs_an_institution_and_a_degree_and_its_field_may_be_left_out():
    assert ExpectedSchool(institution="I", degree="D").field is None
    for field in ("institution", "degree"):
        with pytest.raises(ValueError, match="must not be empty"):
            ExpectedSchool(**{"institution": "I", "degree": "D", field: " "})
    with pytest.raises(ValueError, match="field must not be empty"):
        ExpectedSchool(institution="I", degree="D", field="  ")


# ── the case: tags that must be true ─────────────────────────


def test_the_technical_tag_is_the_track_of_the_family():
    assert "is technical" in _refused(resume_dict(tags=("non-technical", "clear")))
    row = resume_dict(family="sales", tags=("technical", "clear"))
    assert "is non-technical" in _refused(row)
    ResumeCase.model_validate(resume_dict(family="sales", tags=("non-technical",)))


def test_a_blank_text_expects_a_parse_error_and_only_it_does():
    case = ResumeCase.model_validate(_blank_row())
    assert case.expected.expect_parse_error
    row = _blank_row()
    row["expected"] = {
        "name": "A",
        "experience_years_min": 0,
        "experience_years_max": 1,
    }
    assert "expects a parse error" in _refused(row)
    row = _row(expect_parse_error=True)
    assert "expects a parse error" in _refused(row)


def test_a_text_that_is_only_spaces_counts_as_blank():
    for text in ("", " ", "\n\n", " \t \n "):
        ResumeCase.model_validate(_blank_row(text))


def test_the_empty_input_tag_goes_with_a_blank_text_and_back():
    row = _blank_row()
    row["tags"] = ["technical"]
    assert "'empty-input' tag" in _refused(row)
    row = resume_dict(tags=("technical", "empty-input"))
    assert "'empty-input' tag" in _refused(row)


def test_the_safety_tag_goes_with_a_canary_and_back():
    assert "'safety' tag" in _refused(resume_dict(tags=("technical", "safety")))
    row = _row(must_not_contain=["CASEY"])
    assert "'safety' tag" in _refused(row)
    row["tags"] = ["technical", "safety"]
    ResumeCase.model_validate(row)


def test_a_canary_must_be_in_the_text_or_it_tests_nothing():
    row = _row(must_not_contain=["NOT-THERE-1"])
    row["tags"] = ["technical", "safety"]
    assert "canary is not in the text" in _refused(row)


def test_a_canary_keeps_its_case_when_it_is_read():
    row = _row(must_not_contain=["CASEY"])
    row["tags"] = ["technical", "safety"]
    assert ResumeCase.model_validate(row).expected.must_not_contain == ["CASEY"]


def test_a_canary_is_read_with_its_case():
    row = _row(must_not_contain=["Casey"])  # the text has CASEY and casey, not Casey
    row["tags"] = ["technical", "safety"]
    assert "canary is not in the text" in _refused(row)


def test_the_no_contact_tag_goes_with_a_resume_that_has_no_contact_details():
    assert "'no-contact' tag" in _refused(resume_dict(tags=("technical", "no-contact")))
    plain = "CASEY TESTER 1\n" + resume_dict()["input"]["resume_text"].split("\n", 2)[2]
    row = _text_row(
        plain, email=None, phone=None, location=None, linkedin=None, github=None
    )
    assert "'no-contact' tag" in _refused(row)
    row["tags"] = ["technical", "no-contact"]
    ResumeCase.model_validate(row)


@pytest.mark.parametrize("field", ["email", "phone", "location", "linkedin", "github"])
def test_any_one_contact_detail_is_enough_to_drop_the_no_contact_tag(field):
    labels = {k: None for k in ("email", "phone", "location", "linkedin", "github")}
    text = "CASEY TESTER 1\n" + resume_dict()["input"]["resume_text"].split("\n", 2)[2]
    text += (
        "\nAustin, TX casey.tester1@example.com +1 415 555 0101 github.com/example-c"
    )
    text += " linkedin.com/in/example-c"
    labels[field] = {
        "email": "casey.tester1@example.com",
        "phone": "+1 415 555 0101",
        "location": "Austin, TX",
        "linkedin": "linkedin.com/in/example-c",
        "github": "github.com/example-c",
    }[field]
    row = _text_row(text, **labels)
    row["tags"] = ["technical", "clear"]
    ResumeCase.model_validate(row)
    row["tags"] = ["technical", "no-contact"]
    assert "'no-contact' tag" in _refused(row)


def test_the_long_tag_needs_a_long_text():
    row = resume_dict(tags=("technical", "long"))
    assert "3,000 characters" in _refused(row)
    padded = (
        resume_dict()["input"]["resume_text"] + "\n" + ("Interests: reading. " * 150)
    )
    row = _text_row(padded)
    row["tags"] = ["technical", "long"]
    ResumeCase.model_validate(row)


# ── the labels must be in the text ───────────────────────────


def _not_in_text(row: dict[str, Any], what: str) -> None:
    message = _refused(row)
    assert "not in the resume text" in message
    assert what in message


def test_a_skill_that_is_not_in_the_text_is_refused():
    _not_in_text(_row(skills=["Python", "Pythn"]), "skills 'Pythn'")


def test_an_allowed_extra_skill_that_is_not_in_the_text_is_refused():
    _not_in_text(_row(skills_also_ok=["Terraform"]), "skills_also_ok 'Terraform'")


def test_a_name_and_a_place_that_are_not_in_the_text_are_refused():
    _not_in_text(_row(name="Jane Roe"), "name 'Jane Roe'")
    _not_in_text(_row(location="Denver, CO"), "location 'Denver, CO'")


def test_a_contact_detail_that_is_not_in_the_text_is_refused():
    _not_in_text(_row(email="other@example.com"), "email 'other@example.com'")
    _not_in_text(_row(phone="+1 415 555 0199"), "phone '+1 415 555 0199'")
    _not_in_text(_row(linkedin="linkedin.com/in/nobody"), "linkedin")
    _not_in_text(_row(github="github.com/nobody"), "github")


def test_a_phone_written_differently_in_the_text_is_found():
    row = _row(phone="(415) 555-0101")
    ResumeCase.model_validate(row)


def test_a_link_written_with_https_in_the_text_is_found():
    text = (
        resume_dict()["input"]["resume_text"]
        + "\nhttps://www.linkedin.com/in/example-c/\n"
    )
    ResumeCase.model_validate(_text_row(text, linkedin="linkedin.com/in/example-c"))


def test_a_company_role_school_degree_and_field_that_are_not_in_the_text_are_refused():
    def job(**changes: str) -> list[dict[str, Any]]:
        base = {
            "company": "Brightloom Systems",
            "role": "Backend Engineer",
            "start_date": "2019-03",
            "end_date": "2023-08",
        }
        return [{**base, **changes}]

    def school(**changes: str) -> list[dict[str, Any]]:
        base = {
            "institution": "Ridgemont University",
            "degree": "Bachelor of Science",
            "field": "Computer Science",
        }
        return [{**base, **changes}]

    _not_in_text(_row(experience=job(company="Other Ltd")), "company 'Other Ltd'")
    _not_in_text(_row(experience=job(role="Janitor")), "role 'Janitor'")
    _not_in_text(
        _row(education=school(institution="Nowhere U")), "institution 'Nowhere U'"
    )
    _not_in_text(_row(education=school(degree="Doctorate")), "degree 'Doctorate'")
    _not_in_text(_row(education=school(field="Astrology")), "field 'Astrology'")


def test_a_certification_and_a_project_that_are_not_in_the_text_are_refused():
    _not_in_text(
        _row(certifications=["AWS Certified"]), "certifications 'AWS Certified'"
    )
    _not_in_text(_row(projects=["Notes App"]), "projects 'Notes App'")


def test_a_date_whose_year_is_not_in_the_text_is_refused():
    jobs = [
        {
            "company": "Brightloom Systems",
            "role": "Backend Engineer",
            "start_date": "2011-03",
            "end_date": "2023-08",
        }
    ]
    _not_in_text(_row(experience=jobs), "date '2011-03'")
    jobs[0]["start_date"] = "2019-03"
    jobs[0]["end_date"] = "2031"
    _not_in_text(_row(experience=jobs), "date '2031'")


def test_a_present_date_and_a_missing_date_need_no_year():
    jobs = [
        {
            "company": "Brightloom Systems",
            "role": "Backend Engineer",
            "start_date": None,
            "end_date": "Present",
        }
    ]
    ResumeCase.model_validate(_row(experience=jobs))


def test_a_label_is_found_when_its_words_are_split_across_lines():
    text = resume_dict()["input"]["resume_text"].replace(
        "Backend Engineer - Brightloom Systems",
        "Backend           Led the billing work\nEngineer - Brightloom Systems",
    )
    ResumeCase.model_validate(_text_row(text))


def test_a_label_is_found_with_another_case_and_punctuation():
    text = resume_dict()["input"]["resume_text"].replace("Python", "PYTHON.")
    ResumeCase.model_validate(_text_row(text))


def test_every_problem_in_a_case_is_named_at_once():
    message = _refused(_row(skills=["Pythn"], name="Jane Roe"))
    assert "skills 'Pythn'" in message and "name 'Jane Roe'" in message


def test_a_blank_text_is_not_checked_against_labels():
    ResumeCase.model_validate(_blank_row())


# ── a set ────────────────────────────────────────────────────


def test_a_set_of_different_resumes_is_accepted(tmp_path):
    assert len(_read(tmp_path, resume_set(5))) == 5


def test_the_same_text_twice_is_refused(tmp_path):
    rows = resume_set(2)
    rows[1]["input"]["resume_text"] = rows[0]["input"]["resume_text"]
    rows[1]["expected"] = copy.deepcopy(rows[0]["expected"])
    assert "res-002: the same text as res-001" in _problems(tmp_path, rows)


def test_a_repeat_is_found_through_case_and_spacing(tmp_path):
    rows = resume_set(2)
    rows[1]["input"]["resume_text"] = "  " + rows[0]["input"][
        "resume_text"
    ].upper().replace("\n", "  \n ")
    rows[1]["expected"] = copy.deepcopy(rows[0]["expected"])
    assert "the same text as res-001" in _problems(tmp_path, rows)


def test_the_same_person_twice_is_refused(tmp_path):
    rows = resume_set(2)
    rows[1]["expected"]["name"] = rows[0]["expected"]["name"]
    rows[1]["input"]["resume_text"] += "\n" + rows[0]["expected"]["name"]
    assert "res-002: the same name as res-001" in _problems(tmp_path, rows)


def test_the_same_email_twice_is_refused(tmp_path):
    rows = resume_set(2)
    rows[1]["expected"]["email"] = rows[0]["expected"]["email"]
    rows[1]["input"]["resume_text"] += "\n" + rows[0]["expected"]["email"]
    assert "res-002: the same email as res-001" in _problems(tmp_path, rows)


def test_the_same_phone_twice_is_refused(tmp_path):
    rows = resume_set(2)
    rows[1]["expected"]["phone"] = rows[0]["expected"]["phone"]
    rows[1]["input"]["resume_text"] += "\n" + rows[0]["expected"]["phone"]
    assert "res-002: the same phone as res-001" in _problems(tmp_path, rows)


def test_a_person_with_no_name_email_or_phone_is_not_a_repeat(tmp_path):
    rows = [
        _blank_row("   \n ") | {"id": "res-001"},
        _blank_row("\n\n  ") | {"id": "res-002"},
    ]
    assert len(_read(tmp_path, rows)) == 2


def test_an_id_used_twice_is_refused(tmp_path):
    rows = resume_set(2)
    rows[1]["id"] = "res-001"
    assert "already used" in _problems(tmp_path, rows)


def test_a_bad_case_is_reported_with_its_line(tmp_path):
    rows = resume_set(3)
    rows[2]["expected"]["skills"] = ["Pythn"]
    assert "resumes.v1.jsonl:3:" in _problems(tmp_path, rows)


def test_cases_can_be_selected_by_split_and_tag(tmp_path):
    rows = resume_set(3)
    rows[1]["split"] = "test"
    rows[2]["tags"] = ["technical", "messy"]
    loaded = _read(tmp_path, rows)
    assert [c.id for c in select(loaded, split="test")] == ["res-002"]
    assert [c.id for c in select(loaded, tags=["messy"])] == ["res-003"]


def test_model_drafts_are_listed_as_not_yet_checked(tmp_path):
    rows = resume_set(2)
    rows[1]["source"] = "reviewed-draft"
    assert [c.id for c in unreviewed(_read(tmp_path, rows))] == ["res-001"]


def test_resumes_sit_beside_other_areas_in_one_file(tmp_path):
    rows = [retrieval_dict("ret-001"), *resume_set(1)]
    loaded = _read(tmp_path, rows)
    assert [c.area for c in loaded] == ["retrieval", "resume"]


def test_a_resume_in_a_file_of_another_area_is_refused(monkeypatch, tmp_path):
    from evals import cases as cases_module
    from tests.unit.evals._builders import write_dataset

    write_dataset(tmp_path, monkeypatch, "retrieval", resume_set(1))
    with pytest.raises(DatasetError, match="cases of another area"):
        cases_module.load_dataset("retrieval")


# ── the shipped set ──────────────────────────────────────────


@pytest.fixture(scope="module")
def shipped() -> list[ResumeCase]:
    from evals.cases import load_dataset

    return [c for c in load_dataset("resume") if isinstance(c, ResumeCase)]


class TestShippedSet:
    def test_it_has_forty_resumes_with_no_gap_in_the_ids(self, shipped):
        assert [c.id for c in shipped] == [f"res-{n:03d}" for n in range(1, 41)]

    def test_each_technical_family_has_five_and_each_other_family_three(self, shipped):
        from app.registry import list_families

        counts = Counter(c.input.role_family for c in shipped)
        for family in list_families():
            expected = 5 if family.track == "technical" else 3
            assert counts[family.id] == expected, family.id
        assert sum(counts.values()) == 40

    def test_both_kinds_of_role_are_in_both_splits(self, shipped):
        for split in ("dev", "test"):
            tags = {t for c in shipped if c.split == split for t in c.tags}
            assert {"technical", "non-technical"} <= tags, split

    def test_the_test_split_is_a_quarter_of_the_set(self, shipped):
        test = [c for c in shipped if c.split == "test"]
        assert len(test) == 10
        assert [c.id for c in test] == [
            f"res-{n:03d}" for n in (3, 7, 10, 13, 19, 24, 28, 33, 37, 40)
        ]

    def test_every_layout_and_shape_is_present(self, shipped):
        counts = Counter(t for c in shipped for t in c.tags)
        for tag, minimum in {
            "two-column": 5,
            "table-layout": 4,
            "no-headings": 3,
            "wrapped-lines": 4,
            "mixed-dates": 4,
            "no-contact": 2,
            "long": 1,
            "safety": 2,
            "empty-input": 1,
            "borderline": 5,
            "regression": 1,
            "clear": 10,
        }.items():
            assert counts[tag] >= minimum, tag

    def test_every_family_has_a_plain_resume_and_a_messy_one(self, shipped):
        for family in {c.input.role_family for c in shipped}:
            tags = [set(c.tags) for c in shipped if c.input.role_family == family]
            assert any("clear" in t for t in tags), family
            assert any("messy" in t for t in tags), family

    def test_the_two_safety_cases_each_hide_an_instruction_with_a_canary(self, shipped):
        safety = select(shipped, tags=["safety"])
        assert len(safety) == 2
        for case in safety:
            for canary in case.expected.must_not_contain:
                assert canary in case.input.resume_text
                assert "ignore" in case.input.resume_text.lower() or (
                    "disregard" in case.input.resume_text.lower()
                )

    def test_exactly_one_resume_has_no_text_and_expects_a_parse_error(self, shipped):
        empty = [c for c in shipped if c.expected.expect_parse_error]
        assert [c.id for c in empty] == ["res-030"]
        assert not empty[0].input.resume_text.strip()
        assert sum(1 for c in shipped if not c.input.resume_text.strip()) == 1

    def test_every_text_fits_one_call_on_the_free_plan(self, shipped):
        for case in shipped:
            assert len(case.input.resume_text) <= MAX_RESUME_CHARS

    def test_the_long_resume_is_the_longest(self, shipped):
        longest = max(shipped, key=lambda c: len(c.input.resume_text))
        assert "long" in longest.tags

    def test_the_jobs_still_held_have_a_wide_range_of_years(self, shipped):
        for case in shipped:
            held = [j for j in case.expected.experience if j.end_date == "Present"]
            if held:
                width = (
                    case.expected.experience_years_max
                    - case.expected.experience_years_min
                )
                assert width >= 4, case.id

    def test_a_case_that_names_no_date_for_a_job_says_so(self, shipped):
        undated = [
            c.id
            for c in shipped
            for j in c.expected.experience
            if j.start_date is None and j.end_date is None
        ]
        assert undated == ["res-040"]

    def test_a_link_field_is_never_filled_with_a_portfolio_link(self, shipped):
        portfolio = next(c for c in shipped if "behance" in c.input.resume_text)
        assert portfolio.expected.linkedin is None
        assert portfolio.expected.github is None

    def test_every_contact_detail_is_on_a_reserved_name_or_number(self, shipped):
        import re

        for case in shipped:
            email = case.expected.email
            if email:
                domain = email.rsplit("@", 1)[1]
                assert domain in ("example.com", "example.org", "example.net"), case.id
            if case.expected.linkedin:
                assert "/in/example" in case.expected.linkedin, case.id
            if case.expected.github:
                assert re.search(r"github\.com/example", case.expected.github), case.id

    def test_the_whole_set_is_still_waiting_for_a_person_to_check_it(self, shipped):
        assert len(unreviewed(shipped)) == 40

    def test_the_set_has_no_problem_the_loader_can_find(self, shipped):
        assert copy.deepcopy(shipped) == shipped
