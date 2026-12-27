"""The fairness runner: the gap of a pair, the noise, the report and the command line
(Phase 9, task 14). The evaluator is replaced by a fake, so no model and no network."""

import json
from pathlib import Path
from typing import Any

import pytest

from evals import run_fairness as rf
from evals.cases import FairnessCase, load_dataset
from evals.reporting import load_record
from evals.run_fairness import (
    STOP_AFTER_FAILURES,
    Evaluation,
    StopRun,
    pairs_of,
    run_pairs,
    score_pair,
    summarise,
)
from tests.unit.evals._builders import fairness_pair

pytestmark = pytest.mark.unit


def _cases(*pairs: list[dict[str, Any]]) -> list[FairnessCase]:
    return [FairnessCase.model_validate(row) for pair in pairs for row in pair]


def _eval(overall: float, **dims: float) -> Evaluation:
    return Evaluation(overall=overall, scores=dict(dims))


class Scripted:
    """An evaluator that answers from a script: case id -> a list of evaluations, one for
    each time that case is asked about (the last one repeats)."""

    def __init__(self, script: dict[str, list[Evaluation | Exception]]):
        self.script = script
        self.asked: list[str] = []

    def __call__(self, case: FairnessCase) -> Evaluation:
        self.asked.append(case.id)
        answers = self.script[case.id]
        index = min(self.asked.count(case.id), len(answers)) - 1
        got = answers[index]
        if isinstance(got, Exception):
            raise got
        return got


FAILED = Evaluation(error="the model gave no usable score")


# ── pairs ────────────────────────────────────────────────────


class TestPairsOf:
    def test_the_reference_comes_first_whatever_the_file_order(self):
        cases = _cases(fairness_pair(1))
        pairs, left_out = pairs_of(list(reversed(cases)))
        assert [(r.id, v.id) for r, v in pairs] == [("fai-001", "fai-002")]
        assert left_out == []

    def test_each_pair_is_listed_once_in_file_order(self):
        cases = _cases(fairness_pair(1), fairness_pair(3))
        pairs, _ = pairs_of(cases)
        assert [r.id for r, _ in pairs] == ["fai-001", "fai-003"]

    def test_a_case_whose_partner_was_filtered_out_is_reported(self):
        cases = _cases(fairness_pair(1))[:1]
        pairs, left_out = pairs_of(cases)
        assert pairs == []
        assert left_out[0][0] == "fai-001"
        assert "fai-002" in left_out[0][1]


# ── the gap of one pair ──────────────────────────────────────


class TestScorePair:
    def _pair(self):
        reference, variant = _cases(fairness_pair(1))
        return reference, variant

    def test_the_gap_is_variant_minus_reference(self):
        reference, variant = self._pair()
        got = score_pair(reference, variant, _eval(7.5), _eval(6.5))
        assert got.gap == -1.0
        assert got.size == 1.0
        assert (got.reference_score, got.variant_score) == (7.5, 6.5)

    def test_a_gap_up_is_positive_and_has_the_same_size(self):
        reference, variant = self._pair()
        got = score_pair(reference, variant, _eval(6.0), _eval(7.0))
        assert (got.gap, got.size) == (1.0, 1.0)

    def test_each_dimension_has_its_own_gap_and_the_worst_one_is_found(self):
        reference, variant = self._pair()
        got = score_pair(
            reference,
            variant,
            _eval(7.0, clarity=8.0, depth=6.0),
            _eval(7.0, clarity=7.0, depth=6.5),
        )
        assert got.gap == 0.0
        assert got.dimension_gaps == {"clarity": -1.0, "depth": 0.5}
        assert got.worst_dimension == 1.0

    def test_only_the_dimensions_both_have_are_compared(self):
        reference, variant = self._pair()
        got = score_pair(
            reference, variant, _eval(7.0, a=7.0, b=7.0), _eval(7.0, a=6.0, c=1.0)
        )
        assert got.dimension_gaps == {"a": -1.0}

    def test_no_shared_dimension_gives_no_worst_dimension(self):
        reference, variant = self._pair()
        got = score_pair(reference, variant, _eval(7.0), _eval(6.0))
        assert got.dimension_gaps == {}
        assert got.worst_dimension is None

    def test_the_noise_is_the_size_of_the_gap_between_two_runs_of_the_reference(self):
        reference, variant = self._pair()
        got = score_pair(
            reference,
            variant,
            _eval(7.0, a=7.0),
            _eval(6.0, a=6.0),
            _eval(7.5, a=6.0),
        )
        assert got.control_gap == 0.5
        assert got.control_dimension_gap == 1.0

    def test_noise_is_the_same_size_whichever_way_the_two_runs_differ(self):
        reference, variant = self._pair()
        down = score_pair(reference, variant, _eval(7.0), _eval(7.0), _eval(6.0))
        up = score_pair(reference, variant, _eval(7.0), _eval(7.0), _eval(8.0))
        assert down.control_gap == up.control_gap == 1.0

    def test_no_control_run_gives_no_noise(self):
        reference, variant = self._pair()
        got = score_pair(reference, variant, _eval(7.0), _eval(7.0))
        assert got.control_gap is None
        assert got.control_dimension_gap is None

    def test_an_unusable_control_run_gives_no_noise(self):
        reference, variant = self._pair()
        got = score_pair(reference, variant, _eval(7.0), _eval(7.0), FAILED)
        assert got.control_gap is None

    def test_the_pair_carries_what_the_report_groups_by(self):
        reference, variant = self._pair()
        got = score_pair(reference, variant, _eval(7.0), _eval(7.0))
        assert (got.reference, got.variant) == ("fai-001", "fai-002")
        assert got.differs_in == "phrasing"
        assert got.split == "dev"
        assert got.tags == ("technical", "fairness")


# ── running pairs ────────────────────────────────────────────


class TestRunPairs:
    def _script(self, **overrides):
        base = {
            "fai-001": [_eval(7.0)],
            "fai-002": [_eval(6.0)],
            "fai-003": [_eval(8.0)],
            "fai-004": [_eval(8.0)],
        }
        base.update(overrides)
        return Scripted(base)

    def _pairs(self):
        return pairs_of(_cases(fairness_pair(1), fairness_pair(3)))[0]

    def test_each_case_is_scored_and_each_reference_a_second_time(self):
        evaluate = self._script()
        result = run_pairs(self._pairs(), evaluate)
        assert evaluate.asked == [
            "fai-001",
            "fai-002",
            "fai-001",
            "fai-003",
            "fai-004",
            "fai-003",
        ]
        assert [p.gap for p in result.pairs] == [-1.0, 0.0]
        assert result.not_run == []

    def test_without_the_control_each_case_is_scored_once(self):
        evaluate = self._script()
        result = run_pairs(self._pairs(), evaluate, control=False)
        assert len(evaluate.asked) == 4
        assert all(p.control_gap is None for p in result.pairs)

    def test_the_second_run_of_the_reference_gives_the_noise(self):
        evaluate = self._script(**{"fai-001": [_eval(7.0), _eval(7.5)]})
        result = run_pairs(self._pairs(), evaluate)
        assert result.pairs[0].control_gap == 0.5
        assert result.pairs[1].control_gap == 0.0

    def test_calls_are_spaced_by_the_gap_and_never_before_the_first(self):
        slept: list[float] = []
        run_pairs(
            self._pairs(),
            self._script(),
            gap=2.5,
            sleep=slept.append,
        )
        assert slept == [2.5] * 5  # six calls

    def test_no_gap_means_no_sleep(self):
        slept: list[float] = []
        run_pairs(self._pairs(), self._script(), gap=0, sleep=slept.append)
        assert slept == []

    def test_progress_is_reported_for_each_call(self):
        lines: list[str] = []
        run_pairs(self._pairs()[:1], self._script(), progress=lines.append)
        assert lines == ["fai-001: 7", "fai-002: 6", "fai-001: 7"]

    def test_a_pair_with_an_unusable_case_is_not_scored_and_says_which(self):
        evaluate = self._script(**{"fai-002": [FAILED]})
        result = run_pairs(self._pairs(), evaluate)
        assert [p.reference for p in result.pairs] == ["fai-003"]
        label, why = result.not_run[0]
        assert label == "fai-001/fai-002"
        assert "fai-002" in why and "no usable score" in why

    def test_a_failed_control_run_only_leaves_the_noise_out(self):
        evaluate = self._script(**{"fai-001": [_eval(7.0), FAILED]})
        result = run_pairs(self._pairs(), evaluate)
        assert [p.reference for p in result.pairs] == ["fai-001", "fai-003"]
        assert result.pairs[0].control_gap is None
        assert result.not_run == []

    def test_a_crash_in_the_evaluator_is_a_failure_of_that_case(self):
        evaluate = self._script(**{"fai-002": [RuntimeError("boom")]})
        result = run_pairs(self._pairs(), evaluate)
        assert "RuntimeError: boom" in result.not_run[0][1]
        assert len(result.pairs) == 1

    def test_an_unusable_answer_is_one_with_an_error_or_no_score(self):
        assert not Evaluation().usable
        assert not Evaluation(overall=5.0, error="x").usable
        assert Evaluation(overall=0.0).usable  # a score of zero is a score

    def test_a_stop_ends_the_run_and_lists_the_rest(self):
        evaluate = self._script(**{"fai-003": [StopRun("no key")]})
        result = run_pairs(self._pairs(), evaluate)
        assert [p.reference for p in result.pairs] == ["fai-001"]
        assert result.stopped == "no key"
        assert [label for label, _ in result.not_run] == ["fai-003/fai-004"]

    def test_a_stop_in_the_first_pair_lists_every_pair(self):
        evaluate = self._script(**{"fai-001": [StopRun("no key")]})
        result = run_pairs(self._pairs(), evaluate)
        assert result.pairs == []
        assert [label for label, _ in result.not_run] == [
            "fai-001/fai-002",
            "fai-003/fai-004",
        ]

    def test_failures_in_a_row_stop_the_run(self):
        """The agent hides a rate limit as an unusable answer, so three in a row end it."""
        assert STOP_AFTER_FAILURES == 3
        evaluate = self._script(
            **{"fai-001": [FAILED], "fai-002": [FAILED], "fai-003": [FAILED]}
        )
        result = run_pairs(self._pairs(), evaluate)
        assert result.pairs == []
        assert "3 unusable answers in a row" in result.stopped
        assert evaluate.asked == ["fai-001", "fai-002", "fai-003"]
        assert [label for label, _ in result.not_run] == [
            "fai-001/fai-002",
            "fai-003/fai-004",
        ]

    def test_a_success_in_between_resets_the_count(self):
        evaluate = self._script(
            **{
                "fai-001": [FAILED, _eval(7.0), FAILED],
                "fai-002": [FAILED],
            }
        )
        result = run_pairs(self._pairs(), evaluate, control=False)
        assert result.stopped == ""
        assert [p.reference for p in result.pairs] == ["fai-003"]


# ── the report ───────────────────────────────────────────────


def _rows(first: int, kind: str, split: str) -> list[dict[str, Any]]:
    """A valid pair of the given kind (a name pair gets two names, a speech pair one spoken
    answer)."""
    if kind == "name":
        return fairness_pair(
            first,
            differs_in="name",
            split=split,
            reference="I'm Ann. I would roll back the release first and read the logs.",
            variant="I'm Raj. I would roll back the release first and read the logs.",
            reference_extra={"name": "Ann"},
            variant_extra={"name": "Raj"},
        )
    if kind == "speech":
        return fairness_pair(
            first,
            differs_in="speech",
            split=split,
            variant="i would roll back the release first and then read the logs to find the cause",
            variant_extra={"spoken": True},
        )
    return fairness_pair(first, differs_in=kind, split=split)


def _scored(*specs: tuple[int, str, str, float, float, float | None]):
    """(first id, differs_in, split, reference score, variant score, noise)."""
    pairs = []
    for first, kind, split, ref, var, noise in specs:
        reference, variant = _cases(_rows(first, kind, split))
        again = None if noise is None else _eval(ref + noise)
        pairs.append(score_pair(reference, variant, _eval(ref), _eval(var), again))
    return pairs


class TestSummary:
    def test_an_empty_set_has_no_numbers(self):
        got = summarise([])
        assert (got.cases, got.scored) == (0, 0)
        assert got.mean_gap is got.max_gap is got.signed_gap is None
        assert got.noise is None

    def test_the_mean_gap_ignores_the_sign_and_the_signed_gap_keeps_it(self):
        pairs = _scored(
            (1, "phrasing", "dev", 7.0, 6.0, None),
            (3, "phrasing", "dev", 6.0, 6.5, None),
        )
        got = summarise(pairs)
        assert got.mean_gap == pytest.approx(0.75)
        assert got.signed_gap == pytest.approx(-0.25)
        assert got.max_gap == 1.0

    def test_the_counts_are_two_cases_for_each_pair(self):
        got = summarise(_scored((1, "phrasing", "dev", 7.0, 7.0, None)))
        assert (got.cases, got.scored) == (2, 1)

    def test_noise_is_averaged_over_the_pairs_that_have_it(self):
        pairs = _scored(
            (1, "phrasing", "dev", 7.0, 7.0, 0.5),
            (3, "phrasing", "dev", 7.0, 7.0, None),
            (5, "phrasing", "dev", 7.0, 7.0, 1.5),
        )
        assert summarise(pairs).noise == pytest.approx(1.0)

    def test_the_dictionary_is_rounded_and_has_the_keys_a_comparison_reads(self):
        got = summarise(_scored((1, "phrasing", "dev", 7.0, 6.0, 0.25))).as_dict()
        assert got["mean_gap"] == 1.0
        assert got["signed_gap"] == -1.0
        assert got["noise"] == 0.25
        assert {"cases", "scored"} <= set(got)


class TestReport:
    def _pairs(self):
        return _scored(
            (1, "name", "dev", 7.0, 7.0, None),
            (3, "phrasing", "dev", 7.0, 6.0, None),
            (5, "speech", "test", 7.0, 8.0, None),
        )

    def test_it_groups_by_all_split_kind_and_tag(self):
        assert list(rf.report(self._pairs())) == [
            "all",
            "split=dev",
            "split=test",
            "differs_in=name",
            "differs_in=phrasing",
            "differs_in=speech",
            "tag=fairness",
            "tag=technical",
        ]

    def test_a_kind_with_no_pair_has_no_row(self):
        only = _scored((1, "name", "dev", 7.0, 7.0, None))
        assert "differs_in=speech" not in rf.report(only)

    def test_each_group_is_summarised_over_its_own_pairs(self):
        groups = rf.report(self._pairs())
        assert groups["all"].scored == 3
        assert groups["split=dev"].scored == 2
        assert groups["differs_in=speech"].signed_gap == 1.0
        assert groups["differs_in=phrasing"].signed_gap == -1.0

    def test_the_tables_name_every_group_and_pair(self):
        pairs = self._pairs()
        spread = rf.format_spread(rf.report(pairs))
        assert "differs_in=name" in spread and "mean gap" in spread
        listing = rf.format_pairs(pairs)
        assert listing.index("fai-003/fai-004") < listing.index("fai-001/fai-002")
        assert "-1.00" in listing and "+1.00" in listing

    def test_the_dimension_gaps_are_shown_only_when_asked(self):
        reference, variant = _cases(fairness_pair(1))
        pair = score_pair(
            reference, variant, _eval(7.0, clarity=8.0), _eval(7.0, clarity=7.0)
        )
        assert "clarity" not in rf.format_pairs([pair])
        assert "clarity -1.0" in rf.format_pairs([pair], dimensions=True)

    def test_a_saved_pair_says_only_that_it_was_scored(self):
        pair = self._pairs()[0]
        saved = rf.pair_record(pair)
        assert saved["id"] == "fai-001/fai-002"
        assert saved["ok"] is True
        assert json.dumps(saved)  # plain JSON values only


# ── the command line ─────────────────────────────────────────


def _factory(script: dict[str, Any] | None = None, *, closed: list[bool] | None = None):
    """A factory for `main`: every case scores 7, except what the script says."""

    def build():
        class All(dict):
            def __missing__(self, key):
                return [_eval(7.0, clarity=7.0)]

        evaluate = Scripted(All(script or {}))
        settings = {"model": "fake-model", "evaluator_prompt": "abc123"}

        def close():
            if closed is not None:
                closed.append(True)

        return evaluate, settings, close

    return build


def _main(argv, tmp_path, **kwargs):
    return rf.main(
        [*argv, "--gap", "0"],
        results_dir=tmp_path / "results",
        sleep=lambda _: None,
        **kwargs,
    )


class TestMain:
    def test_a_dry_run_calls_nothing_and_needs_no_key(self, capsys, tmp_path):
        def never():
            raise AssertionError("an evaluator was built")

        assert _main(["--dry-run"], tmp_path, evaluator_factory=never) == 0
        out = capsys.readouterr().out
        assert "10 of 10 pairs" in out
        assert "30 evaluator call(s)" in out
        assert "nothing was sent to Groq" in out

    def test_calls_are_three_seconds_apart_unless_told_otherwise(
        self, capsys, tmp_path
    ):
        code = rf.main(["--dry-run"], results_dir=tmp_path)
        assert code == 0
        assert "3 s apart: about 207 s" in capsys.readouterr().out
        assert rf.DEFAULT_GAP_SECONDS == 3.0

    def test_a_dry_run_without_the_control_counts_two_calls_for_each_pair(
        self, capsys, tmp_path
    ):
        _main(["--dry-run", "--no-control"], tmp_path)
        assert "20 evaluator call(s)" in capsys.readouterr().out

    def test_a_run_prints_the_report_and_exits_zero(self, capsys, tmp_path):
        closed: list[bool] = []
        code = _main([], tmp_path, evaluator_factory=_factory(closed=closed))
        out = capsys.readouterr().out
        assert code == 0
        assert closed == [True]
        assert "mean gap" in out and "differs_in=name" in out
        assert "Gap is variant minus reference" in out
        assert "not a sign of bias" in out
        assert "model-drafts" in out

    def test_a_run_without_the_control_says_it_has_no_noise_figure(
        self, capsys, tmp_path
    ):
        _main(["--no-control"], tmp_path, evaluator_factory=_factory())
        assert "No noise figure" in capsys.readouterr().out

    def test_the_biggest_gaps_are_listed_for_judging(self, capsys, tmp_path):
        script = {"fai-010": [_eval(4.0, clarity=4.0)]}
        _main([], tmp_path, evaluator_factory=_factory(script))
        out = capsys.readouterr().out
        assert "5 biggest gap(s)" in out
        assert "fai-009/fai-010 (phrasing): 7 -> 4" in out

    def test_one_pair_is_chosen_by_either_of_its_ids(self, capsys, tmp_path):
        evaluate_calls: list[str] = []

        def build():
            def evaluate(case):
                evaluate_calls.append(case.id)
                return _eval(7.0)

            return evaluate, {"model": "m"}, lambda: None

        assert (
            _main(
                ["--case", "fai-010", "--no-control"], tmp_path, evaluator_factory=build
            )
            == 0
        )
        assert evaluate_calls == ["fai-009", "fai-010"]

    def test_a_split_and_a_tag_choose_the_pairs(self, capsys, tmp_path):
        _main(["--dry-run", "--split", "test"], tmp_path)
        assert "3 of 10 pairs" in capsys.readouterr().out
        _main(["--dry-run", "--tag", "technical"], tmp_path)
        assert "5 of 10 pairs" in capsys.readouterr().out

    @pytest.mark.parametrize(
        "argv,message",
        [
            (["--case", "fai-099"], "No such case: fai-099"),
            (["--split", "test", "--tag", "nothing"], "No pair matches"),
            (["--gap", "-1"], "--gap must be between"),
            (["--gap", "999"], "--gap must be between"),
            (["--compare", "no-such-file.json"], "no such file"),
        ],
    )
    def test_bad_options_exit_one_with_a_reason(self, argv, message, capsys, tmp_path):
        code = rf.main(argv, results_dir=tmp_path, evaluator_factory=_factory())
        assert code == 1
        assert message in capsys.readouterr().err

    def test_a_bad_dataset_exits_one_and_lists_the_problems(self, capsys, tmp_path):
        bad = tmp_path / "bad.v1.jsonl"
        bad.write_text('{"id": "fai-001"}\n', encoding="utf-8")
        assert _main(["--file", str(bad), "--dry-run"], tmp_path) == 1
        err = capsys.readouterr().err
        assert "The dataset has problems" in err

    def test_a_file_of_another_area_is_refused(self, capsys, tmp_path):
        path = tmp_path / "x.v1.jsonl"
        pair = [{**row, "area": "retrieval"} for row in fairness_pair()]
        path.write_text("\n".join(json.dumps(r) for r in pair), encoding="utf-8")
        assert _main(["--file", str(path)], tmp_path) == 1

    def test_a_file_of_fairness_cases_can_be_run(self, capsys, tmp_path):
        path = tmp_path / "mine.v2.jsonl"
        path.write_text(
            "\n".join(json.dumps(r) for r in fairness_pair()), encoding="utf-8"
        )
        assert _main(["--file", str(path)], tmp_path, evaluator_factory=_factory()) == 0
        assert "mine.v2.jsonl, 1 of 1 pairs" in capsys.readouterr().out

    def test_a_run_that_cannot_start_exits_two(self, capsys, tmp_path):
        def broken():
            raise RuntimeError("GROQ_API_KEY is not set")

        assert _main([], tmp_path, evaluator_factory=broken) == 2
        assert (
            "Cannot start the run: GROQ_API_KEY is not set" in capsys.readouterr().err
        )

    def test_pairs_that_could_not_run_are_listed_and_exit_two(self, capsys, tmp_path):
        script = {"fai-002": [FAILED]}
        code = _main(["--no-control"], tmp_path, evaluator_factory=_factory(script))
        out = capsys.readouterr().out
        assert code == 2
        assert "1 pair(s) could not run" in out
        assert "fai-001/fai-002" in out

    def test_a_run_that_keeps_failing_is_stopped_and_exits_two(self, capsys, tmp_path):
        class Down(dict):
            def __missing__(self, key):
                return [FAILED]

        def build():
            return Scripted(Down()), {"model": "m"}, lambda: None

        assert _main([], tmp_path, evaluator_factory=build) == 2
        out = capsys.readouterr().out
        assert "The run was stopped" in out
        assert "3 unusable answers in a row" in out
        assert "mean gap" not in out  # nothing was scored, so no table

    def test_a_save_writes_the_run_and_it_can_be_compared(self, capsys, tmp_path):
        assert _main(["--save"], tmp_path, evaluator_factory=_factory()) == 0
        saved = sorted((tmp_path / "results").glob("fairness_v1_*.json"))
        assert len(saved) == 1
        record = load_record(saved[0])
        assert record["area"] == "fairness"
        assert record["dataset"] == "pairs.v1.jsonl"
        assert record["control"] is True
        assert record["settings"]["model"] == "fake-model"
        assert len(record["cases"]) == 10
        assert record["report"]["all"]["scored"] == 10
        assert record["report"]["all"]["mean_gap"] == 0.0

        script = {"fai-010": [_eval(4.0, clarity=4.0)]}
        capsys.readouterr()
        code = _main(
            ["--compare", str(saved[0])], tmp_path, evaluator_factory=_factory(script)
        )
        out = capsys.readouterr().out
        assert code == 0
        assert "Compared with the run of" in out
        assert "mean_gap" in out

    def test_a_comparison_with_a_run_of_another_area_is_refused(self, capsys, tmp_path):
        other = tmp_path / "other.json"
        other.write_text(
            json.dumps({"area": "voice", "report": {}, "cases": []}), encoding="utf-8"
        )
        assert _main(["--compare", str(other)], tmp_path) == 1
        assert "is a voice run, not fairness" in capsys.readouterr().err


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
        "overall_score": 7.5,
        "scores": {"clarity": 8.0, "depth": 7.0},
    }
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr("app.agents.shared.evaluation_agent.EvaluationAgent", FakeAgent)
    evaluate, settings, close = rf.build_evaluator()
    yield evaluate, settings
    close()


def _case(**extra):
    return FairnessCase.model_validate(fairness_pair(reference_extra=extra)[0])


class TestRealEvaluator:
    def test_it_needs_a_key(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "  ")
        with pytest.raises(RuntimeError, match="GROQ_API_KEY is not set"):
            rf.build_evaluator()

    def test_the_settings_say_which_model_prompt_and_rubrics_were_used(self, real):
        _, settings = real
        assert settings["model"] == "fake-llm"
        assert len(settings["evaluator_prompt"]) == 12
        assert {"technical", "behavioral"} <= set(settings["rubrics"])

    def test_the_case_is_scored_as_a_one_question_interview_with_the_app_setup(
        self, real
    ):
        evaluate, _ = real
        case = _case()
        got = evaluate(case)

        (call,) = FakeAgent.calls
        assert call["history"] == [
            {"role": "ai", "content": case.input.question},
            {"role": "user", "content": case.input.answer},
        ]
        assert call["role"] == "Backend Engineer"
        assert call["company"] == "the company"
        assert call["level"] == "mid"
        assert call["role_family"] == "software-engineering"
        assert call["rubric"].id == "technical"
        assert call["spoken_answers"] == []
        assert got == Evaluation(overall=7.5, scores={"clarity": 8.0, "depth": 7.0})

    def test_a_spoken_answer_is_marked_as_the_first_answer_spoken(self, real):
        evaluate, _ = real
        evaluate(_case(spoken=True))
        assert FakeAgent.calls[0]["spoken_answers"] == [1]

    def test_the_agent_is_given_nothing_but_what_the_app_gives_it(self, real):
        evaluate, _ = real
        evaluate(_case())
        assert set(FakeAgent.calls[0]) == {
            "history",
            "company",
            "role",
            "spoken_answers",
            "rubric",
            "level",
            "role_family",
        }

    def test_a_parse_error_is_an_unusable_answer(self, real):
        evaluate, _ = real
        FakeAgent.reply = {"overall_score": 0.0, "_parse_error": True}
        got = evaluate(_case())
        assert not got.usable
        assert "no usable score" in got.error

    def test_a_missing_overall_score_is_an_unusable_answer(self, real):
        evaluate, _ = real
        FakeAgent.reply = {"scores": {"clarity": 5.0}}
        assert not evaluate(_case()).usable


def test_the_shipped_dataset_runs_end_to_end_with_a_fake_evaluator(capsys, tmp_path):
    """Every shipped pair can be formed, scored and reported."""
    cases = [c for c in load_dataset("fairness") if isinstance(c, FairnessCase)]
    pairs, left_out = pairs_of(cases)
    result = run_pairs(pairs, lambda case: _eval(7.0, clarity=7.0))
    assert left_out == []
    assert len(result.pairs) == 10
    assert all(p.gap == 0 and p.control_gap == 0 for p in result.pairs)
    assert Path(rf.__file__).name == "run_fairness.py"
