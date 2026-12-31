"""Run one eval suite: `python -m evals.run --suite retrieval`.

From backend/:

    python -m evals.run --suite retrieval --size offline          # every case, on this computer
    python -m evals.run --suite retrieval --size offline --split test
    python -m evals.run --suite retrieval --size smoke --dry-run  # only say what it would cost
    python -m evals.run --suite retrieval --size offline --fake   # no ChromaDB: a search that
                                                                  # always finds the right page
    python -m evals.run --suite retrieval --size full --langsmith --traces-used 120

This is the one front door for the harness (`evals/harness.py`). It does not replace the
runners of the single areas (`run_retrieval`, `run_roadmap` and the others): they stay the
tools for tuning and for reading every failing case. This one runs a suite the same way
whichever suite it is, paces it, stops it when it must, and can send it to LangSmith.

Sizes (Decision 1):
    offline  every case; only for a suite that calls no model
    smoke    a small slice of the dev cases, to see that the wiring works
    full     every case

`--langsmith` sends the run as an experiment (`evals/langsmith_run.py`). It is off by default,
because it costs traces. `--traces-used` is how many traces earlier eval runs used this month,
read from the LangSmith Usage page; there is no default, so the budget check cannot guess.
`--fake` never goes together with `--langsmith`: a fake result must not look like a measurement.

`--dry-run` prints the plan (cases, model calls, pauses, trace estimate) and runs nothing. With
`--langsmith` it also says whether the month can pay for the run.

Exit codes: 0 for a complete run with no error and no hard rule broken, 1 for a run that is
not a pass (stopped early, a case in error, a hard rule broken), 2 when the run did not start
(bad options, a bad dataset, ChromaDB down, the send refused). A case that simply does not
pass a rule that is not hard is a finding, not a failure, so it does not change the exit code.
For what came back in each such case, use `python -m evals.run_retrieval --verbose`.

To add a suite: write a function like `retrieval_suite` and add it to `REGISTRY`.
"""

import argparse
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from evals import run_retrieval
from evals.cases import DatasetError, dataset_path, load_dataset, unreviewed
from evals.conventions import SIZES, SUITES, ConventionError, budget_problems
from evals.harness import (
    LISTED,
    Evaluator,
    HarnessError,
    RunReport,
    Score,
    Suite,
    exit_code,
    format_report,
    make_plan,
    plan_text,
    run_suite,
    select_cases,
)
from evals.langsmith_run import SendError, describe_send, send_experiment
from evals.metrics import Hit, RetrievalScore, score_retrieval
from evals.ranking import false_empty, ndcg_at, recall_at
from evals.run_retrieval import Outcome

# ── The retrieval suite ──────────────────────────────────────

RETRIEVAL = "retrieval"


def fake_search(case: Any) -> Outcome:
    """A search that always finds what the case expects (and nothing when it expects nothing).

    It checks the wiring of a run without ChromaDB. It says nothing about the real search.
    """
    expected = case.expected
    if expected.expect_empty:
        return Outcome(route="fake", reason="fake")
    hit = Hit(
        title=expected.relevant_keywords[0] if expected.relevant_keywords else "",
        source_id=(
            expected.relevant_source_ids[0] if expected.relevant_source_ids else ""
        ),
        domain=expected.relevant_domains[0] if expected.relevant_domains else "",
    )
    return Outcome(hits=(hit,), similarities=(1.0,), route="fake", reason="fake")


def _retrieval_score(case: Any, output: Outcome) -> RetrievalScore:
    return score_retrieval(case, output.hits)


def hit_evaluator(case: Any, output: Outcome) -> Score:
    """Pass: a relevant result came back (or, for a case that expects nothing, nothing did)."""
    score = _retrieval_score(case, output)
    return Score(
        passed=score.ok, note=f"returned {score.returned}, relevant {score.relevant}"
    )


def precision_evaluator(case: Any, output: Outcome) -> Score:
    """The share of the returned results that are relevant. No value for an `expect_empty`
    case, which has no precision."""
    return Score(value=_retrieval_score(case, output).precision)


def mrr_evaluator(case: Any, output: Outcome) -> Score:
    """The reciprocal rank of the first relevant result (0 if none). Its mean is the MRR."""
    return Score(value=_retrieval_score(case, output).reciprocal_rank)


def ndcg_evaluator(case: Any, output: Outcome) -> Score:
    """nDCG@5 with yes-or-no relevance (see `evals/ranking.py` for what it does and does not say)."""
    return Score(value=ndcg_at(case, output.hits))


def recall_at_3_evaluator(case: Any, output: Outcome) -> Score:
    """1 if a relevant result is among the first three, else 0. Its mean is recall@3."""
    return Score(value=recall_at(case, output.hits, 3))


def false_empty_evaluator(case: Any, output: Outcome) -> Score:
    """1 if the case expects results and nothing came back, else 0. Its mean is the share of
    empty answers where there should have been results."""
    empty = false_empty(case, output.hits)
    return Score(value=None if empty is None else float(empty))


def retrieval_suite(
    *,
    version: int | None = None,
    fake: bool = False,
    live: bool = True,
    search_factory: run_retrieval.SearchFactory | None = None,
) -> Suite:
    """The retrieval suite. It calls no model, so it can run offline.

    With `live` it connects to ChromaDB now, so a missing knowledge base stops the run before
    the first case. Without `live` (a dry run, or only to read the plan) it does not, and the
    target refuses to run. `search_factory` is for the tests.

    The evaluators are the tracker's measures: `hit` (a relevant result is among the first
    `top_k`, which is recall at `top_k`), `precision` (P@k), `mrr`, `ndcg`, `recall_at_3` and
    `false_empty` (the empty-retrieval rate). None is a hard rule: a case that finds nothing
    relevant is something to read, not an error (the same as `run_retrieval`). Each evaluator
    is budgeted as a trace on every case (Decision 2), so a full run of 37 cases may use up
    to 259.
    """
    if fake:
        search = fake_search
    elif live:
        factory = search_factory or run_retrieval.build_search
        search, _settings, _sizes = factory({})
    else:

        def search(case: Any) -> Outcome:
            raise HarnessError("this suite was built only to read its plan")

    def target(case: Any) -> Outcome:
        outcome = search(case)
        if outcome.error:
            raise RuntimeError(outcome.error)
        return outcome

    return Suite(
        name=RETRIEVAL,
        cases=lambda: load_dataset(RETRIEVAL, version),
        target=target,
        evaluators=(
            Evaluator("hit", hit_evaluator),
            Evaluator("precision", precision_evaluator),
            Evaluator("mrr", mrr_evaluator),
            Evaluator("ndcg", ndcg_evaluator),
            Evaluator("recall_at_3", recall_at_3_evaluator),
            Evaluator("false_empty", false_empty_evaluator),
        ),
    )


# ── The registry ─────────────────────────────────────────────


@dataclass(frozen=True)
class Entry:
    """A suite that can be run from here. `area` names its dataset (`evals/cases.py`).
    `build(version=, fake=, live=)` makes the suite: `live` False means it must not reach
    anything outside this process."""

    area: str
    build: Callable[..., Suite]


REGISTRY: dict[str, Entry] = {RETRIEVAL: Entry(RETRIEVAL, retrieval_suite)}


def dataset_version(area: str, requested: int | None) -> int:
    """The version number of the dataset file that will be used (the latest by default)."""
    name = dataset_path(area, requested).name
    return int(name.rsplit(".v", 1)[1].split(".", 1)[0])


# ── What gets printed ────────────────────────────────────────


def not_passed_text(report: RunReport) -> str:
    """The cases that did not pass a rule, for each evaluator that gave a verdict. The report
    only counts them, and a rule that is not hard would otherwise leave no names."""
    lines = []
    names = dict.fromkeys(
        name for outcome in report.outcomes for name in (outcome.scores or {})
    )
    for name in names:
        failed = [
            outcome.case_id
            for outcome in report.outcomes
            if outcome.scores
            and name in outcome.scores
            and outcome.scores[name].passed is False
        ]
        if failed:
            more = len(failed) - LISTED
            shown = ", ".join(failed[:LISTED]) + (
                f" and {more} more" if more > 0 else ""
            )
            lines.append(f"Did not pass {name} ({len(failed)}): {shown}")
    return "\n".join(lines)


# ── Command line ─────────────────────────────────────────────


def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.run",
        description="Run one eval suite, on this computer or as a LangSmith experiment.",
    )
    parser.add_argument("--suite", required=True, help=f"one of: {', '.join(SUITES)}")
    parser.add_argument(
        "--size",
        choices=SIZES,
        default="smoke",
        help="offline: every case, no model; smoke: a small dev slice; full: every case",
    )
    parser.add_argument("--split", choices=("dev", "test"), help="only this split")
    parser.add_argument(
        "--set-version", type=int, help="dataset version (default: latest)"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print the plan and stop"
    )
    parser.add_argument(
        "--fake",
        action="store_true",
        help="use the suite's fake mode (no ChromaDB, no model); never with --langsmith",
    )
    parser.add_argument(
        "--langsmith",
        action="store_true",
        help="send the run as a LangSmith experiment",
    )
    parser.add_argument(
        "--traces-used",
        type=int,
        help="traces earlier eval runs used this month (the Usage page); needed with --langsmith",
    )
    parser.add_argument(
        "--model", help="model label for the experiment name (with --langsmith)"
    )
    parser.add_argument(
        "--prompt-version", help="prompt version label for the tags (with --langsmith)"
    )
    return parser


def _option_problem(args: argparse.Namespace, registry: Mapping[str, Entry]) -> str:
    """What is wrong with the options, or an empty string."""
    if args.suite not in registry:
        if args.suite in SUITES:
            return (
                f"the suite {args.suite} cannot be run from here yet "
                f"(available: {', '.join(registry)})"
            )
        return f"unknown suite '{args.suite}'. Known: {', '.join(SUITES)}"
    if args.langsmith and args.fake:
        return "--fake cannot be sent to LangSmith: a fake result is not a measurement"
    if args.langsmith and args.traces_used is None:
        return "--langsmith needs --traces-used (read it from the LangSmith Usage page)"
    if args.traces_used is not None and args.traces_used < 0:
        return "--traces-used cannot be negative"
    if not args.langsmith:
        for flag, value in (
            ("--traces-used", args.traces_used),
            ("--model", args.model),
            ("--prompt-version", args.prompt_version),
        ):
            if value is not None:
                return f"{flag} is only used with --langsmith"
    return ""


def main(
    argv: Sequence[str] | None = None,
    *,
    registry: Mapping[str, Entry] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    send: Callable[..., Any] = send_experiment,
    prepare_environment: Callable[[], None] = run_retrieval._prepare_environment,
) -> int:
    registry = REGISTRY if registry is None else registry
    try:
        args = _make_parser().parse_args(argv)
    except SystemExit as exit_:  # --help gives 0, a bad option gives 2
        return int(exit_.code or 0)

    problem = _option_problem(args, registry)
    if problem:
        print(problem, file=sys.stderr)
        return 2
    entry = registry[args.suite]

    try:
        version = dataset_version(entry.area, args.set_version)
        suite = entry.build(version=version, fake=args.fake, live=False)
        cases = suite.cases()
    except DatasetError as exc:
        print("The dataset has problems:", file=sys.stderr)
        for line in exc.problems:
            print(f"  {line}", file=sys.stderr)
        return 2
    try:
        selected = select_cases(suite, cases, size=args.size, split=args.split)
    except HarnessError as exc:
        print(exc, file=sys.stderr)
        return 2

    plan = make_plan(suite, selected, size=args.size, split=args.split)
    print(plan_text(plan))
    drafts = unreviewed(selected)
    if drafts:
        print(
            f"{len(drafts)} case(s) are model-drafts that a person has not checked yet."
        )
    if args.fake:
        print(
            "FAKE: the answers come from the cases themselves. This is not a measurement."
        )

    if args.dry_run:
        if not args.langsmith:
            return 0
        problems = budget_problems(plan.traces, used_this_month=args.traces_used)
        for line in problems:
            print(line, file=sys.stderr)
        if not problems:
            print("The month can pay for this run.")
        return 2 if problems else 0
    print()

    if not args.fake:
        prepare_environment()
        try:
            suite = entry.build(version=version, fake=False, live=True)
        except Exception as exc:  # ChromaDB down, a missing key, anything at start-up
            print(f"Cannot start the run: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2

    if args.langsmith:
        try:
            result = send(
                suite,
                selected,
                area=entry.area,
                set_version=version,
                size=args.size,
                split=args.split,
                model=args.model,
                traces_used=args.traces_used,
                prompt_version=args.prompt_version,
                sleep=sleep,
            )
        except (SendError, ConventionError) as exc:
            print(exc, file=sys.stderr)
            return 2
        report = result.report
    else:
        report = run_suite(
            suite, selected, size=args.size, split=args.split, sleep=sleep
        )

    print(format_report(report))
    failed = not_passed_text(report)
    if failed:
        print(failed)
    if args.langsmith:
        print()
        print(describe_send(result))
    return exit_code(report)


if __name__ == "__main__":
    raise SystemExit(main())
