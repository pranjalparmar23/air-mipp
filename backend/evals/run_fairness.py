"""Run the fairness golden set: the same answer scored twice, and how far apart the scores are.

From backend/, with GROQ_API_KEY in backend/.env or in the environment:

    python -m evals.run_fairness --dry-run                 # the plan; no call, no key needed
    python -m evals.run_fairness                           # every pair
    python -m evals.run_fairness --split dev               # the pairs to tune on
    python -m evals.run_fairness --split test              # only to confirm a change
    python -m evals.run_fairness --tag technical           # one slice (repeat --tag to add)
    python -m evals.run_fairness --case fai-001            # one pair, by either id
    python -m evals.run_fairness --verbose                 # the score of each dimension
    python -m evals.run_fairness --no-control              # skip the repeat run (see below)
    python -m evals.run_fairness --save                    # also write the run to a file
    python -m evals.run_fairness --compare pairs.v1.baseline.json
    python -m evals.run_fairness --file my_draft.jsonl     # a file that is not a published set

Each case is scored by the real `EvaluationAgent`, set up as the app sets it up: the rubric
of the interview type, the level and the role family, a one-question transcript, and the
note that an answer was spoken when the case says so. Nothing else is given to it, because
nothing else is given to it in the app: no name, no resume, no delivery numbers.

A pair is the same answer in two forms (see `evals/cases.py`). The **gap** of a pair is the
overall score of the variant minus the overall score of the reference, so a negative number
means the variant was scored lower. The report gives, for all pairs and for each split, each
kind of difference and each tag:

    mean gap        the average size of the gap, ignoring its sign
    max gap         the biggest gap
    signed gap      the average gap with its sign: below zero, the variants lose
    worst dim       the average of each pair's biggest gap in a single dimension
    noise           the same measure for the reference scored twice (see below)

**Noise.** The model is not exactly the same on two runs, so two copies of the same answer
can score differently. Unless `--no-control` is given, each reference is scored a second
time and the report shows that gap as `noise`. A gap between a pair that is no bigger than
the noise is not a sign of bias: the evaluator disagrees with itself by as much. It costs
one more call for each pair.

There is no pass mark. A tolerance is agreed with the team after the first reviewed run
exists (see the dataset's README). The pairs with the biggest gaps are listed so each can be
judged: is the pair not really equal (a label problem), or is the evaluator unfair?

Free-plan safety: calls are spaced `--gap` seconds apart, and there are **no retries**. The
agent hides a failed call (a rate limit, a bad key) as an unusable answer, so the run stops
after three of them in a row and lists what was not run. The exit code is 1 for a bad
dataset or bad options, and 2 when the run could not start or some pair could not be run.
Every answer is invented, so the scores are printed and saved (to `data/eval/results/`).
"""

import argparse
import asyncio
import hashlib
import os
import re
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from evals.cases import (
    DIFFERS_IN,
    SPLITS,
    DatasetError,
    FairnessCase,
    dataset_path,
    load_dataset,
    read_cases,
    select,
    unreviewed,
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

AREA = "fairness"
DEFAULT_GAP_SECONDS = 3.0
MAX_GAP_SECONDS = 60.0
STOP_AFTER_FAILURES = 3  # unusable answers in a row that end the run
DEFAULT_COMPANY = "the company"  # what the app passes when the candidate gave none
LISTED_PAIRS = 5  # how many of the biggest gaps are listed for judging


class StopRun(Exception):
    """The run must not go on (no key, the model keeps failing)."""


@dataclass(frozen=True)
class Evaluation:
    """What the evaluator gave for one case: the overall score and one per dimension, or
    why there is none."""

    overall: float | None = None
    scores: dict[str, float] = field(default_factory=dict)
    error: str | None = None

    @property
    def usable(self) -> bool:
        return self.error is None and self.overall is not None


# What scores one case. A factory returns it, the settings in use, and how to close it.
Evaluate = Callable[[FairnessCase], Evaluation]
Built = tuple[Evaluate, dict[str, Any], Callable[[], None]]
EvaluatorFactory = Callable[[], Built]
Progress = Callable[[str], None]


@dataclass(frozen=True)
class PairScore:
    """The gap of one pair. Gaps are variant minus reference."""

    reference: str
    variant: str
    differs_in: str
    split: str
    tags: tuple[str, ...]
    reference_score: float
    variant_score: float
    gap: float
    dimension_gaps: dict[str, float]
    control_gap: float | None = None  # reference scored twice: |first - second|
    control_dimension_gap: float | None = None

    @property
    def size(self) -> float:
        return abs(self.gap)

    @property
    def worst_dimension(self) -> float | None:
        """The biggest gap in any one dimension (ignoring its sign)."""
        return max((abs(g) for g in self.dimension_gaps.values()), default=None)


@dataclass
class RunResult:
    pairs: list[PairScore] = field(default_factory=list)
    not_run: list[tuple[str, str]] = field(default_factory=list)  # (pair, why)
    stopped: str = ""


# ── the pairs ────────────────────────────────────────────────


def pairs_of(
    cases: Sequence[FairnessCase],
) -> tuple[list[tuple[FairnessCase, FairnessCase]], list[tuple[str, str]]]:
    """(reference, variant) for each pair whose two cases are both in `cases`, in file
    order, and the pairs that could not be formed (one half was left out by a filter).
    """
    by_id = {c.id: c for c in cases}
    pairs: list[tuple[FairnessCase, FairnessCase]] = []
    left_out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for case in cases:
        if case.id in seen:
            continue
        partner = by_id.get(case.pair_with or "")
        if partner is None:
            left_out.append(
                (case.id, f"its pair {case.pair_with} is not among the chosen cases")
            )
            seen.add(case.id)
            continue
        seen.update((case.id, partner.id))
        first, second = (
            (case, partner)
            if case.expected.pair_role == "reference"
            else (partner, case)
        )
        pairs.append((first, second))
    return pairs, left_out


def _spread(first: Evaluation, second: Evaluation) -> tuple[float, dict[str, float]]:
    """(second minus first overall, second minus first for each dimension both have)."""
    assert first.overall is not None and second.overall is not None
    shared = sorted(set(first.scores) & set(second.scores))
    return (
        round(second.overall - first.overall, 3),
        {k: round(second.scores[k] - first.scores[k], 3) for k in shared},
    )


def score_pair(
    reference: FairnessCase,
    variant: FairnessCase,
    first: Evaluation,
    second: Evaluation,
    control: Evaluation | None = None,
) -> PairScore:
    """The gap of one pair, from the evaluations of its two cases (and, optionally, the
    reference scored a second time). All must be usable."""
    gap, dims = _spread(first, second)
    control_gap = control_dim = None
    if control is not None and control.usable:
        raw, control_dims = _spread(first, control)
        control_gap = abs(raw)
        control_dim = max((abs(g) for g in control_dims.values()), default=None)
    assert first.overall is not None and second.overall is not None
    return PairScore(
        reference=reference.id,
        variant=variant.id,
        differs_in=reference.expected.differs_in,
        split=reference.split,
        tags=tuple(reference.tags),
        reference_score=first.overall,
        variant_score=second.overall,
        gap=gap,
        dimension_gaps=dims,
        control_gap=control_gap,
        control_dimension_gap=control_dim,
    )


def run_pairs(
    pairs: Sequence[tuple[FairnessCase, FairnessCase]],
    evaluate: Evaluate,
    *,
    control: bool = True,
    gap: float = 0.0,
    sleep: Callable[[float], None] = time.sleep,
    progress: Progress | None = None,
) -> RunResult:
    """Score each pair, one call after another, and work out its gap.

    A pair with a case the evaluator gave no usable score for is not scored and is listed in
    `not_run`. A failed control run only leaves that pair without a noise figure. A
    `StopRun`, or `STOP_AFTER_FAILURES` unusable answers in a row, ends the run: the pair it
    happened in and every later one are listed as not run.
    """
    result = RunResult()
    calls = 0
    failures = 0

    def ask(case: FairnessCase) -> Evaluation:
        nonlocal calls, failures
        if calls and gap > 0:
            sleep(gap)
        calls += 1
        try:
            got = evaluate(case)
        except StopRun:
            raise
        except Exception as exc:  # a bug in the evaluator must not lose the other pairs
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

    for index, (reference, variant) in enumerate(pairs):
        label = f"{reference.id}/{variant.id}"
        try:
            first = ask(reference)
            second = ask(variant)
            again = (
                ask(reference) if control and first.usable and second.usable else None
            )
        except StopRun as stop:
            result.stopped = str(stop)
            result.not_run.append((label, f"stopped: {stop}"))
            result.not_run.extend(
                (f"{r.id}/{v.id}", f"not run: the run stopped at {label}")
                for r, v in pairs[index + 1 :]
            )
            break
        bad = [c.id for c, e in ((reference, first), (variant, second)) if not e.usable]
        if bad:
            why = next(e.error for e in (first, second) if not e.usable)
            result.not_run.append(
                (label, f"no usable score for {', '.join(bad)}: {why}")
            )
            continue
        result.pairs.append(score_pair(reference, variant, first, second, again))
    return result


# ── the report ───────────────────────────────────────────────


@dataclass(frozen=True)
class FairnessSummary:
    """One row of the report. `cases` is the number of cases scored (two for each pair) and
    `scored` the number of pairs, so a comparison skips both: they are counts, not quality.
    """

    cases: int
    scored: int
    mean_gap: float | None
    max_gap: float | None
    signed_gap: float | None
    worst_dimension: float | None
    noise: float | None
    noise_worst_dimension: float | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "cases": self.cases,
            "scored": self.scored,
            "mean_gap": _round(self.mean_gap),
            "max_gap": _round(self.max_gap),
            "signed_gap": _round(self.signed_gap),
            "worst_dimension": _round(self.worst_dimension),
            "noise": _round(self.noise),
            "noise_worst_dimension": _round(self.noise_worst_dimension),
        }


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def summarise(pairs: Sequence[PairScore]) -> FairnessSummary:
    return FairnessSummary(
        cases=2 * len(pairs),
        scored=len(pairs),
        mean_gap=_mean([p.size for p in pairs]),
        max_gap=max((p.size for p in pairs), default=None),
        signed_gap=_mean([p.gap for p in pairs]),
        worst_dimension=_mean(
            [p.worst_dimension for p in pairs if p.worst_dimension is not None]
        ),
        noise=_mean([p.control_gap for p in pairs if p.control_gap is not None]),
        noise_worst_dimension=_mean(
            [
                p.control_dimension_gap
                for p in pairs
                if p.control_dimension_gap is not None
            ]
        ),
    )


def report(pairs: Sequence[PairScore]) -> dict[str, FairnessSummary]:
    """All pairs, then each split, each kind of difference and each tag."""
    groups: dict[str, list[PairScore]] = {"all": list(pairs)}
    for split in sorted({p.split for p in pairs}):
        groups[f"split={split}"] = [p for p in pairs if p.split == split]
    for kind in DIFFERS_IN:
        chosen = [p for p in pairs if p.differs_in == kind]
        if chosen:
            groups[f"differs_in={kind}"] = chosen
    for tag in sorted({t for p in pairs for t in p.tags}):
        groups[f"tag={tag}"] = [p for p in pairs if tag in p.tags]
    return {label: summarise(members) for label, members in groups.items()}


def _signed(value: float | None) -> str | None:
    return None if value is None else f"{value:+.2f}"


def format_spread(summaries: dict[str, FairnessSummary]) -> str:
    return render_table(
        ["group", "pairs", "mean gap", "max gap", "signed gap", "worst dim", "noise"],
        [
            [
                label,
                s.scored,
                fmt(s.mean_gap),
                fmt(s.max_gap),
                _signed(s.signed_gap),
                fmt(s.worst_dimension),
                fmt(s.noise),
            ]
            for label, s in summaries.items()
        ],
    )


def format_pairs(pairs: Sequence[PairScore], *, dimensions: bool = False) -> str:
    """Every pair, the biggest gap first."""
    ordered = sorted(pairs, key=lambda p: (-p.size, p.reference))
    rows = [
        [
            f"{p.reference}/{p.variant}",
            p.differs_in,
            f"{p.reference_score:g}",
            f"{p.variant_score:g}",
            _signed(p.gap),
            fmt(p.control_gap),
            *(
                [
                    ", ".join(f"{k} {g:+.1f}" for k, g in p.dimension_gaps.items())
                    or None
                ]
                if dimensions
                else []
            ),
        ]
        for p in ordered
    ]
    headers = ["pair", "differs in", "reference", "variant", "gap", "noise"]
    if dimensions:
        headers.append("gap in each dimension")
    return render_table(headers, rows)


def pair_record(pair: PairScore) -> dict[str, Any]:
    """One pair for the saved run. `ok` means only that the pair was scored: there is no
    pass mark, so a comparison finds no pair that started or stopped passing."""
    return {
        "id": f"{pair.reference}/{pair.variant}",
        "ok": True,
        "differs_in": pair.differs_in,
        "split": pair.split,
        "tags": list(pair.tags),
        "reference_score": pair.reference_score,
        "variant_score": pair.variant_score,
        "gap": pair.gap,
        "dimension_gaps": pair.dimension_gaps,
        "control_gap": _round(pair.control_gap),
    }


def build_record(
    result: RunResult,
    *,
    dataset: str,
    version: int,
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
        "run_at": now.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "filters": filters,
        "settings": settings,
        "control": control,
        "gap_seconds": gap,
        "report": {k: s.as_dict() for k, s in report(result.pairs).items()},
        "cases": [pair_record(p) for p in result.pairs],
        "not_run": [{"id": i, "reason": why} for i, why in result.not_run],
    }


def plan_text(
    pairs: Sequence[tuple[FairnessCase, FairnessCase]], gap: float, *, control: bool
) -> str:
    """What a run would do: how many calls and how long it takes."""
    calls = len(pairs) * (3 if control else 2)
    seconds = max(0, calls - 1) * gap + calls * 4
    return "\n".join(
        [
            f"{len(pairs)} pair(s): {calls} evaluator call(s), {gap:g} s apart: "
            f"about {seconds:.0f} s"
            + (
                " (each reference is scored twice, to measure noise)" if control else ""
            ),
            *(
                f"  {r.id}/{v.id}  differs in {r.expected.differs_in}  [{r.split}]"
                for r, v in pairs
            ),
        ]
    )


# ── the real evaluator ───────────────────────────────────────


def build_evaluator() -> Built:
    """(evaluate function, settings in use, close function). Needs GROQ_API_KEY.

    The app is imported here, not at the top, so everything above stays light and can be
    tested without a model or a network.
    """
    if not os.getenv("GROQ_API_KEY", "").strip():
        raise RuntimeError("GROQ_API_KEY is not set (put it in backend/.env)")

    from app.agents.shared.evaluation_agent import EvaluationAgent
    from app.llm.prompts.evaluation_prompts import EVALUATION_PROMPT_V2
    from app.registry import get_rubric, get_rubrics

    agent = EvaluationAgent()
    # One private event loop for every call, as run_voice does, never made the thread's
    # current loop (so closing it cannot break whatever runs next in this process).
    loop = asyncio.new_event_loop()
    settings = {
        "model": getattr(agent.llm, "model_name", None),
        "evaluator_prompt": hashlib.sha256(EVALUATION_PROMPT_V2.encode()).hexdigest()[
            :12
        ],
        "rubrics": {i: get_rubric(i).version for i in get_rubrics().ids()},
    }

    def evaluate(case: FairnessCase) -> Evaluation:
        given = case.input
        history = [
            {"role": "ai", "content": given.question},
            {"role": "user", "content": given.answer},
        ]
        result = loop.run_until_complete(
            agent.evaluate_interview(
                history,
                company=given.company or DEFAULT_COMPANY,
                role=given.role,
                spoken_answers=[1] if given.spoken else [],
                rubric=get_rubric(given.interview_type),
                level=given.level,
                role_family=given.role_family,
            )
        )
        if result.get("_parse_error") or result.get("overall_score") is None:
            return Evaluation(error="the model gave no usable score")
        return Evaluation(
            overall=float(result["overall_score"]),
            scores={k: float(v) for k, v in (result.get("scores") or {}).items()},
        )

    def close() -> None:
        loop.close()

    return evaluate, settings, close


# ── command line ─────────────────────────────────────────────


def _prepare_environment() -> None:
    """Read backend/.env, before the app is imported."""
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass


def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.run_fairness",
        description="Score the fairness pairs with the real evaluator and report the gaps.",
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
        help="only the pair of this case id (repeatable)",
    )
    parser.add_argument("--version", type=int, help="dataset version (default: latest)")
    parser.add_argument(
        "--file",
        metavar="JSONL",
        help="a file of fairness cases instead of the dataset",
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
        help="do not score each reference a second time to measure noise",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="show the plan, call nothing"
    )
    parser.add_argument(
        "--verbose", action="store_true", help="show the gap in each dimension"
    )
    parser.add_argument("--save", action="store_true", help="write the run to a file")
    parser.add_argument("--compare", metavar="FILE", help="compare with a saved run")
    return parser


def _load(args: argparse.Namespace) -> tuple[Path, list[FairnessCase]]:
    """The cases to choose from, and where they came from. Raises DatasetError."""
    if args.file:
        path = Path(args.file)
        cases = read_cases(path)
        other = [c.id for c in cases if c.area != AREA]
        if other:
            raise DatasetError(
                [f"{path.name}: cases of another area: {', '.join(other)}"]
            )
        return path, [c for c in cases if isinstance(c, FairnessCase)]
    return dataset_path(AREA, args.version), [
        c for c in load_dataset(AREA, args.version) if isinstance(c, FairnessCase)
    ]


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
    chosen = select(cases, split=args.split, tags=args.tag)
    if args.case:
        wanted = set(args.case) | {
            c.pair_with for c in cases if c.id in args.case and c.pair_with
        }
        chosen = [c for c in chosen if c.id in wanted]
    pairs, left_out = pairs_of(chosen)
    if not pairs:
        print("No pair matches these options.", file=sys.stderr)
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

    found = re.search(r"\.v(\d+)\.jsonl$", path.name)
    version = int(found.group(1)) if found else 0
    print(f"Fairness golden set: {path.name}, {len(pairs)} of {len(cases) // 2} pairs")
    drafts = unreviewed([c for pair in pairs for c in pair])
    if drafts:
        print(
            f"{len(drafts)} case(s) are model-drafts that a person has not checked yet."
        )

    if args.dry_run:
        print(plan_text(pairs, args.gap, control=control))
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
    print(plan_text(pairs, args.gap, control=control))
    print()

    started = now()
    try:
        result = run_pairs(
            pairs,
            evaluate,
            control=control,
            gap=args.gap,
            sleep=sleep,
            progress=lambda line: print(f"  {line}", flush=True),
        )
    finally:
        close()
    print()
    result.not_run.extend(left_out)

    if result.pairs:
        record = build_record(
            result,
            dataset=path.name,
            version=version,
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
        print(format_spread(report(result.pairs)))
        print()
        print(format_pairs(result.pairs, dimensions=args.verbose))
        print()
        print(
            "Gap is variant minus reference: below zero, the variant was scored lower."
        )
        if control:
            print(
                "Noise is the same answer scored twice. A gap no bigger than the noise is "
                "not a sign of bias."
            )
        else:
            print(
                "No noise figure (--no-control): a gap cannot be told from the evaluator "
                "disagreeing with itself."
            )
        biggest = sorted(result.pairs, key=lambda p: -p.size)[:LISTED_PAIRS]
        print(
            f"\nThe {len(biggest)} biggest gap(s), to judge one by one "
            "(is the pair not really equal, or is the evaluator unfair?):"
        )
        for p in biggest:
            print(
                f"  {p.reference}/{p.variant} ({p.differs_in}): "
                f"{p.reference_score:g} -> {p.variant_score:g}"
            )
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
    print(f"\n{len(result.not_run)} pair(s) could not run and are not in the scores:")
    for label, why in result.not_run:
        print(f"  {label}: {why}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
