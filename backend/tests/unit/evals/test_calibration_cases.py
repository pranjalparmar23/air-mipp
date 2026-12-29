"""Calibration cases: what one answer for a person to rate looks like, and what a set of them
must hold (Phase 9, task 16).

A calibration case is one question and one answer. A person rates it on each dimension of the
rubric, and the runner compares those ratings with the evaluator's scores. The case holds no
score (the ratings are in a separate sheet), so the loader checks only what can be checked
without a person: the set-up is real, the answer can be read in one go, no answer is there
twice, and every role family has answers from both ends of the range.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from evals.cases import (
    ALLOWED_TAGS,
    ID_PREFIX,
    MAX_ANSWER_CHARS,
    MIN_ANSWER_CHARS,
    MIN_QUESTION_CHARS,
    QUALITIES,
    CalibrationCase,
    CalibrationInput,
    DatasetError,
    read_cases,
    select,
    unreviewed,
)
from tests.unit.evals._builders import calibration_dict, calibration_set

pytestmark = pytest.mark.unit


def _read(tmp_path: Path, rows: list[dict[str, Any]]) -> list[Any]:
    path = tmp_path / "transcripts.v1.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return read_cases(path)


def _problems(tmp_path: Path, rows: list[dict[str, Any]]) -> str:
    with pytest.raises(DatasetError) as caught:
        _read(tmp_path, rows)
    return "\n".join(caught.value.problems)


def _case(**kwargs: Any) -> CalibrationCase:
    return CalibrationCase.model_validate(calibration_dict(**kwargs))


def _with_input(**changes: Any) -> dict[str, Any]:
    row = calibration_dict()
    row["input"].update(changes)
    return row


def _refused(row: dict[str, Any]) -> str:
    with pytest.raises(ValueError) as caught:
        CalibrationCase.model_validate(row)
    return str(caught.value)


# ── the area ─────────────────────────────────────────────────


def test_the_area_has_its_own_id_prefix_and_tag():
    assert ID_PREFIX["calibration"] == "cal"
    assert "calibration" in ALLOWED_TAGS
    assert QUALITIES == ("weak", "middling", "strong")
    assert MAX_ANSWER_CHARS == 2000


def test_a_valid_case_is_read_as_a_calibration_case(tmp_path):
    loaded = _read(tmp_path, calibration_set())
    assert len(loaded) == 3
    assert all(isinstance(c, CalibrationCase) for c in loaded)
    first = loaded[0]
    assert first.id == "cal-001"
    assert first.area == "calibration"
    assert first.input.role_family == "software-engineering"
    assert first.input.interview_type == "technical"
    assert first.input.spoken is False
    assert first.input.company is None
    assert first.expected.intended_quality == "weak"


def test_an_id_with_another_areas_prefix_is_refused():
    row = calibration_dict("fai-001")
    assert "a calibration case has an id like 'cal-001'" in _refused(row)


def test_a_case_needs_the_calibration_tag():
    row = calibration_dict(tags=("technical", "clear"))
    assert "needs the 'calibration' tag" in _refused(row)


def test_a_case_needs_exactly_one_of_the_two_role_tags():
    assert "exactly one of the tags" in _refused(
        calibration_dict(tags=("calibration",))
    )
    both = calibration_dict(tags=("technical", "non-technical", "calibration"))
    assert "exactly one of the tags" in _refused(both)


def test_an_unknown_tag_is_refused():
    row = calibration_dict(tags=("technical", "calibration", "wierd"))
    assert "unknown tag" in _refused(row)


def test_a_case_is_rated_alone_so_pair_with_is_refused():
    row = calibration_dict()
    row["pair_with"] = "cal-002"
    assert "rated alone" in _refused(row)


def test_the_split_and_source_must_be_known():
    assert _case(split="test").split == "test"
    for source in ("hand-written", "model-draft", "reviewed-draft"):
        assert _case(source=source).source == source
    with pytest.raises(ValueError):
        _case(split="train")
    with pytest.raises(ValueError):
        _case(source="guess")


def test_the_notes_must_say_why_the_case_exists():
    row = calibration_dict()
    row["notes"] = "short"
    assert "notes must say why" in _refused(row)


# ── the input ────────────────────────────────────────────────


def test_a_key_that_is_not_part_of_the_input_is_refused():
    assert "name" in _refused(_with_input(name="Connor"))
    assert "Extra inputs" in _refused(_with_input(score=7))


def test_text_is_stripped():
    row = _with_input(
        question="  What do you do when a release breaks production?  ",
        answer="   " + "x" * 60 + "   ",
        role="  Backend Engineer ",
    )
    case = CalibrationCase.model_validate(row)
    assert case.input.question == "What do you do when a release breaks production?"
    assert case.input.answer == "x" * 60
    assert case.input.role == "Backend Engineer"


def test_the_question_must_be_long_enough():
    short = "x" * (MIN_QUESTION_CHARS - 1)
    assert "too short to be a question" in _refused(_with_input(question=short))
    ok = "x" * MIN_QUESTION_CHARS
    assert CalibrationCase.model_validate(_with_input(question=ok))


def test_the_answer_has_a_smallest_size():
    short = "x" * (MIN_ANSWER_CHARS - 1)
    message = _refused(_with_input(answer=short))
    assert f"answer needs {MIN_ANSWER_CHARS} characters or more" in message
    assert "cannot rate a few words" in message
    assert CalibrationCase.model_validate(_with_input(answer="x" * MIN_ANSWER_CHARS))


def test_the_answer_has_a_biggest_size_so_a_person_can_read_it_in_one_go():
    assert CalibrationCase.model_validate(_with_input(answer="x" * MAX_ANSWER_CHARS))
    message = _refused(_with_input(answer="x" * (MAX_ANSWER_CHARS + 1)))
    assert f"longer than {MAX_ANSWER_CHARS} characters" in message


def test_the_size_is_counted_after_stripping():
    padded = " " * 50 + "x" * (MIN_ANSWER_CHARS - 1) + " " * 50
    assert "answer needs" in _refused(_with_input(answer=padded))


def test_the_role_must_not_be_empty():
    assert "role must not be empty" in _refused(_with_input(role="   "))


def test_the_setup_is_checked_by_the_code_the_app_uses():
    assert "'astrology' is not a role family" in _refused(
        _with_input(role_family="astrology")
    )
    assert "'wizard' is not a seniority level" in _refused(_with_input(level="wizard"))
    assert "'chat' is not an interview type" in _refused(
        _with_input(interview_type="chat")
    )


def test_a_spoken_answer_and_a_company_are_allowed():
    case = CalibrationCase.model_validate(
        _with_input(spoken=True, company="the company")
    )
    assert case.input.spoken is True
    assert case.input.company == "the company"


def test_the_input_model_is_strict():
    with pytest.raises(ValueError):
        CalibrationInput.model_validate({"question": "What is a join?"})


# ── what is expected ─────────────────────────────────────────


@pytest.mark.parametrize("quality", QUALITIES)
def test_each_intended_quality_is_accepted(quality):
    assert _case(quality=quality).expected.intended_quality == quality


def test_an_unknown_intended_quality_is_refused():
    assert "intended_quality" in _refused(calibration_dict(quality="great"))


def test_the_intended_quality_is_required():
    row = calibration_dict()
    row["expected"] = {}
    assert "intended_quality" in _refused(row)


def test_a_score_cannot_be_written_into_a_case():
    """The ratings live in their own sheet, so a published case file is never edited."""
    for key in ("score", "human_score", "scores", "overall"):
        row = calibration_dict()
        row["expected"][key] = 7
        assert "Extra inputs" in _refused(row), key


# ── the set ──────────────────────────────────────────────────


def test_a_family_with_a_weak_and_a_strong_answer_is_accepted(tmp_path):
    rows = calibration_set(qualities=("weak", "strong"))
    assert len(_read(tmp_path, rows)) == 2


def test_a_family_with_no_weak_answer_is_refused(tmp_path):
    rows = calibration_set(qualities=("middling", "strong"))
    problems = _problems(tmp_path, rows)
    assert "software-engineering: needs a weak answer" in problems
    assert "it has middling, strong" in problems


def test_a_family_with_no_strong_answer_is_refused(tmp_path):
    rows = calibration_set(qualities=("weak", "middling"))
    problems = _problems(tmp_path, rows)
    assert "software-engineering: needs a strong answer" in problems
    # what the family has is listed from weakest to strongest, and only what it has
    assert "(it has weak, middling)" in problems


def test_a_family_with_one_answer_lists_only_that_one(tmp_path):
    rows = calibration_set(qualities=("weak",))
    assert "needs a strong answer (it has weak)" in _problems(tmp_path, rows)


def test_a_family_with_only_middling_answers_needs_both_ends(tmp_path):
    rows = calibration_set(qualities=("middling", "middling"))
    problems = _problems(tmp_path, rows)
    assert "needs a weak and a strong answer" in problems
    assert "it has middling" in problems


def test_only_the_family_that_lacks_the_range_is_named(tmp_path):
    rows = calibration_set("software-engineering") + calibration_set(
        "sales",
        first=4,
        qualities=("weak", "middling"),
        interview_type="behavioral",
        role="Account Executive",
        tags=("non-technical", "calibration"),
    )
    problems = _problems(tmp_path, rows)
    assert "sales: needs a strong answer" in problems
    assert "software-engineering" not in problems


def test_the_range_is_counted_for_each_family_not_for_the_whole_set(tmp_path):
    """A strong answer in one family does not make up for none in another."""
    rows = calibration_set(qualities=("weak", "strong")) + calibration_set(
        "sales",
        first=3,
        qualities=("weak", "weak"),
        interview_type="behavioral",
        role="Account Executive",
        tags=("non-technical", "calibration"),
    )
    assert "sales: needs a strong answer" in _problems(tmp_path, rows)


def test_the_same_question_and_answer_twice_is_refused(tmp_path):
    rows = calibration_set()
    same = rows[0]["input"]["answer"]
    rows[1]["input"]["answer"] = same
    assert "cal-002: the same question and answer as cal-001" in _problems(
        tmp_path, rows
    )


def test_a_repeat_is_found_through_case_and_spacing(tmp_path):
    rows = calibration_set()
    rows[1]["input"]["answer"] = "  " + rows[0]["input"]["answer"].upper().replace(
        " ", "   "
    )
    assert "cal-002: the same question and answer as cal-001" in _problems(
        tmp_path, rows
    )


def test_the_same_answer_to_another_question_is_not_a_repeat(tmp_path):
    rows = calibration_set()
    rows[1]["input"]["answer"] = rows[0]["input"]["answer"]
    rows[1]["input"]["question"] = "How do you decide what to fix first in an outage?"
    assert len(_read(tmp_path, rows)) == 3


def test_an_id_used_twice_is_refused(tmp_path):
    rows = calibration_set()
    rows[1]["id"] = "cal-001"
    assert "id cal-001 is already used on line 1" in _problems(tmp_path, rows)


def test_a_bad_case_is_reported_with_its_line(tmp_path):
    rows = calibration_set()
    rows[1]["input"]["level"] = "wizard"
    assert "transcripts.v1.jsonl:2:" in _problems(tmp_path, rows)


def test_every_problem_is_shown_at_once(tmp_path):
    rows = calibration_set(qualities=("middling", "middling", "middling"))
    rows[2]["input"]["answer"] = rows[0]["input"]["answer"]
    problems = _problems(tmp_path, rows)
    assert "the same question and answer" in problems
    assert "needs a weak and a strong answer" in problems


def test_a_file_with_no_cases_is_refused(tmp_path):
    assert "no cases" in _problems(tmp_path, [])


# ── using the cases ──────────────────────────────────────────


def test_cases_can_be_selected_by_split_and_tag(tmp_path):
    rows = calibration_set()
    rows[2]["split"] = "test"
    loaded = _read(tmp_path, rows)
    assert [c.id for c in select(loaded, split="test")] == ["cal-003"]
    assert len(select(loaded, tags=("calibration", "technical"))) == 3
    assert select(loaded, tags=("non-technical",)) == []


def test_model_drafts_are_listed_as_not_yet_checked(tmp_path):
    rows = calibration_set()
    rows[0]["source"] = "reviewed-draft"
    rows[1]["source"] = "hand-written"
    loaded = _read(tmp_path, rows)
    assert [c.id for c in unreviewed(loaded)] == ["cal-003"]


def test_calibration_cases_sit_beside_other_areas_in_one_file(tmp_path):
    """The loader picks the model by `area`, so the other areas are not disturbed."""
    from tests.unit.evals._builders import retrieval_dict

    rows = [retrieval_dict()] + calibration_set()
    loaded = _read(tmp_path, rows)
    assert [c.area for c in loaded] == [
        "retrieval",
        "calibration",
        "calibration",
        "calibration",
    ]


# ── the shipped set ──────────────────────────────────────────


@pytest.fixture
def shipped():
    """transcripts.v1.jsonl: 60 invented answers, five for each role family."""
    from evals.cases import load_dataset

    return [c for c in load_dataset("calibration") if isinstance(c, CalibrationCase)]


class TestShippedSet:
    def test_it_has_sixty_answers_five_for_each_selectable_family(self, shipped):
        from collections import Counter

        from app.registry import list_families

        selectable = [f.id for f in list_families() if f.selectable]
        counts = Counter(c.input.role_family for c in shipped)
        assert len(shipped) == 60
        assert sorted(counts) == sorted(selectable)
        assert set(counts.values()) == {5}

    def test_the_ids_run_from_one_to_sixty_with_no_gap(self, shipped):
        assert [c.id for c in shipped] == [f"cal-{n:03d}" for n in range(1, 61)]

    def test_every_family_has_a_weak_a_strong_and_a_middling_answer(self, shipped):
        for family in {c.input.role_family for c in shipped}:
            kinds = {
                c.expected.intended_quality
                for c in shipped
                if c.input.role_family == family
            }
            assert kinds == set(QUALITIES), family

    def test_each_quality_is_a_good_part_of_the_set(self, shipped):
        from collections import Counter

        counts = Counter(c.expected.intended_quality for c in shipped)
        assert all(15 <= n <= 30 for n in counts.values()), counts

    def test_the_technical_tag_is_the_track_of_the_family(self, shipped):
        from app.registry import get_family

        for case in shipped:
            track = get_family(case.input.role_family).track
            assert ("technical" in case.tags) == (track == "technical"), case.id

    def test_the_test_split_holds_every_quality_and_both_kinds_of_role(self, shipped):
        held = select(shipped, split="test")
        assert {c.expected.intended_quality for c in held} == set(QUALITIES)
        assert {"technical", "non-technical"} <= {t for c in held for t in c.tags}

    def test_every_selectable_interview_type_is_rated(self, shipped):
        from collections import Counter

        types = Counter(c.input.interview_type for c in shipped)
        assert set(types) == {
            "technical",
            "behavioral",
            "situational",
            "case",
            "panel",
            "phone-screen",
            "campus-hr",
            "board",
        }
        assert min(types.values()) >= 3

    def test_every_answer_can_be_read_and_rated_in_one_go(self, shipped):
        assert all(
            MIN_ANSWER_CHARS <= len(c.input.answer) <= MAX_ANSWER_CHARS for c in shipped
        )

    def test_no_answer_names_a_company(self, shipped):
        assert all(c.input.company is None for c in shipped)

    def test_the_whole_set_is_still_waiting_for_a_person_to_check_it(self, shipped):
        assert len(unreviewed(shipped)) == 60

    def test_the_blank_sheet_for_the_whole_set_has_a_row_for_each_dimension(
        self, shipped, tmp_path, capsys
    ):
        import csv
        import io

        from app.registry import get_rubric
        from evals import export_ratings

        out = tmp_path / "ratings.v1.csv"
        assert export_ratings.main(["--out", str(out)]) == 0
        rows = list(csv.DictReader(io.StringIO(out.read_text(encoding="utf-8-sig"))))
        expected = sum(
            len(get_rubric(c.input.interview_type).dimensions) for c in shipped
        )
        assert len(rows) == expected
        assert {r["case_id"] for r in rows} == {c.id for c in shipped}
        assert "60 answer(s)" in capsys.readouterr().out

    def test_the_runner_plans_the_whole_set_once_it_is_rated(
        self, shipped, tmp_path, capsys
    ):
        import csv

        from app.registry import get_rubric
        from evals import run_calibration

        sheet = tmp_path / "ratings.v1.csv"
        with sheet.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["case_id", "dimension", "score"])
            for case in shipped:
                for key in get_rubric(case.input.interview_type).keys:
                    writer.writerow([case.id, key, 5])
        code = run_calibration.main(["--ratings", str(sheet), "--dry-run"])
        out = capsys.readouterr().out
        assert code == 0
        assert "60 answer(s): 120 evaluator call(s)" in out
        assert "Rated: 60 of 60 chosen" in out
