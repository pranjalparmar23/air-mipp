"""The core of the eval harness: choose cases by size, run them paced, report what happened.

The runners (`run_retrieval.py`, `run_fairness.py` and the others) each have their own command
line and their own scoring. The harness is the one front door over them (`python -m evals.run`,
Decision 4 in `docs/architecture/evaluation.md`). This file is its core, and it holds three rules
of Decision 1 so they are tested once instead of in every suite:

    - a size picks the cases (`offline`, `smoke`, `full`),
    - the calls are spaced, never retried, and the run stops at the first `StopRun`
      (a 429 or a missing key), and
    - a run that stopped early is reported as partial and is never a pass.

Nothing here calls LangSmith or a model. A suite is described by a `Suite`: how to get its
cases, a `target` that turns one case into an output (this is where a model may be called),
and evaluators that score the output against the case. The tests and the fake-model mode use
a scripted target (`ScriptedTarget`), so the whole loop is tested without a network.

Reports are given for all cases, for each split and for each tag, so a weak slice (a role track,
say) cannot hide in an average (Decision 1, choice e).
"""

import statistics
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from evals.cases import SPLITS
from evals.conventions import SIZES, SUITES, TraceEstimate, estimate_traces

# Unusable answers in a row that end a run. The runners use the same number.
STOP_AFTER_FAILURES = 3

# How many case ids a report lists before it says "and N more".
LISTED = 10


class HarnessError(ValueError):
    """The suite, the size or the cases are not usable. The run did not start."""


class StopRun(Exception):
    """The run must not go on (a 429, no key, the model keeps failing).

    A target or an evaluator raises it. The case it was working on and every case after it
    are listed as not run.
    """


class CaseLike(Protocol):
    """What the harness needs from a case: `cases.py` cases already have all three."""

    id: str
    tags: Sequence[str]
    split: str


@dataclass(frozen=True)
class Score:
    """What an evaluator says about one case.

    `value` is a number that can be averaged. `passed` is a verdict where the evaluator has
    a rule. Either may be `None`. `note` is a short reason, for the report.
    """

    value: float | None = None
    passed: bool | None = None
    note: str = ""


@dataclass(frozen=True)
class Evaluator:
    """A named scoring function. A `hard` evaluator is a rule that holds for every case
    (Decision 1, choice c): a case with no `passed=True` from it is a failure."""

    name: str
    run: Callable[[Any, Any], Score]
    hard: bool = False


@dataclass(frozen=True)
class Suite:
    """One suite, ready to run.

    `cases` loads the suite's cases. `target` turns one case into an output and is where a
    model may be called. `model_calls_per_case` is 0 for an offline suite. `gap_seconds` is
    the pause between two calls of a suite that calls a model. `smoke_cases` is the size of
    its smoke slice (a starting guess, P10-10).

    `calls_for` is for a suite whose cases do not all cost the same number of calls (the ATS
    suite asks again on some cases): it gives the calls one case makes, and the plan adds them
    up. It replaces `model_calls_per_case`, and the target then pauses between its own calls,
    because the run pauses only between cases.
    """

    name: str
    cases: Callable[[], Sequence[Any]]
    target: Callable[[Any], Any]
    evaluators: tuple[Evaluator, ...] = ()
    model_calls_per_case: int = 0
    gap_seconds: float = 0.0
    smoke_cases: int = 5
    calls_for: Callable[[Any], int] | None = None

    def __post_init__(self) -> None:
        if self.name not in SUITES:
            raise HarnessError(f"suite must be one of: {', '.join(SUITES)}")
        if self.model_calls_per_case < 0:
            raise HarnessError("model_calls_per_case cannot be negative")
        if self.gap_seconds < 0:
            raise HarnessError("gap_seconds cannot be negative")
        if self.smoke_cases < 1:
            raise HarnessError("smoke_cases must be at least 1")
        if self.calls_for is not None and self.model_calls_per_case:
            raise HarnessError("give model_calls_per_case or calls_for, not both")
        names = [evaluator.name for evaluator in self.evaluators]
        if not all(names) or len(set(names)) != len(names):
            raise HarnessError("evaluators need names, and no two may share one")

    @property
    def calls_model(self) -> bool:
        return self.model_calls_per_case > 0 or self.calls_for is not None


# ── Choosing the cases ───────────────────────────────────────


def smoke_slice(cases: Sequence[Any], count: int) -> list[Any]:
    """A small fixed slice that still touches every tag it can.

    Cases are taken in id order. First a case is kept when it brings a tag not seen yet, until
    `count` are kept. Then the slice is filled up with the next cases in id order. The result
    depends only on the cases, so the same dataset always gives the same slice.
    """
    ordered = sorted(cases, key=lambda case: case.id)
    chosen: list[Any] = []
    seen_tags: set[str] = set()
    for case in ordered:
        if len(chosen) == count:
            break
        new_tags = set(case.tags) - seen_tags
        if new_tags:
            chosen.append(case)
            seen_tags |= new_tags
    kept = {case.id for case in chosen}
    for case in ordered:
        if len(chosen) == count:
            break
        if case.id not in kept:
            chosen.append(case)
    return sorted(chosen, key=lambda case: case.id)


def select_cases(
    suite: Suite,
    cases: Sequence[Any],
    *,
    size: str,
    split: str | None = None,
) -> list[Any]:
    """The cases a run of this size uses, in id order.

    offline: every case, and only for a suite that calls no model.
    smoke:   a fixed slice of the `dev` cases (the `test` split is only for confirming a change).
    full:    every case.
    `split` narrows offline and full. An empty choice is an error, so a typo cannot pass.
    """
    if size not in SIZES:
        raise HarnessError(f"size must be one of: {', '.join(SIZES)}")
    if split is not None and split not in SPLITS:
        raise HarnessError(f"split must be one of: {', '.join(SPLITS)}")
    if size == "offline" and suite.calls_model:
        raise HarnessError(
            f"the suite {suite.name} calls a model, so it cannot run offline: use smoke or full"
        )
    if size == "smoke":
        if split not in (None, "dev"):
            raise HarnessError("a smoke run uses the dev split only")
        pool = [case for case in cases if case.split == "dev"]
        chosen = smoke_slice(pool, suite.smoke_cases)
    else:
        chosen = sorted(
            (case for case in cases if split is None or case.split == split),
            key=lambda case: case.id,
        )
    if not chosen:
        raise HarnessError("no case matches this size and split")
    return chosen


# ── The plan ─────────────────────────────────────────────────


@dataclass(frozen=True)
class Plan:
    """What a run would do, worked out before it starts. Nothing is sent to produce it."""

    suite: str
    size: str
    split: str | None
    cases: int
    model_calls: int
    seconds: float
    traces: TraceEstimate


def make_plan(
    suite: Suite, selected: Sequence[Any], *, size: str, split: str | None = None
) -> Plan:
    """The size of a run: cases, model calls, the time the pauses take, and the traces it would
    cost if it were sent to LangSmith (one for each case, and one more for each evaluator).
    """
    if suite.calls_for is not None:
        counts = [suite.calls_for(case) for case in selected]
        if any(count < 0 for count in counts):
            raise HarnessError("calls_for cannot give a negative number")
        calls = sum(counts)
        pauses = max(calls - 1, 0)  # one before every call but the first
    else:
        calls = len(selected) * suite.model_calls_per_case
        pauses = max(len(selected) - 1, 0) if suite.calls_model else 0
    return Plan(
        suite=suite.name,
        size=size,
        split=split,
        cases=len(selected),
        model_calls=calls,
        seconds=pauses * suite.gap_seconds,
        traces=estimate_traces(len(selected), evaluators=len(suite.evaluators)),
    )


def plan_text(plan: Plan) -> str:
    """The plan as lines for the screen."""
    where = f", split {plan.split}" if plan.split else ""
    minutes = plan.seconds / 60
    return "\n".join(
        [
            f"{plan.suite} ({plan.size}{where}): {plan.cases} case(s)",
            f"  model calls: {plan.model_calls}"
            + (f", about {minutes:.1f} minutes of pauses" if plan.seconds else ""),
            f"  traces if sent to LangSmith: at least {plan.traces.lower}, "
            f"at most {plan.traces.upper}",
        ]
    )


# ── Running ──────────────────────────────────────────────────


@dataclass(frozen=True)
class CaseOutcome:
    """What happened to one case. `status` is `scored`, or `error` when the target raised
    (the case then has no scores)."""

    case_id: str
    split: str
    tags: tuple[str, ...]
    status: str
    output: Any = None
    scores: Mapping[str, Score] | None = None
    error: str = ""


@dataclass(frozen=True)
class RunReport:
    """The result of a run. A run that stopped early has `stopped` set and `not_run` filled,
    and it is `partial`, never a pass."""

    suite: str
    size: str
    split: str | None
    outcomes: tuple[CaseOutcome, ...]
    not_run: tuple[str, ...] = ()
    stopped: str = ""
    hard: tuple[str, ...] = ()

    @property
    def partial(self) -> bool:
        return bool(self.not_run)

    @property
    def errors(self) -> list[CaseOutcome]:
        return [outcome for outcome in self.outcomes if outcome.status == "error"]

    @property
    def hard_failures(self) -> list[tuple[str, str]]:
        """(case id, evaluator) for each hard rule a scored case did not pass."""
        failures = []
        for outcome in self.outcomes:
            if outcome.scores is None:
                continue
            for name in self.hard:
                score = outcome.scores.get(name)
                if score is None or score.passed is not True:
                    failures.append((outcome.case_id, name))
        return failures

    @property
    def ok(self) -> bool:
        """Complete, no case in error and no hard rule broken. Anything less is not a pass."""
        return not self.partial and not self.errors and not self.hard_failures


def _describe(error: BaseException) -> str:
    return f"{type(error).__name__}: {str(error)[:200]}"


def _score_case(suite: Suite, case: Any, output: Any) -> dict[str, Score]:
    """Every evaluator on one case. An evaluator that raises gives a score with no verdict
    and a note, so a hard rule it was meant to check counts as failed. `StopRun` is not caught.
    """
    scores: dict[str, Score] = {}
    for evaluator in suite.evaluators:
        try:
            scores[evaluator.name] = evaluator.run(case, output)
        except StopRun:
            raise
        except Exception as error:  # an evaluator bug must not end the run
            scores[evaluator.name] = Score(note=f"evaluator raised {_describe(error)}")
    return scores


class Run:
    """The state of one run, taken one case at a time.

    `run_suite` is a loop over `step`. The LangSmith path (`evals/langsmith_run.py`) calls
    `step` from inside the SDK's own loop, so both follow the same rules: pause between calls
    of a suite that calls a model, no retry, and no more cases once `stopped` is set.
    """

    def __init__(
        self,
        suite: Suite,
        *,
        size: str,
        split: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.suite = suite
        self.size = size
        self.split = split
        self.stopped = ""
        self.outcomes: dict[str, CaseOutcome] = {}
        self._sleep = sleep
        self._attempted = 0
        self._in_a_row = 0

    def step(self, case: Any) -> CaseOutcome | None:
        """Run one case and return its outcome, or `None` if the run is over.

        `None` means the case was not run: the run had stopped before it, or a `StopRun` from
        the target or an evaluator stopped it now. `STOP_AFTER_FAILURES` cases in a row whose
        target raised anything else also set `stopped`; the case that was the last of them
        still gets its outcome.
        """
        if self.stopped:
            return None
        suite = self.suite
        if self._attempted and suite.calls_model and suite.gap_seconds:
            self._sleep(suite.gap_seconds)
        self._attempted += 1
        tags = tuple(case.tags)
        try:
            output = suite.target(case)
        except StopRun as stop:
            self.stopped = str(stop) or "the run was stopped"
            return None
        except Exception as error:  # one bad answer must not end the run
            outcome = CaseOutcome(
                case_id=case.id,
                split=case.split,
                tags=tags,
                status="error",
                error=_describe(error),
            )
            self.outcomes[case.id] = outcome
            self._in_a_row += 1
            if self._in_a_row >= STOP_AFTER_FAILURES:
                self.stopped = f"{self._in_a_row} unusable answers in a row"
            return outcome
        try:
            scores = _score_case(suite, case, output)
        except StopRun as stop:
            self.stopped = str(stop) or "the run was stopped"
            return None
        self._in_a_row = 0
        outcome = CaseOutcome(
            case_id=case.id,
            split=case.split,
            tags=tags,
            status="scored",
            output=output,
            scores=scores,
        )
        self.outcomes[case.id] = outcome
        return outcome

    def report(self, cases: Sequence[Any]) -> RunReport:
        """The report, with the outcomes in the order of `cases`. A case with no outcome was
        not run."""
        return RunReport(
            suite=self.suite.name,
            size=self.size,
            split=self.split,
            outcomes=tuple(
                self.outcomes[case.id] for case in cases if case.id in self.outcomes
            ),
            not_run=tuple(case.id for case in cases if case.id not in self.outcomes),
            stopped=self.stopped,
            hard=tuple(
                evaluator.name for evaluator in self.suite.evaluators if evaluator.hard
            ),
        )


def run_suite(
    suite: Suite,
    cases: Sequence[Any],
    *,
    size: str,
    split: str | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> RunReport:
    """Run the cases one after another, paced, with no retry (see `Run.step`)."""
    run = Run(suite, size=size, split=split, sleep=sleep)
    for case in cases:
        run.step(case)
        if run.stopped:
            break
    return run.report(cases)


class ScriptedTarget:
    """A target that answers from a table, for the tests and the fake-model mode.

    A value that is an exception is raised (use `StopRun("429")` to stop a run). A case with no
    entry is an error, so a test cannot forget one. `calls` lists the case ids in the order
    they were asked.
    """

    def __init__(self, outputs: Mapping[str, Any]):
        self.outputs = dict(outputs)
        self.calls: list[str] = []

    def __call__(self, case: Any) -> Any:
        self.calls.append(case.id)
        if case.id not in self.outputs:
            raise HarnessError(f"no scripted output for {case.id}")
        value = self.outputs[case.id]
        if isinstance(value, BaseException):
            raise value
        return value


# ── Summing up ───────────────────────────────────────────────


@dataclass(frozen=True)
class SliceScore:
    """One evaluator over one slice of the scored cases."""

    cases: int
    passed: int
    failed: int
    no_verdict: int
    mean: float | None


def _slice_score(name: str, outcomes: Sequence[CaseOutcome]) -> SliceScore:
    scores = [
        outcome.scores[name]
        for outcome in outcomes
        if outcome.scores is not None and name in outcome.scores
    ]
    values = [score.value for score in scores if score.value is not None]
    return SliceScore(
        cases=len(scores),
        passed=sum(1 for score in scores if score.passed is True),
        failed=sum(1 for score in scores if score.passed is False),
        no_verdict=sum(1 for score in scores if score.passed is None),
        mean=round(statistics.fmean(values), 4) if values else None,
    )


def slices(report: RunReport) -> dict[str, list[CaseOutcome]]:
    """The scored cases: all of them, each split (`split:dev`) and each tag (`tag:messy`)."""
    scored = [outcome for outcome in report.outcomes if outcome.status == "scored"]
    result: dict[str, list[CaseOutcome]] = {"all": scored}
    for outcome in scored:
        result.setdefault(f"split:{outcome.split}", []).append(outcome)
        for tag in outcome.tags:
            result.setdefault(f"tag:{tag}", []).append(outcome)
    return result


def summarise(report: RunReport) -> dict[str, dict[str, SliceScore]]:
    """For each evaluator, for each slice: how many passed, failed and had no verdict, and
    the mean value."""
    names = dict.fromkeys(
        name for outcome in report.outcomes for name in (outcome.scores or {})
    )
    by_slice = slices(report)
    return {
        name: {key: _slice_score(name, group) for key, group in by_slice.items()}
        for name in names
    }


def _listed(ids: Sequence[str]) -> str:
    shown = ", ".join(ids[:LISTED])
    more = len(ids) - LISTED
    return f"{shown} and {more} more" if more > 0 else shown


def format_report(report: RunReport) -> str:
    """The report as lines for the screen: the verdict first, then each evaluator by slice,
    then what did not run, what failed and what broke."""
    ran = len(report.outcomes)
    total = ran + len(report.not_run)
    where = f", split {report.split}" if report.split else ""
    lines = [f"{report.suite} ({report.size}{where}): {ran} of {total} case(s) run"]
    if report.partial:
        lines.append(f"PARTIAL: {report.stopped}. This is not a pass.")
    elif report.ok:
        lines.append("Complete: no error and no hard rule broken.")
    else:
        lines.append("Complete, but not a pass: see below.")
    for name, by_slice in summarise(report).items():
        hard = " (hard rule)" if name in report.hard else ""
        lines.append(f"{name}{hard}")
        for key, score in by_slice.items():
            mean = "-" if score.mean is None else f"{score.mean:g}"
            lines.append(
                f"  {key:<24} {score.cases:>4} cases  "
                f"{score.passed} passed  {score.failed} failed  "
                f"{score.no_verdict} no verdict  mean {mean}"
            )
    if report.not_run:
        lines.append(f"Not run ({len(report.not_run)}): {_listed(report.not_run)}")
    if report.hard_failures:
        failed = [f"{case_id} ({name})" for case_id, name in report.hard_failures]
        lines.append(f"Hard rule broken ({len(failed)}): {_listed(failed)}")
    if report.errors:
        broken = [f"{outcome.case_id} ({outcome.error})" for outcome in report.errors]
        lines.append(f"Errors ({len(broken)}): {_listed(broken)}")
    return "\n".join(lines)


def exit_code(report: RunReport) -> int:
    """0 only for a complete run with no error and no hard rule broken."""
    return 0 if report.ok else 1
