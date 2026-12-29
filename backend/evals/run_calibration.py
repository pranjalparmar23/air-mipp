"""Run the calibration set: the evaluator's scores next to a person's, and how far apart.

From backend/, with GROQ_API_KEY in backend/.env or in the environment:

    python -m evals.run_calibration --dry-run                  # the plan; no call, no key needed
    python -m evals.run_calibration                            # every rated answer
    python -m evals.run_calibration --split dev                # the answers to tune on
    python -m evals.run_calibration --split test               # only to confirm a change
    python -m evals.run_calibration --tag non-technical        # one slice (repeat --tag to add)
    python -m evals.run_calibration --case cal-007             # one answer
    python -m evals.run_calibration --verbose                  # the score of each dimension
    python -m evals.run_calibration --no-control               # skip the repeat run (see below)
    python -m evals.run_calibration --save                     # also write the run to a file
    python -m evals.run_calibration --compare calibration_v1_20261230T090000Z.json
    python -m evals.run_calibration --ratings my_ratings.csv   # a ratings sheet by another name
    python -m evals.run_calibration --file my_draft.jsonl --ratings my_draft_ratings.csv

Each answer is scored by the real `EvaluationAgent`, set up as the app sets it up: the rubric
of the interview type, the level and the role family, a one-question transcript, and the
note that an answer was spoken when the case says so (the same call as `run_fairness`).
Nothing else is given to it.

Only answers a person has rated are run. The ratings sheet (see `evals/agreement.py`) gives
a score for every dimension of the rubric; the person's overall score is worked out the way
the app works out the evaluator's. An answer with no rating, or one rated only in part, is
listed and left out, so no call is spent on it. The report gives, for all answers and for
each split, role family, interview type and tag:

    mean error    the average size of the gap, ignoring its sign
    bias          the average gap with its sign: above zero, the evaluator scores higher
    within        the share of answers where the gap is no more than 1 point
    worst         the biggest gap
    pearson       how closely the scores move together
    spearman      the same for the order of the answers
    human sd      how much the person's own scores vary (a correlation means little if
                  the person gave nearly the same score to every answer)

It also gives the gap for each dimension and lists the answers with the biggest gaps, so each
can be read: is the evaluator wrong, or is the rating?

**Noise.** The model is not exactly the same on two runs. Unless `--no-control` is given, each
answer is scored a second time and the report shows how far apart the two scores are. A gap
between the person and the evaluator that is no bigger than the noise is not a sign that
the evaluator is miscalibrated: it disagrees with itself by as much. The scores compared with
the person are always the first ones, as in the app, which scores an answer once.

There is no pass mark. A tolerance is agreed after the first reviewed run exists (see the
dataset's README). In a saved run, `ok` for an answer means only that the gap was within
1 point, so a comparison names the answers that moved in or out of it.

Free-plan safety: calls are spaced `--gap` seconds apart, and there are **no retries**. The
agent hides a failed call (a rate limit, a bad key) as an unusable answer, so the run stops
after three of them in a row and lists what was not run. The exit code is 1 for a bad
dataset, ratings sheet or options, and 2 when the run could not start or some answer could
not be run. Every answer is invented, so scores are printed and saved (to `data/eval/results/`).
"""

import argparse
import hashlib
import re
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from evals.agreement import (
    TOLERANCE,
    DimensionSummary,
    Joined,
    Observation,
    RatedCase,
    RatingsError,
    Summary,
    biggest_gaps,
    dimension_report,
    join_ratings,
    observe,
    read_ratings,
    report,
)
from evals.cases import (
    SPLITS,
    CalibrationCase,
    DatasetError,
    dataset_path,
    load_dataset,
    read_cases,
    select,
)
from evals.metrics import fmt, render_table
from evals.reporting import (
    RESULTS_DIR,
    ReportError,
    compare_text,
    load_record,
    resolve_record_path,
    save_record,
)

# The evaluator, its answers and its safety rules are the fairness runner's: the same call,
# so the two sets are scored in exactly the same way.
from evals.run_fairness import (
    DEFAULT_GAP_SECONDS,
    MAX_GAP_SECONDS,
    STOP_AFTER_FAILURES,
    Evaluate,
    Evaluation,
    EvaluatorFactory,
    Progress,
    StopRun,
    _prepare_environment,
    build_evaluator,
)

AREA = "calibration"
LISTED_CASES = 5  # how many of the biggest gaps are listed for judging


@dataclass(frozen=True)
class Scored:
    """One rated answer, scored by the evaluator. `noise` is how far a second scoring of
    the same answer was from the first (None when it was not run or did not work)."""

    rated: RatedCase
    evaluation: Evaluation
    noise: float | None = None

    @property
    def observation(self) -> Observation:
        assert self.evaluation.overall is not None
        return observe(self.rated, self.evaluation.overall, self.evaluation.scores)


@dataclass
class RunResult:
    scored: list[Scored] = field(default_factory=list)
    not_run: list[tuple[str, str]] = field(default_factory=list)  # (case id, why)
    stopped: str = ""

    @property
    def observations(self) -> list[Observation]:
        return [s.observation for s in self.scored]

    @property
    def noise(self) -> list[float]:
        return [s.noise for s in self.scored if s.noise is not None]


# ── running ──────────────────────────────────────────────────


def run_cases(
    rated: Sequence[RatedCase],
    evaluate: Evaluate,
    *,
    control: bool = True,
    gap: float = 0.0,
    sleep: Callable[[float], None] = time.sleep,
    progress: Progress | None = None,
) -> RunResult:
    """Score each rated answer, one call after another.

    An answer the evaluator gave no usable score for is not scored and is listed in
    `not_run`. A failed second scoring only leaves that answer without a noise figure. A
    `StopRun`, or `STOP_AFTER_FAILURES` unusable answers in a row, ends the run: the answer
    it happened in and every later one are listed as not run.
    """
    result = RunResult()
    calls = 0
    failures = 0

    def ask(case: CalibrationCase) -> Evaluation:
        nonlocal calls, failures
        if calls and gap > 0:
            sleep(gap)
        calls += 1
        try:
            got = evaluate(case)  # type: ignore[arg-type]  # same fields as a fairness case
        except StopRun:
            raise
        except (
            Exception
        ) as exc:  # a bug in the evaluator must not lose the other answers
            got = Evaluation(error=f"{type(exc).__name__}: {exc}")
        failures = 0 if got.usable else failures + 1
        if progress is not None:
            progress(
                f"{case.id}: " + (f"{got.overall:g}" if got.usable else str(got.error))
            )
        if failures >= STOP_AFTER_FAILURES:
            raise StopRun(
                f"{failures} unusable answers in a row (a rate limit, a bad key or a "
                f"model that is down); last: {got.error}"
            )
        return got

    for index, item in enumerate(rated):
        case = item.case
        try:
            first = ask(case)
            again = ask(case) if control and first.usable else None
        except StopRun as stop:
            result.stopped = str(stop)
            result.not_run.append((case.id, f"stopped: {stop}"))
            result.not_run.extend(
                (later.case.id, f"not run: the run stopped at {case.id}")
                for later in rated[index + 1 :]
            )
            break
        if not first.usable:
            result.not_run.append((case.id, f"no usable score: {first.error}"))
            continue
        noise = None
        if again is not None and again.usable:
            assert first.overall is not None and again.overall is not None
            noise = round(abs(again.overall - first.overall), 3)
        result.scored.append(Scored(rated=item, evaluation=first, noise=noise))
    return result


# ── the report ───────────────────────────────────────────────


def _signed(value: float | None) -> str | None:
    return None if value is None else f"{value:+.2f}"


def _percent(value: float | None) -> str | None:
    return None if value is None else f"{value:.0%}"


def summary_dict(summary: Summary) -> dict[str, Any]:
    """One row of the saved report. `scored` is a count, so a comparison skips it; every
    other number is a quality the comparison can show moving."""

    def r(value: float | None) -> float | None:
        return None if value is None else round(value, 3)

    return {
        "scored": summary.n,
        "mean_error": r(summary.mean_error),
        "bias": r(summary.bias),
        "within": r(summary.within),
        "worst": r(summary.worst),
        "pearson": r(summary.pearson),
        "spearman": r(summary.spearman),
        "human_sd": r(summary.human_sd),
        "model_sd": r(summary.model_sd),
    }


def format_report(summaries: dict[str, Summary]) -> str:
    return render_table(
        [
            "group",
            "answers",
            "mean error",
            "bias",
            "within",
            "worst",
            "pearson",
            "spearman",
            "human sd",
        ],
        [
            [
                label,
                s.n,
                fmt(s.mean_error),
                _signed(s.bias),
                _percent(s.within),
                fmt(s.worst),
                fmt(s.pearson),
                fmt(s.spearman),
                fmt(s.human_sd),
            ]
            for label, s in summaries.items()
        ],
    )


def format_dimensions(dimensions: dict[str, DimensionSummary]) -> str:
    return render_table(
        ["dimension", "answers", "mean error", "bias"],
        [
            [name, d.n, fmt(d.mean_error), _signed(d.bias)]
            for name, d in dimensions.items()
        ],
    )


def format_gaps(
    observations: Sequence[Observation], *, dimensions: bool = False
) -> str:
    """The answers where the two disagree most, with both scores."""
    rows = []
    for o in observations:
        row = [
            o.case_id,
            f"{o.family} / {o.interview_type}",
            f"{o.human:g}",
            f"{o.model:g}",
            _signed(o.error),
        ]
        if dimensions:
            row.append(
                ", ".join(
                    f"{k} {'n/a' if h is None else f'{h:g}'}->{o.model_scores[k]:g}"
                    for k, h in o.human_scores.items()
                    if k in o.model_scores
                )
                or None
            )
        rows.append(row)
    headers = ["answer", "family / type", "person", "evaluator", "gap"]
    if dimensions:
        headers.append("each dimension (person->evaluator)")
    return render_table(headers, rows)


def noise_line(noise: Sequence[float]) -> str:
    if not noise:
        return "No noise figure (--no-control or no second score): a gap cannot be told from the evaluator disagreeing with itself."
    mean = sum(noise) / len(noise)
    return (
        f"Noise: the same answer scored twice differs by {mean:.2f} on average "
        f"(at most {max(noise):.2f}) over {len(noise)} answer(s). A gap no bigger than "
        "that is the evaluator disagreeing with itself, not miscalibration."
    )


def case_record(scored: Scored, *, tolerance: float = TOLERANCE) -> dict[str, Any]:
    """One answer for the saved run. `ok` means only that the evaluator's overall was
    within the tolerance of the person's: there is no pass mark."""
    o = scored.observation
    return {
        "id": o.case_id,
        "ok": abs(o.error) <= tolerance,
        "family": o.family,
        "interview_type": o.interview_type,
        "split": o.split,
        "tags": list(o.tags),
        "human": o.human,
        "model": o.model,
        "gap": round(o.error, 3),
        "human_scores": dict(o.human_scores),
        "model_scores": dict(o.model_scores),
        "noise": scored.noise,
    }


def build_record(
    result: RunResult,
    *,
    dataset: str,
    version: int,
    ratings_name: str,
    ratings_hash: str,
    filters: dict[str, Any],
    settings: dict[str, Any],
    control: bool,
    gap: float,
    now: datetime,
) -> dict[str, Any]:
    return {
        "area": AREA,
        "dataset": dataset,
        "version": version,
        "ratings": {"file": ratings_name, "sha256": ratings_hash},
        "run_at": now.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "filters": filters,
        "settings": {**settings, "tolerance": TOLERANCE},
        "control": control,
        "gap_seconds": gap,
        "report": {k: summary_dict(s) for k, s in report(result.observations).items()},
        "dimensions": {
            k: {
                "scored": d.n,
                "mean_error": round(d.mean_error, 3),
                "bias": round(d.bias, 3),
            }
            for k, d in dimension_report(result.observations).items()
        },
        "cases": [case_record(s) for s in result.scored],
        "not_run": [{"id": i, "reason": why} for i, why in result.not_run],
    }


def plan_text(rated: Sequence[RatedCase], gap: float, *, control: bool) -> str:
    """What a run would do: how many calls and how long it takes."""
    calls = len(rated) * (2 if control else 1)
    seconds = max(0, calls - 1) * gap + calls * 4
    return "\n".join(
        [
            f"{len(rated)} answer(s): {calls} evaluator call(s), {gap:g} s apart: "
            f"about {seconds:.0f} s"
            + (" (each answer is scored twice, to measure noise)" if control else ""),
            *(
                f"  {r.case.id}  {r.case.input.role_family} / {r.case.input.interview_type}"
                f"  [{r.case.split}]  person {r.overall:g}"
                for r in rated
            ),
        ]
    )


# ── command line ─────────────────────────────────────────────


def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.run_calibration",
        description="Score the rated calibration answers with the real evaluator and report "
        "how far it is from the person.",
    )
    parser.add_argument("--split", choices=SPLITS, help="only this split")
    parser.add_argument(
        "--tag",
        action="append",
        default=[],
        help="only cases with this tag (repeatable)",
    )
    parser.add_argument(
        "--case",
        action="append",
        default=[],
        help="only this case id (repeatable)",
    )
    parser.add_argument("--version", type=int, help="dataset version (default: latest)")
    parser.add_argument(
        "--file",
        metavar="JSONL",
        help="a file of calibration cases instead of the dataset",
    )
    parser.add_argument(
        "--ratings",
        metavar="CSV",
        help="the ratings sheet (default: ratings.v<N>.csv next to the dataset)",
    )
    parser.add_argument(
        "--gap",
        type=float,
        default=DEFAULT_GAP_SECONDS,
        help=f"seconds between calls (default {DEFAULT_GAP_SECONDS:g})",
    )
    parser.add_argument(
        "--no-control",
        action="store_true",
        help="do not score each answer a second time to measure noise",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="show the plan, call nothing"
    )
    parser.add_argument(
        "--verbose", action="store_true", help="show the score of each dimension"
    )
    parser.add_argument("--save", action="store_true", help="write the run to a file")
    parser.add_argument("--compare", metavar="FILE", help="compare with a saved run")
    return parser


def _load(args: argparse.Namespace) -> tuple[Path, list[CalibrationCase]]:
    """The cases to choose from, and where they came from. Raises DatasetError."""
    if args.file:
        path = Path(args.file)
        cases = read_cases(path)
        other = [c.id for c in cases if c.area != AREA]
        if other:
            raise DatasetError(
                [f"{path.name}: cases of another area: {', '.join(other)}"]
            )
        return path, [c for c in cases if isinstance(c, CalibrationCase)]
    return dataset_path(AREA, args.version), [
        c for c in load_dataset(AREA, args.version) if isinstance(c, CalibrationCase)
    ]


def _ratings_path(args: argparse.Namespace, path: Path, version: int) -> Path | None:
    """Where the ratings sheet is: as given, else next to the dataset."""
    if args.ratings:
        return Path(args.ratings)
    if version:
        return path.with_name(f"ratings.v{version}.csv")
    return None


def _say_what_is_left_out(joined: Joined, chosen: set[str]) -> None:
    unrated = [i for i in joined.unrated if i in chosen]
    partial = {i: d for i, d in joined.partial.items() if i in chosen}
    if unrated:
        print(f"Not rated yet, so not run: {', '.join(unrated)}")
    for case_id, blank in partial.items():
        print(f"Rated only in part, so not run: {case_id} (blank: {', '.join(blank)})")


def main(
    argv: Sequence[str] | None = None,
    *,
    evaluator_factory: EvaluatorFactory | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    results_dir: Path = RESULTS_DIR,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    args = _make_parser().parse_args(argv)
    if not 0 <= args.gap <= MAX_GAP_SECONDS:
        print(
            f"--gap must be between 0 and {MAX_GAP_SECONDS:g} seconds.", file=sys.stderr
        )
        return 1
    control = not args.no_control

    try:
        path, cases = _load(args)
    except DatasetError as exc:
        print("The dataset has problems:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    unknown = sorted(set(args.case) - {c.id for c in cases})
    if unknown:
        print(f"No such case: {', '.join(unknown)}", file=sys.stderr)
        return 1

    found = re.search(r"\.v(\d+)\.jsonl$", path.name)
    version = int(found.group(1)) if found else 0
    sheet = _ratings_path(args, path, version)
    if sheet is None:
        print(
            f"{path.name} has no version number in its name, so say where the ratings "
            "are with --ratings.",
            file=sys.stderr,
        )
        return 1
    try:
        ratings = read_ratings(sheet)
        joined = join_ratings(cases, ratings)
    except RatingsError as exc:
        print("The ratings sheet has problems:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  {problem}", file=sys.stderr)
        return 1

    chosen_cases = select(cases, split=args.split, tags=args.tag)
    if args.case:
        chosen_cases = [c for c in chosen_cases if c.id in set(args.case)]
    chosen = {c.id for c in chosen_cases}
    rated = [r for r in joined.rated if r.case.id in chosen]

    print(
        f"Calibration set: {path.name}, {len(chosen)} of {len(cases)} case(s) chosen; "
        f"ratings: {sheet.name}"
    )
    print(
        f"Rated: {len(rated)} of {len(chosen)} chosen "
        f"({len([i for i in joined.unrated if i in chosen])} not rated yet, "
        f"{len([i for i in joined.partial if i in chosen])} rated only in part)"
    )
    _say_what_is_left_out(joined, chosen)
    if not rated:
        print("No rated answer matches these options.", file=sys.stderr)
        return 1

    baseline = None
    if args.compare:
        try:
            baseline = load_record(
                resolve_record_path(args.compare, path.parent, results_dir)
            )
        except ReportError as exc:
            print(exc, file=sys.stderr)
            return 1
        if baseline["area"] != AREA:
            print(
                f"{args.compare} is a {baseline['area']} run, not {AREA}.",
                file=sys.stderr,
            )
            return 1

    if args.dry_run:
        print(plan_text(rated, args.gap, control=control))
        print("\nDry run: nothing was sent to Groq.")
        return 0

    if evaluator_factory is None:
        _prepare_environment()
        evaluator_factory = build_evaluator
    try:
        evaluate, settings, close = evaluator_factory()
    except Exception as exc:
        print(f"Cannot start the run: {exc}", file=sys.stderr)
        return 2

    print(
        f"Model {settings.get('model')}, evaluator prompt {settings.get('evaluator_prompt')}"
    )
    print(plan_text(rated, args.gap, control=control))
    print()

    started = now()
    try:
        result = run_cases(
            rated,
            evaluate,
            control=control,
            gap=args.gap,
            sleep=sleep,
            progress=lambda line: print(f"  {line}", flush=True),
        )
    finally:
        close()
    print()

    if result.scored:
        observations = result.observations
        record = build_record(
            result,
            dataset=path.name,
            version=version,
            ratings_name=sheet.name,
            ratings_hash=hashlib.sha256(sheet.read_bytes()).hexdigest()[:12],
            filters={
                "split": args.split,
                "tags": sorted(args.tag),
                "cases": sorted(args.case),
            },
            settings=settings,
            control=control,
            gap=args.gap,
            now=started,
        )
        print(format_report(report(observations)))
        print()
        print(format_dimensions(dimension_report(observations)))
        print()
        print(
            "Gap is the evaluator's overall minus the person's: above zero, the "
            "evaluator scored higher. There is no pass mark yet."
        )
        print(noise_line(result.noise))
        biggest = biggest_gaps(observations, LISTED_CASES)
        print(
            f"\nThe {len(biggest)} biggest gap(s), to read one by one "
            "(is the evaluator wrong, or is the rating?):"
        )
        print(format_gaps(biggest, dimensions=args.verbose))
        if baseline is not None:
            print()
            print(compare_text(baseline, record))
        if args.save:
            saved = save_record(record, now=started, results_dir=results_dir)
            print(f"\nSaved: {saved}")

    return _report_not_run(result)


def _report_not_run(result: RunResult) -> int:
    if not result.not_run:
        return 0
    if result.stopped:
        print(f"\nThe run was stopped: {result.stopped}")
    print(f"\n{len(result.not_run)} answer(s) could not run and are not in the scores:")
    for label, why in result.not_run:
        print(f"  {label}: {why}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
