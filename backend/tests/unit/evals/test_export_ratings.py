"""The ratings-sheet exporter: one row for each answer and dimension, blind to how the
answer was meant to be, never overwriting a sheet, and readable by `evals/agreement.py`
(Phase 9, task 16)."""

import csv
import io
import json
from pathlib import Path
from typing import Any

import pytest

from app.registry.rubrics import get_rubric
from evals import export_ratings as ex
from evals.agreement import join_ratings, read_ratings
from evals.cases import CalibrationCase
from tests.unit.evals._builders import calibration_dict, calibration_set

pytestmark = pytest.mark.unit


def _cases(rows: list[dict[str, Any]]) -> list[CalibrationCase]:
    return [CalibrationCase.model_validate(row) for row in rows]


def _two_families() -> list[dict[str, Any]]:
    rows = calibration_set() + calibration_set(
        "sales",
        first=4,
        interview_type="case",
        role="Account Executive",
        tags=("non-technical", "calibration"),
    )
    return rows


def _write_set(tmp_path: Path, rows: list[dict[str, Any]], name: str = "mine.v1.jsonl"):
    path = tmp_path / name
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def _read_back(path: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))


# ── the rows ─────────────────────────────────────────────────


class TestSheetRows:
    def test_each_answer_has_a_row_for_each_dimension_of_its_rubric_in_order(self):
        rows = ex.sheet_rows(_cases(_two_families()))
        technical = [r["dimension"] for r in rows if r["case_id"] == "cal-001"]
        case = [r["dimension"] for r in rows if r["case_id"] == "cal-004"]
        assert technical == [
            "field_knowledge",
            "problem_solving",
            "application",
            "explanation",
        ]
        assert case == [
            "structuring",
            "analysis",
            "prioritising",
            "recommendation",
            "communication",
        ]
        assert len(rows) == 3 * 4 + 3 * 5

    def test_the_score_and_the_note_are_left_blank(self):
        rows = ex.sheet_rows(_cases(_two_families()))
        assert all(r["score"] == "" and r["note"] == "" for r in rows)

    def test_the_question_and_answer_are_on_the_first_row_of_each_answer_only(self):
        cases = _cases(calibration_set()[:1])
        rows = ex.sheet_rows(cases)
        assert rows[0]["question"] == cases[0].input.question
        assert rows[0]["answer"] == cases[0].input.answer
        assert rows[0]["setup"].startswith("software-engineering / technical / mid")
        for later in rows[1:]:
            assert later["question"] == later["answer"] == later["setup"] == ""

    def test_every_row_says_what_the_dimension_judges_and_what_it_does_not(self):
        rows = ex.sheet_rows(_cases(calibration_set()[:1]))
        for row in rows:
            assert "Not this:" in row["what_to_judge"]
        first = get_rubric("technical").dimensions[0]
        assert rows[0]["what_to_judge"] == (
            f"{first.label}: {first.definition.strip()} Not this: {first.not_this.strip()}"
        )

    def test_the_setup_names_the_role_the_company_and_a_spoken_answer(self):
        plain = ex.setup_text(_cases([calibration_dict()])[0])
        assert plain == (
            "software-engineering / technical / mid: applying as Backend Engineer"
        )
        company = ex.setup_text(_cases([calibration_dict(company="Acme")])[0])
        assert company.endswith("applying as Backend Engineer at Acme")
        spoken = ex.setup_text(_cases([calibration_dict(spoken=True)])[0])
        assert "Spoken answer, written down by speech recognition" in spoken

    def test_the_sheet_never_says_how_the_answer_was_meant_to_be(self):
        rows = _two_families()
        for row in rows:
            row["source"] = "model-draft"
        cases = _cases(rows)
        text = json.dumps(ex.sheet_rows(cases))
        for secret in ("weak", "strong", "middling", "model-draft", "intended"):
            assert secret not in text
        assert not {"quality", "split", "tags", "source"} & set(ex.COLUMNS)


class TestOrder:
    def _five(self):
        return _cases(
            calibration_set(qualities=("weak", "middling", "strong", "weak", "strong"))
        )

    def test_a_family_stays_together_in_the_order_the_families_first_appear(self):
        rows = _two_families()
        mixed = [rows[0], rows[3], rows[1], rows[4], rows[2], rows[5]]
        ordered = ex.order_for_rating(_cases(mixed))
        assert [c.input.role_family for c in ordered] == [
            "software-engineering"
        ] * 3 + ["sales"] * 3

    def test_every_answer_is_there_exactly_once(self):
        ordered = ex.order_for_rating(self._five())
        assert sorted(c.id for c in ordered) == [f"cal-00{n}" for n in range(1, 6)]

    def test_the_same_seed_gives_the_same_order_and_another_seed_another(self):
        cases = self._five()
        first = [c.id for c in ex.order_for_rating(cases, 1)]
        assert first == [c.id for c in ex.order_for_rating(cases, 1)]
        others = {
            tuple(c.id for c in ex.order_for_rating(cases, s)) for s in range(2, 9)
        }
        assert others - {tuple(first)}

    def test_the_default_order_is_not_the_order_of_the_file(self):
        cases = self._five()
        assert ex.DEFAULT_SEED == 1
        assert [c.id for c in ex.order_for_rating(cases)] != [c.id for c in cases]


# ── the file ─────────────────────────────────────────────────


class TestWriteSheet:
    def test_it_has_a_header_and_a_byte_order_mark_for_excel(self, tmp_path):
        path = tmp_path / "r.csv"
        ex.write_sheet(path, ex.sheet_rows(_cases(calibration_set()[:1])))
        raw = path.read_bytes()
        assert raw.startswith(b"\xef\xbb\xbf")
        assert raw.decode("utf-8-sig").splitlines()[0] == ",".join(ex.COLUMNS)
        assert b"\r" not in raw  # one kind of line end, as the other CSV files

    def test_text_with_commas_quotes_lines_and_accents_comes_back_the_same(
        self, tmp_path
    ):
        answer = (
            'I said "no", then wrote:\n- the café cache,\n- the retry — twice.\n' * 2
        )
        cases = _cases([calibration_dict(answer=answer)])
        path = tmp_path / "r.csv"
        ex.write_sheet(path, ex.sheet_rows(cases))
        back = _read_back(path)
        assert back[0]["answer"] == cases[0].input.answer
        assert back[0]["question"] == cases[0].input.question
        assert len(back) == 4

    def test_a_file_that_exists_is_never_overwritten(self, tmp_path):
        path = tmp_path / "r.csv"
        path.write_text("my ratings", encoding="utf-8")
        with pytest.raises(FileExistsError):
            ex.write_sheet(path, [])
        assert path.read_text(encoding="utf-8") == "my ratings"

    def test_the_blank_sheet_is_a_valid_sheet_with_nothing_rated(self, tmp_path):
        cases = _cases(_two_families())
        path = tmp_path / "r.csv"
        ex.write_sheet(path, ex.sheet_rows(cases))
        assert read_ratings(path) == {}
        joined = join_ratings(cases, read_ratings(path))
        assert joined.rated == [] and len(joined.unrated) == 6

    def test_a_filled_in_sheet_is_read_by_the_agreement_code(self, tmp_path):
        cases = _cases(calibration_set())
        path = tmp_path / "r.csv"
        ex.write_sheet(path, ex.sheet_rows(cases))
        rows = _read_back(path)
        for row in rows:
            row["score"] = "n/a" if row["dimension"] == "explanation" else "6"
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=ex.COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        ratings = read_ratings(path)
        assert ratings["cal-002"]["field_knowledge"] == 6.0
        assert ratings["cal-002"]["explanation"] is None
        joined = join_ratings(cases, ratings)
        assert len(joined.rated) == 3
        assert joined.rated[0].overall == 6.0


# ── the command line ─────────────────────────────────────────


class TestMain:
    def test_it_writes_the_sheet_next_to_the_dataset(self, capsys, tmp_path):
        path = _write_set(tmp_path, _two_families())
        assert ex.main(["--file", str(path)]) == 0
        out = tmp_path / "ratings.v1.csv"
        assert out.is_file()
        assert len(_read_back(out)) == 27
        message = capsys.readouterr().out
        assert "6 answer(s), 27 row(s)" in message
        assert "do not look at the evaluator's scores first" in message

    def test_the_version_in_the_file_name_is_the_version_of_the_sheet(self, tmp_path):
        path = _write_set(tmp_path, calibration_set(), name="mine.v3.jsonl")
        ex.main(["--file", str(path)])
        assert (tmp_path / "ratings.v3.csv").is_file()

    def test_a_sheet_that_exists_is_left_alone(self, capsys, tmp_path):
        path = _write_set(tmp_path, calibration_set())
        existing = tmp_path / "ratings.v1.csv"
        existing.write_text("my ratings", encoding="utf-8")
        assert ex.main(["--file", str(path)]) == 1
        assert existing.read_text(encoding="utf-8") == "my ratings"
        assert "is not overwritten" in capsys.readouterr().err

    def test_it_can_write_somewhere_else(self, tmp_path):
        path = _write_set(tmp_path, calibration_set())
        out = tmp_path / "other.csv"
        assert ex.main(["--file", str(path), "--out", str(out)]) == 0
        assert out.is_file() and not (tmp_path / "ratings.v1.csv").exists()

    def test_a_retest_sheet_has_only_the_chosen_answers(self, capsys, tmp_path):
        path = _write_set(tmp_path, _two_families())
        out = tmp_path / "retest.csv"
        code = ex.main(
            [
                "--file",
                str(path),
                "--case",
                "cal-001",
                "--case",
                "cal-005",
                "--out",
                str(out),
            ]
        )
        assert code == 0
        assert {r["case_id"] for r in _read_back(out)} == {"cal-001", "cal-005"}
        assert "2 answer(s), 9 row(s)" in capsys.readouterr().out

    def test_a_split_and_a_tag_choose_the_answers(self, tmp_path):
        rows = _two_families()
        rows[0]["split"] = "test"
        path = _write_set(tmp_path, rows)
        out = tmp_path / "a.csv"
        ex.main(["--file", str(path), "--split", "test", "--out", str(out)])
        assert {r["case_id"] for r in _read_back(out)} == {"cal-001"}
        out = tmp_path / "b.csv"
        ex.main(["--file", str(path), "--tag", "non-technical", "--out", str(out)])
        assert {r["case_id"] for r in _read_back(out)} == {
            "cal-004",
            "cal-005",
            "cal-006",
        }

    def test_another_seed_gives_another_order(self, tmp_path):
        rows = calibration_set(
            qualities=("weak", "middling", "strong", "weak", "strong")
        )
        path = _write_set(tmp_path, rows)
        orders = set()
        for seed in range(1, 8):
            out = tmp_path / f"s{seed}.csv"
            ex.main(["--file", str(path), "--seed", str(seed), "--out", str(out)])
            orders.add(tuple(r["case_id"] for r in _read_back(out) if r["question"]))
        assert len(orders) > 1

    @pytest.mark.parametrize(
        "argv,message",
        [
            (["--case", "cal-099"], "No such case: cal-099"),
            (["--split", "test"], "No case matches"),
            (["--tag", "nothing"], "No case matches"),
        ],
    )
    def test_bad_options_exit_one_with_a_reason(self, argv, message, capsys, tmp_path):
        path = _write_set(tmp_path, calibration_set())
        assert (
            ex.main(["--file", str(path), "--out", str(tmp_path / "o.csv"), *argv]) == 1
        )
        assert message in capsys.readouterr().err
        assert not (tmp_path / "o.csv").exists()

    def test_a_bad_dataset_exits_one_and_lists_the_problems(self, capsys, tmp_path):
        bad = tmp_path / "bad.v1.jsonl"
        bad.write_text('{"id": "cal-001"}\n', encoding="utf-8")
        assert ex.main(["--file", str(bad)]) == 1
        assert "The dataset has problems" in capsys.readouterr().err

    def test_a_file_of_another_area_is_refused(self, capsys, tmp_path):
        rows = [{**row, "area": "retrieval"} for row in calibration_set()]
        path = _write_set(tmp_path, rows)
        assert ex.main(["--file", str(path)]) == 1

    def test_a_file_with_no_version_needs_an_out_name(self, capsys, tmp_path):
        path = _write_set(tmp_path, calibration_set(), name="draft.jsonl")
        assert ex.main(["--file", str(path)]) == 1
        assert "--out" in capsys.readouterr().err
        assert ex.main(["--file", str(path), "--out", str(tmp_path / "o.csv")]) == 0

    def test_a_folder_that_cannot_be_written_exits_one(self, capsys, tmp_path):
        path = _write_set(tmp_path, calibration_set())
        out = tmp_path / "no-such-folder" / "r.csv"
        assert ex.main(["--file", str(path), "--out", str(out)]) == 1
        assert "Cannot write" in capsys.readouterr().err
