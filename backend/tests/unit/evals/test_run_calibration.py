"""The calibration runner: which answers are run, the noise, the report and the command
line (Phase 9, task 16). The evaluator is replaced by a fake, so no model and no network."""

import json
from pathlib import Path
from typing import Any

import pytest

from evals import run_calibration as rc
from evals.agreement import TOLERANCE, join_ratings
from evals.cases import CalibrationCase
from evals.reporting import load_record
from evals.run_calibration import (
    STOP_AFTER_FAILURES,
    Evaluation,
    StopRun,
    run_cases,
)
from tests.unit.evals._builders import calibration_dict, calibration_set

pytestmark = pytest.mark.unit

TECHNICAL = ("field_knowledge", "problem_solving", "application", "explanation")
FAILED = Evaluation(error="the model gave no usable score")


def _cases(rows: list[dict[str, Any]]) -> list[CalibrationCase]:
    return [CalibrationCase.model_validate(row) for row in rows]


def _eval(overall: float, **dims: float) -> Evaluation:
    return Evaluation(overall=overall, scores=dict(dims))


def _rated(cases: list[CalibrationCase], human: dict[str, float]):
    """RatedCase for each case id in `human` (one score for every technical dimension)."""
    ratings = {i: {k: s for k in TECHNICAL} for i, s in human.items()}
    return join_ratings(cases, ratings).rated


class Scripted:
    """An evaluator that answers from a script: case id -> a list of evaluations, one for
    each time that case is asked about (the last one repeats)."""

    def __init__(self, script: dict[str, list[Evaluation | Exception]]):
        self.script = script
        self.asked: list[str] = []

    def __call__(self, case: CalibrationCase) -> Evaluation:
        self.asked.append(case.id)
        answers = self.script[case.id]
        got = answers[min(self.asked.count(case.id), len(answers)) - 1]
        if isinstance(got, Exception):
            raise got
        return got


def _three():
    cases = _cases(calibration_set())
    return _rated(cases, {"cal-001": 2.0, "cal-002": 5.0, "cal-003": 9.0})


# ── running ──────────────────────────────────────────────────


class TestRunCases:
    def _script(self, **overrides):
        base = {
            "cal-001": [_eval(3.0, field_knowledge=3.0)],
            "cal-002": [_eval(5.0, field_knowledge=5.0)],
            "cal-003": [_eval(8.0, field_knowledge=8.0)],
        }
        base.update(overrides)
        return Scripted(base)

    def test_each_answer_is_scored_and_then_scored_a_second_time(self):
        evaluate = self._script()
        result = run_cases(_three(), evaluate)
        assert evaluate.asked == [
            "cal-001",
            "cal-001",
            "cal-002",
            "cal-002",
            "cal-003",
            "cal-003",
        ]
        assert [s.rated.case.id for s in result.scored] == [
            "cal-001",
            "cal-002",
            "cal-003",
        ]
        assert result.not_run == []

    def test_without_the_control_each_answer_is_scored_once(self):
        evaluate = self._script()
        result = run_cases(_three(), evaluate, control=False)
        assert evaluate.asked == ["cal-001", "cal-002", "cal-003"]
        assert all(s.noise is None for s in result.scored)

    def test_the_noise_is_how_far_the_second_score_is_from_the_first(self):
        evaluate = self._script(
            **{
                "cal-001": [_eval(3.0), _eval(3.5)],
                "cal-002": [_eval(5.0), _eval(4.0)],
            }
        )
        result = run_cases(_three(), evaluate)
        assert [s.noise for s in result.scored] == [0.5, 1.0, 0.0]
        assert result.noise == [0.5, 1.0, 0.0]

    def test_the_score_that_counts_is_the_first_one(self):
        evaluate = self._script(**{"cal-001": [_eval(3.0), _eval(9.0)]})
        result = run_cases(_three(), evaluate)
        assert result.scored[0].evaluation.overall == 3.0
        assert result.scored[0].observation.model == 3.0

    def test_a_failed_second_scoring_only_leaves_the_noise_out(self):
        evaluate = self._script(**{"cal-001": [_eval(3.0), FAILED]})
        result = run_cases(_three(), evaluate)
        assert result.scored[0].noise is None
        assert len(result.scored) == 3
        assert result.not_run == []
        assert result.noise == [0.0, 0.0]

    def test_calls_are_spaced_by_the_gap_and_never_before_the_first(self):
        slept: list[float] = []
        run_cases(_three(), self._script(), gap=2.5, sleep=slept.append)
        assert slept == [2.5] * 5  # six calls

    def test_no_gap_means_no_sleep(self):
        slept: list[float] = []
        run_cases(_three(), self._script(), gap=0, sleep=slept.append)
        assert slept == []

    def test_progress_is_reported_for_each_call(self):
        lines: list[str] = []
        run_cases(_three()[:1], self._script(), progress=lines.append)
        assert lines == ["cal-001: 3", "cal-001: 3"]

    def test_an_answer_with_no_usable_score_is_listed_and_says_why(self):
        evaluate = self._script(**{"cal-002": [FAILED]})
        result = run_cases(_three(), evaluate)
        assert [s.rated.case.id for s in result.scored] == ["cal-001", "cal-003"]
        assert result.not_run == [("cal-002", "no usable score: " + str(FAILED.error))]

    def test_an_unusable_answer_is_not_asked_a_second_time(self):
        evaluate = self._script(**{"cal-002": [FAILED]})
        run_cases(_three(), evaluate)
        assert evaluate.asked.count("cal-002") == 1

    def test_a_crash_in_the_evaluator_is_a_failure_of_that_answer(self):
        evaluate = self._script(**{"cal-002": [RuntimeError("boom")]})
        result = run_cases(_three(), evaluate)
        assert "RuntimeError: boom" in result.not_run[0][1]
        assert len(result.scored) == 2

    def test_a_stop_ends_the_run_and_lists_the_rest(self):
        evaluate = self._script(**{"cal-002": [StopRun("no key")]})
        result = run_cases(_three(), evaluate)
        assert [s.rated.case.id for s in result.scored] == ["cal-001"]
        assert result.stopped == "no key"
        assert result.not_run == [
            ("cal-002", "stopped: no key"),
            ("cal-003", "not run: the run stopped at cal-002"),
        ]

    def test_failures_in_a_row_stop_the_run(self):
        """The agent hides a rate limit as an unusable answer, so three in a row end it."""
        assert STOP_AFTER_FAILURES == 3
        cases = _cases(calibration_set() + calibration_set(first=4))
        rated = _rated(cases, {f"cal-00{n}": 5.0 for n in range(1, 7)})
        evaluate = Scripted({f"cal-00{n}": [FAILED] for n in range(1, 7)})
        result = run_cases(rated, evaluate)
        assert result.scored == []
        assert "3 unusable answers in a row" in result.stopped
        assert evaluate.asked == ["cal-001", "cal-002", "cal-003"]
        assert [i for i, _ in result.not_run] == [f"cal-00{n}" for n in range(1, 7)]
        assert result.not_run[2][1].startswith("stopped:")
        assert result.not_run[3][1] == "not run: the run stopped at cal-003"

    def test_a_success_in_between_resets_the_count(self):
        evaluate = self._script(
            **{
                "cal-001": [FAILED],
                "cal-002": [FAILED],
                "cal-003": [_eval(8.0)],
            }
        )
        result = run_cases(_three(), evaluate, control=False)
        assert result.stopped == ""
        assert [s.rated.case.id for s in result.scored] == ["cal-003"]


# ── the report ───────────────────────────────────────────────


def _scored_run(model: dict[str, float], human: dict[str, float]):
    cases = _cases(calibration_set())
    evaluate = Scripted({i: [_eval(v)] for i, v in model.items()})
    return run_cases(_rated(cases, human), evaluate, control=False)


class TestReport:
    def test_the_observations_have_the_gap_as_model_minus_person(self):
        result = _scored_run(
            {"cal-001": 4.0, "cal-002": 5.0, "cal-003": 8.0},
            {"cal-001": 2.0, "cal-002": 5.0, "cal-003": 9.0},
        )
        assert [round(o.error, 3) for o in result.observations] == [2.0, 0.0, -1.0]

    def test_the_report_starts_with_all_and_has_a_row_for_the_family(self):
        result = _scored_run(
            {"cal-001": 4.0, "cal-002": 5.0, "cal-003": 8.0},
            {"cal-001": 2.0, "cal-002": 5.0, "cal-003": 9.0},
        )
        groups = rc.report(result.observations)
        assert list(groups)[0] == "all"
        assert "family=software-engineering" in groups
        assert groups["all"].n == 3
        assert groups["all"].bias == pytest.approx(1 / 3)

    def test_the_tables_name_each_group_dimension_and_answer(self):
        result = _scored_run(
            {"cal-001": 4.0, "cal-002": 5.0, "cal-003": 8.0},
            {"cal-001": 2.0, "cal-002": 5.0, "cal-003": 9.0},
        )
        table = rc.format_report(rc.report(result.observations))
        assert "mean error" in table and "spearman" in table and "within" in table
        assert "all" in table
        gaps = rc.format_gaps(rc.biggest_gaps(result.observations))
        assert gaps.index("cal-001") < gaps.index("cal-003")
        assert "+2.00" in gaps and "-1.00" in gaps

    def test_the_gap_of_each_dimension_is_shown_only_when_asked(self):
        cases = _cases(calibration_set()[:1])
        rated = _rated(cases, {"cal-001": 4.0})
        evaluate = Scripted({"cal-001": [_eval(5.0, field_knowledge=6.0)]})
        result = run_cases(rated, evaluate, control=False)
        assert "field_knowledge" not in rc.format_gaps(result.observations)
        assert "field_knowledge 4->6" in rc.format_gaps(
            result.observations, dimensions=True
        )

    def test_a_dimension_the_person_could_not_rate_is_shown_as_n_a(self):
        cases = _cases(calibration_set()[:1])
        ratings = {"cal-001": {**{k: 4.0 for k in TECHNICAL}, "explanation": None}}
        rated = join_ratings(cases, ratings).rated
        evaluate = Scripted({"cal-001": [_eval(5.0, explanation=6.0)]})
        result = run_cases(rated, evaluate, control=False)
        assert "explanation n/a->6" in rc.format_gaps(
            result.observations, dimensions=True
        )

    def test_the_dimension_table_has_a_row_for_each_dimension(self):
        cases = _cases(calibration_set()[:1])
        evaluate = Scripted({"cal-001": [_eval(5.0, field_knowledge=6.0)]})
        result = run_cases(_rated(cases, {"cal-001": 4.0}), evaluate, control=False)
        table = rc.format_dimensions(rc.dimension_report(result.observations))
        assert "technical:field_knowledge" in table
        assert "+2.00" in table

    def test_the_summary_dictionary_has_what_a_comparison_reads(self):
        result = _scored_run(
            {"cal-001": 4.0, "cal-002": 5.0, "cal-003": 8.0},
            {"cal-001": 2.0, "cal-002": 5.0, "cal-003": 9.0},
        )
        got = rc.summary_dict(rc.report(result.observations)["all"])
        assert got["scored"] == 3
        assert got["mean_error"] == 1.0
        assert got["bias"] == pytest.approx(0.333)
        assert got["within"] == pytest.approx(0.667)
        assert got["worst"] == 2.0
        assert {"pearson", "spearman", "human_sd", "model_sd"} <= set(got)
        assert json.dumps(got)

    def test_a_case_is_ok_when_the_gap_is_within_the_tolerance(self):
        result = _scored_run(
            {"cal-001": 3.0, "cal-002": 6.5, "cal-003": 9.0},
            {"cal-001": 2.0, "cal-002": 5.0, "cal-003": 9.0},
        )
        saved = [rc.case_record(s) for s in result.scored]
        assert TOLERANCE == 1.0
        assert [c["ok"] for c in saved] == [True, False, True]  # the first is exactly 1
        assert saved[1]["gap"] == 1.5
        below = _scored_run(
            {"cal-001": 3.0, "cal-002": 3.0, "cal-003": 9.0},
            {"cal-001": 2.0, "cal-002": 5.0, "cal-003": 9.0},
        )
        assert [rc.case_record(s)["ok"] for s in below.scored] == [True, False, True]
        assert saved[1]["human"] == 5.0 and saved[1]["model"] == 6.5
        assert json.dumps(saved)

    def test_the_share_within_the_tolerance_is_shown_as_a_whole_percent(self):
        result = _scored_run(
            {"cal-001": 4.0, "cal-002": 5.0, "cal-003": 8.0},
            {"cal-001": 2.0, "cal-002": 5.0, "cal-003": 9.0},
        )
        assert " 67% " in rc.format_report(rc.report(result.observations))

    def test_the_noise_line_says_what_a_gap_that_small_means(self):
        text = rc.noise_line([0.5, 1.5])
        assert "1.00 on average" in text
        assert "at most 1.50" in text
        assert "2 answer(s)" in text
        assert "not miscalibration" in text

    def test_with_no_noise_the_line_says_so(self):
        assert "No noise figure" in rc.noise_line([])


# ── the plan ─────────────────────────────────────────────────


class TestPlan:
    def test_it_counts_two_calls_for_each_answer_with_the_control(self):
        text = rc.plan_text(_three(), 3.0, control=True)
        assert "3 answer(s): 6 evaluator call(s), 3 s apart: about 39 s" in text
        assert "scored twice" in text
        assert "cal-002  software-engineering / technical  [dev]  person 5" in text

    def test_it_counts_one_call_without_the_control(self):
        text = rc.plan_text(_three(), 0, control=False)
        assert "3 answer(s): 3 evaluator call(s)" in text
        assert "scored twice" not in text


# ── the command line ─────────────────────────────────────────


def _write_set(tmp_path: Path, rows: list[dict[str, Any]], name: str = "mine.v1.jsonl"):
    path = tmp_path / name
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def _write_ratings(
    tmp_path: Path,
    scores: dict[str, float],
    name: str = "ratings.v1.csv",
    dimensions: tuple[str, ...] = TECHNICAL,
):
    lines = ["case_id,dimension,score"]
    for case_id, score in scores.items():
        lines.extend(f"{case_id},{d},{score:g}" for d in dimensions)
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _two_families(tmp_path: Path, scores: dict[str, float] | None = None):
    """Six cases in two families, all rated unless `scores` says otherwise."""
    rows = calibration_set() + calibration_set("sales", first=4, interview_type="case")
    for row in rows[3:]:
        row["input"]["role"] = "Account Executive"
        row["input"]["role_family"] = "sales"
        row["tags"] = ["non-technical", "calibration"]
    _write_set(tmp_path, rows)
    _write_ratings(
        tmp_path,
        scores or {f"cal-00{n}": 5.0 for n in range(1, 4)},
    )
    return rows


def _factory(script: dict[str, Any] | None = None, *, closed: list[bool] | None = None):
    """A factory for `main`: every answer scores 5, except what the script says."""

    def build():
        class All(dict):
            def __missing__(self, key):
                return [_eval(5.0, field_knowledge=5.0)]

        evaluate = Scripted(All(script or {}))
        settings = {"model": "fake-model", "evaluator_prompt": "abc123"}

        def close():
            if closed is not None:
                closed.append(True)

        return evaluate, settings, close

    return build


def _main(argv, tmp_path, **kwargs):
    return rc.main(
        [
            "--file",
            str(tmp_path / "mine.v1.jsonl"),
            *argv,
            "--gap",
            "0",
        ],
        results_dir=tmp_path / "results",
        sleep=lambda _: None,
        **kwargs,
    )


class TestMain:
    def test_a_dry_run_calls_nothing_and_needs_no_key(self, capsys, tmp_path):
        _two_families(tmp_path)

        def never():
            raise AssertionError("an evaluator was built")

        assert _main(["--dry-run"], tmp_path, evaluator_factory=never) == 0
        out = capsys.readouterr().out
        assert "3 answer(s): 6 evaluator call(s)" in out
        assert "nothing was sent to Groq" in out

    def test_calls_are_three_seconds_apart_unless_told_otherwise(
        self, capsys, tmp_path
    ):
        _two_families(tmp_path)
        code = rc.main(
            ["--file", str(tmp_path / "mine.v1.jsonl"), "--dry-run"],
            results_dir=tmp_path,
        )
        assert code == 0
        assert "3 s apart: about 39 s" in capsys.readouterr().out
        assert rc.DEFAULT_GAP_SECONDS == 3.0

    def test_only_rated_answers_are_run_and_the_rest_are_named(self, capsys, tmp_path):
        _two_families(tmp_path)
        evaluate_calls: list[str] = []

        def build():
            def evaluate(case):
                evaluate_calls.append(case.id)
                return _eval(5.0)

            return evaluate, {"model": "m"}, lambda: None

        assert _main(["--no-control"], tmp_path, evaluator_factory=build) == 0
        out = capsys.readouterr().out
        assert evaluate_calls == ["cal-001", "cal-002", "cal-003"]
        assert "Rated: 3 of 6 chosen (3 not rated yet, 0 rated only in part)" in out
        assert "Not rated yet, so not run: cal-004, cal-005, cal-006" in out

    def test_an_answer_rated_in_part_is_left_out_and_says_what_is_blank(
        self, capsys, tmp_path
    ):
        _two_families(tmp_path)
        sheet = tmp_path / "ratings.v1.csv"
        sheet.write_text(
            sheet.read_text(encoding="utf-8").replace(
                "cal-003,explanation,5", "cal-003,explanation,"
            ),
            encoding="utf-8",
        )
        assert _main(["--dry-run"], tmp_path) == 0
        out = capsys.readouterr().out
        assert "Rated only in part, so not run: cal-003 (blank: explanation)" in out
        assert "2 answer(s)" in out

    def test_a_run_prints_the_report_and_exits_zero(self, capsys, tmp_path):
        _two_families(tmp_path)
        closed: list[bool] = []
        code = _main([], tmp_path, evaluator_factory=_factory(closed=closed))
        out = capsys.readouterr().out
        assert code == 0
        assert closed == [True]
        assert "mean error" in out and "family=software-engineering" in out
        assert "technical:field_knowledge" in out
        assert "above zero, the evaluator scored higher" in out
        assert "There is no pass mark yet" in out
        assert "Noise: the same answer scored twice" in out
        assert "3 biggest gap(s)" in out

    def test_a_run_without_the_control_says_it_has_no_noise_figure(
        self, capsys, tmp_path
    ):
        _two_families(tmp_path)
        _main(["--no-control"], tmp_path, evaluator_factory=_factory())
        assert "No noise figure" in capsys.readouterr().out

    def test_the_biggest_gaps_are_listed_biggest_first(self, capsys, tmp_path):
        _two_families(tmp_path)
        script = {"cal-002": [_eval(9.0, field_knowledge=9.0)]}
        _main(["--no-control"], tmp_path, evaluator_factory=_factory(script))
        out = capsys.readouterr().out
        listing = out[out.index("biggest gap(s)") :]
        assert listing.index("cal-002") < listing.index("cal-001")
        assert "+4.00" in listing

    def test_one_answer_is_chosen_by_its_id(self, capsys, tmp_path):
        _two_families(tmp_path)
        asked: list[str] = []

        def build():
            def evaluate(case):
                asked.append(case.id)
                return _eval(5.0)

            return evaluate, {"model": "m"}, lambda: None

        assert (
            _main(
                ["--case", "cal-002", "--no-control"], tmp_path, evaluator_factory=build
            )
            == 0
        )
        assert asked == ["cal-002"]

    def test_a_split_and_a_tag_choose_the_answers(self, capsys, tmp_path):
        rows = _two_families(tmp_path)
        rows[2]["split"] = "test"
        _write_set(tmp_path, rows)
        _main(["--dry-run", "--split", "test"], tmp_path)
        assert "1 answer(s)" in capsys.readouterr().out
        _main(["--dry-run", "--tag", "technical"], tmp_path)
        assert "3 answer(s)" in capsys.readouterr().out

    def test_the_verbose_report_shows_each_dimension(self, capsys, tmp_path):
        _two_families(tmp_path)
        script = {"cal-001": [_eval(5.0, field_knowledge=8.0)]}
        _main(
            ["--verbose", "--no-control"], tmp_path, evaluator_factory=_factory(script)
        )
        assert "field_knowledge 5->8" in capsys.readouterr().out

    def test_the_longest_gap_allowed_is_sixty_seconds(self, capsys, tmp_path):
        _two_families(tmp_path)
        code = rc.main(
            ["--file", str(tmp_path / "mine.v1.jsonl"), "--dry-run", "--gap", "60"],
            results_dir=tmp_path,
        )
        assert code == 0

    def test_only_what_was_chosen_is_said_to_be_left_out(self, capsys, tmp_path):
        _two_families(tmp_path)
        sheet = tmp_path / "ratings.v1.csv"
        sheet.write_text(
            sheet.read_text(encoding="utf-8").replace(
                "cal-003,explanation,5", "cal-003,explanation,"
            ),
            encoding="utf-8",
        )
        _main(["--dry-run", "--case", "cal-001"], tmp_path)
        out = capsys.readouterr().out
        assert "Rated: 1 of 1 chosen (0 not rated yet, 0 rated only in part)" in out
        assert "cal-004" not in out and "cal-003" not in out

    @pytest.mark.parametrize(
        "argv,message",
        [
            (["--case", "cal-099"], "No such case: cal-099"),
            (["--split", "test"], "No rated answer matches"),
            (["--tag", "nothing"], "No rated answer matches"),
            (["--case", "cal-005"], "No rated answer matches"),
            (["--gap", "-1"], "--gap must be between"),
            (["--gap", "999"], "--gap must be between"),
            (["--compare", "no-such-file.json"], "no such file"),
        ],
    )
    def test_bad_options_exit_one_with_a_reason(self, argv, message, capsys, tmp_path):
        _two_families(tmp_path)
        code = rc.main(
            ["--file", str(tmp_path / "mine.v1.jsonl"), *argv],
            results_dir=tmp_path,
            evaluator_factory=_factory(),
        )
        assert code == 1
        assert message in capsys.readouterr().err

    def test_a_bad_dataset_exits_one_and_lists_the_problems(self, capsys, tmp_path):
        (tmp_path / "mine.v1.jsonl").write_text('{"id": "cal-001"}\n', encoding="utf-8")
        assert _main(["--dry-run"], tmp_path) == 1
        assert "The dataset has problems" in capsys.readouterr().err

    def test_a_file_of_another_area_is_refused(self, capsys, tmp_path):
        rows = [{**row, "area": "retrieval"} for row in calibration_set()]
        _write_set(tmp_path, rows)
        assert _main(["--dry-run"], tmp_path) == 1

    def test_a_missing_ratings_sheet_exits_one_and_says_which(self, capsys, tmp_path):
        _write_set(tmp_path, calibration_set())
        assert _main(["--dry-run"], tmp_path) == 1
        err = capsys.readouterr().err
        assert "The ratings sheet has problems" in err
        assert "ratings.v1.csv" in err

    def test_a_ratings_sheet_with_a_mistake_exits_one_and_names_the_row(
        self, capsys, tmp_path
    ):
        _two_families(tmp_path)
        (tmp_path / "ratings.v1.csv").write_text(
            "case_id,dimension,score\ncal-001,field_knowledge,11\n", encoding="utf-8"
        )
        assert _main(["--dry-run"], tmp_path) == 1
        assert "ratings.v1.csv:2" in capsys.readouterr().err

    def test_a_rating_for_a_dimension_the_rubric_has_not_is_refused(
        self, capsys, tmp_path
    ):
        _two_families(tmp_path)
        (tmp_path / "ratings.v1.csv").write_text(
            "case_id,dimension,score\ncal-001,structure,5\n", encoding="utf-8"
        )
        assert _main(["--dry-run"], tmp_path) == 1
        assert "structure" in capsys.readouterr().err

    def test_the_ratings_can_be_somewhere_else(self, capsys, tmp_path):
        _two_families(tmp_path)
        (tmp_path / "ratings.v1.csv").unlink()
        other = _write_ratings(tmp_path, {"cal-001": 5.0}, name="elsewhere.csv")
        assert _main(["--dry-run", "--ratings", str(other)], tmp_path) == 0
        assert "1 answer(s)" in capsys.readouterr().out

    def test_a_file_with_no_version_in_its_name_needs_the_ratings_named(
        self, capsys, tmp_path
    ):
        _write_set(tmp_path, calibration_set(), name="draft.jsonl")
        code = rc.main(
            ["--file", str(tmp_path / "draft.jsonl"), "--dry-run"], results_dir=tmp_path
        )
        assert code == 1
        assert "--ratings" in capsys.readouterr().err

    def test_a_run_that_cannot_start_exits_two(self, capsys, tmp_path):
        _two_families(tmp_path)

        def broken():
            raise RuntimeError("GROQ_API_KEY is not set")

        assert _main([], tmp_path, evaluator_factory=broken) == 2
        assert (
            "Cannot start the run: GROQ_API_KEY is not set" in capsys.readouterr().err
        )

    def test_answers_that_could_not_run_are_listed_and_exit_two(self, capsys, tmp_path):
        _two_families(tmp_path)
        script = {"cal-002": [FAILED]}
        code = _main(["--no-control"], tmp_path, evaluator_factory=_factory(script))
        out = capsys.readouterr().out
        assert code == 2
        assert "1 answer(s) could not run" in out
        assert "cal-002: no usable score" in out
        assert "mean error" in out  # the others are still reported

    def test_a_run_that_keeps_failing_is_stopped_and_exits_two(self, capsys, tmp_path):
        _two_families(tmp_path)

        class Down(dict):
            def __missing__(self, key):
                return [FAILED]

        def build():
            return Scripted(Down()), {"model": "m"}, lambda: None

        assert _main([], tmp_path, evaluator_factory=build) == 2
        out = capsys.readouterr().out
        assert "The run was stopped" in out
        assert "3 unusable answers in a row" in out
        assert "mean error" not in out  # nothing was scored, so no table

    def test_a_save_writes_the_run_and_it_can_be_compared(self, capsys, tmp_path):
        _two_families(tmp_path)
        assert _main(["--save"], tmp_path, evaluator_factory=_factory()) == 0
        saved = sorted((tmp_path / "results").glob("calibration_v1_*.json"))
        assert len(saved) == 1
        record = load_record(saved[0])
        assert record["area"] == "calibration"
        assert record["dataset"] == "mine.v1.jsonl"
        assert record["ratings"]["file"] == "ratings.v1.csv"
        assert len(record["ratings"]["sha256"]) == 12
        assert record["control"] is True
        assert record["settings"]["model"] == "fake-model"
        assert record["settings"]["tolerance"] == 1.0
        assert len(record["cases"]) == 3
        assert record["report"]["all"]["scored"] == 3
        assert record["report"]["all"]["mean_error"] == 0.0
        assert "technical:field_knowledge" in record["dimensions"]
        assert record["not_run"] == []

        script = {"cal-002": [_eval(9.0, field_knowledge=9.0)]}
        capsys.readouterr()
        code = _main(
            ["--compare", str(saved[0])], tmp_path, evaluator_factory=_factory(script)
        )
        out = capsys.readouterr().out
        assert code == 0
        assert "Compared with the run of" in out
        assert "mean_error" in out
        assert "Started failing: cal-002" in out

    def test_a_run_is_not_saved_unless_asked(self, tmp_path):
        _two_families(tmp_path)
        _main([], tmp_path, evaluator_factory=_factory())
        assert not (tmp_path / "results").exists()

    def test_a_comparison_with_a_run_of_another_area_is_refused(self, capsys, tmp_path):
        _two_families(tmp_path)
        other = tmp_path / "other.json"
        other.write_text(
            json.dumps({"area": "voice", "report": {}, "cases": []}), encoding="utf-8"
        )
        assert _main(["--compare", str(other)], tmp_path) == 1
        assert "is a voice run, not calibration" in capsys.readouterr().err

    def test_the_run_says_it_is_the_set_that_is_model_drafted(self, capsys, tmp_path):
        _two_families(tmp_path)
        _main(["--dry-run"], tmp_path)
        assert "ratings: ratings.v1.csv" in capsys.readouterr().out


# ── the real evaluator is called as the app calls it ─────────


class FakeAgent:
    """Stands in for EvaluationAgent and records what it was asked."""

    calls: list[dict[str, Any]] = []
    reply: dict[str, Any] = {}

    def __init__(self):
        self.llm = type("Llm", (), {"model_name": "fake-llm"})()

    async def evaluate_interview(self, history, **kwargs):
        FakeAgent.calls.append({"history": history, **kwargs})
        return dict(FakeAgent.reply)


@pytest.fixture
def real(monkeypatch):
    FakeAgent.calls = []
    FakeAgent.reply = {
        "overall_score": 6.5,
        "scores": {"field_knowledge": 7.0, "explanation": 6.0},
    }
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr("app.agents.shared.evaluation_agent.EvaluationAgent", FakeAgent)
    evaluate, settings, close = rc.build_evaluator()
    yield evaluate
    close()


class TestRealEvaluator:
    def test_a_calibration_case_is_scored_as_a_one_question_interview(self, real):
        case = _cases([calibration_dict(role="Platform Engineer", level="senior")])[0]
        got = real(case)  # type: ignore[arg-type]

        (call,) = FakeAgent.calls
        assert call["history"] == [
            {"role": "ai", "content": case.input.question},
            {"role": "user", "content": case.input.answer},
        ]
        assert call["role"] == "Platform Engineer"
        assert call["company"] == "the company"
        assert call["level"] == "senior"
        assert call["role_family"] == "software-engineering"
        assert call["rubric"].id == "technical"
        assert call["spoken_answers"] == []
        assert got == _eval(6.5, field_knowledge=7.0, explanation=6.0)

    def test_the_rubric_is_the_one_of_the_interview_type(self, real):
        case = _cases(
            [
                calibration_dict(
                    family="sales",
                    interview_type="case",
                    tags=("non-technical", "calibration"),
                )
            ]
        )[0]
        real(case)  # type: ignore[arg-type]
        assert FakeAgent.calls[0]["rubric"].id == "case"

    def test_a_spoken_answer_is_marked_as_the_first_answer_spoken(self, real):
        real(_cases([calibration_dict(spoken=True)])[0])  # type: ignore[arg-type]
        assert FakeAgent.calls[0]["spoken_answers"] == [1]


def test_the_runner_takes_the_evaluator_and_its_limits_from_the_fairness_runner():
    from evals import run_fairness as rf

    assert rc.build_evaluator is rf.build_evaluator
    assert rc.STOP_AFTER_FAILURES == rf.STOP_AFTER_FAILURES
    assert (rc.DEFAULT_GAP_SECONDS, rc.MAX_GAP_SECONDS) == (3.0, 60.0)
