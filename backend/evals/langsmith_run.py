"""Send one eval experiment to LangSmith, under the rules of Decisions 2 and 6.

The harness runs a suite on the owner's computer (`evals/harness.py`). This file does the same
run through LangSmith's `evaluate()`, so the experiment can be read and compared there. It is
only used when the owner asks for it, because it costs traces (`evals/conventions.py`).

What it does that a plain `evaluate()` call would not:

    - It refuses to start when the month cannot pay for the run (the owner gives how many
      traces earlier eval runs used, read from the Usage page).
    - It uses a client with the anonymizer, and refuses a client without one. Evaluator runs are
      sent with tracing forced on, so the client is the only protection (rule g, Decision 6).
    - It replaces the SDK's git function while the experiment runs, so the experiment's
      metadata carries the commit, the branch and the dirty flag, not the name and email of
      the last commit's author (P10-17).
    - It puts the tags on the target's runs, because the pinned `evaluate()` has no `tags`
      parameter (P10-18), and names and labels the experiment from `conventions.py`.
    - It runs one case at a time with the harness's own `Run`, so the pauses, the no-retry rule
      and the stop at the first `StopRun` hold here too. The SDK swallows a target's error and
      carries on, so the run state is a latch: once it has stopped, every later case is refused
      without calling the target.
    - It scores each case once, with the harness's evaluators, and reports those scores to
      LangSmith as feedback. The evaluators are not run a second time.

The target gets only the example's inputs from the SDK. A case is found again from its inputs,
written the way the upload writes them, so two selected cases must not have the same inputs.

Nothing here runs unless `send_experiment` is called, and the tests give it a fake client.
"""

import json
import os
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, is_dataclass
from typing import Any

from app.observability.tracing import build_anonymizer
from evals.conventions import (
    TraceEstimate,
    budget_problems,
    estimate_traces,
    experiment_metadata,
    experiment_prefix,
    experiment_tags,
)
from evals.harness import Run, RunReport, Score, StopRun, Suite
from evals.langsmith_upload import build_example, dataset_name

# The parts of the SDK's git information that are sent. The author's name and email are not.
KEEP_GIT = ("commit", "branch", "dirty")

# The key is read from these, in this order (the SDK reads the same two).
KEY_NAMES = ("LANGSMITH_API_KEY", "LANGCHAIN_API_KEY")

# How many ids a refusal lists before it says "and N more".
LISTED = 5


class SendError(ValueError):
    """Nothing was sent: the budget, the client or the dataset is not right."""


# ── The client ───────────────────────────────────────────────


def api_key(environ: Mapping[str, str] | None = None) -> str:
    """The LangSmith key from the environment, or a refusal."""
    env = os.environ if environ is None else environ
    for name in KEY_NAMES:
        value = env.get(name)
        if value:
            return value
    raise SendError(f"no LangSmith key: set {KEY_NAMES[0]} in backend/.env")


def build_eval_client(
    environ: Mapping[str, str] | None = None, *, client_class: Any = None
) -> Any:
    """A LangSmith client with the anonymizer (`app.observability.tracing`).

    It does not depend on `LANGCHAIN_TRACING_V2`: the owner asked for this run. `client_class`
    is for the tests, because creating the real client makes the SDK contact LangSmith.
    """
    key = api_key(environ)
    anonymizer = build_anonymizer()
    if anonymizer is None:
        raise SendError("the anonymizer is not available, so nothing is sent")
    if client_class is None:
        try:
            from langsmith import Client
        except ImportError as exc:
            raise SendError(
                "the langsmith package is not installed (pip install langsmith)"
            ) from exc
        client_class = Client
    return client_class(api_key=key, anonymizer=anonymizer)


def require_anonymizer(client: Any) -> None:
    """Refuse a client that would send text unmasked."""
    if getattr(client, "_anonymizer", None) is None:
        raise SendError("the client has no anonymizer, so nothing is sent")


# ── The git information ──────────────────────────────────────


def reduced_git_info(info: Mapping[str, Any] | None) -> dict[str, Any]:
    """Only `commit`, `branch` and `dirty` of what the SDK read from git."""
    return {key: info[key] for key in KEEP_GIT if info and key in info}


@contextmanager
def limited_git_info(env_module: Any = None):
    """While the block runs, the SDK's `get_git_info` gives the reduced information.

    The SDK reads it with `langsmith.env.get_git_info()` when it makes the experiment and
    writes the result into the experiment's metadata. The function is put back afterwards,
    even when the block raises.
    """
    if env_module is None:
        from langsmith import env as env_module
    real = env_module.get_git_info

    def reduced(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return reduced_git_info(real(*args, **kwargs))

    env_module.get_git_info = reduced
    try:
        yield
    finally:
        env_module.get_git_info = real


# ── Cases and examples ───────────────────────────────────────


def canonical(inputs: Mapping[str, Any]) -> str:
    """The inputs of an example as one string, the same for equal inputs."""
    return json.dumps(inputs, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def default_inputs_of(case: Any) -> dict[str, Any]:
    """The inputs of a case as the upload writes them."""
    return build_example(case)["inputs"]


def _listed(items: Sequence[str]) -> str:
    shown = ", ".join(items[:LISTED])
    more = len(items) - LISTED
    return f"{shown} and {more} more" if more > 0 else shown


def match_examples(
    selected: Sequence[Any],
    remote: Sequence[Any],
    inputs_of: Callable[[Any], Mapping[str, Any]] = default_inputs_of,
) -> tuple[list[Any], dict[str, Any]]:
    """The LangSmith examples for the selected cases, and a table from inputs to case.

    Refuses when two selected cases have the same inputs (the target could not tell them
    apart), when a case is not in LangSmith, when it is there twice, or when its inputs in
    LangSmith differ from the file (the upload is out of date).
    """
    by_inputs: dict[str, Any] = {}
    same: list[str] = []
    for case in selected:
        key = canonical(inputs_of(case))
        if key in by_inputs:
            same.append(case.id)
        by_inputs[key] = case
    if same:
        raise SendError(
            f"these cases have the same inputs as an earlier case: {_listed(same)}"
        )
    remote_by_id: dict[str, Any] = {}
    twice: list[str] = []
    for example in remote:
        case_id = (example.metadata or {}).get("case_id")
        if case_id in remote_by_id:
            twice.append(str(case_id))
        remote_by_id[case_id] = example
    if twice:
        raise SendError(f"cases that are in LangSmith twice: {_listed(twice)}")
    missing = [case.id for case in selected if case.id not in remote_by_id]
    if missing:
        raise SendError(
            f"cases that are not in LangSmith: {_listed(missing)}. "
            "Run python -m evals.langsmith_upload first"
        )
    stale = [
        case.id
        for case in selected
        if canonical(remote_by_id[case.id].inputs) != canonical(inputs_of(case))
    ]
    if stale:
        raise SendError(
            f"cases whose inputs in LangSmith differ from the file: {_listed(stale)}. "
            "Run python -m evals.langsmith_upload first"
        )
    return [remote_by_id[case.id] for case in selected], by_inputs


# ── What goes to LangSmith ───────────────────────────────────


def _default(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return repr(value)


def jsonable(value: Any) -> Any:
    """A target's output as plain JSON values, for LangSmith's screen."""
    return json.loads(json.dumps(value, default=_default))


def feedback_for(name: str, score: Score) -> list[dict[str, Any]]:
    """A score as LangSmith feedback: the value under the evaluator's name, and a verdict as
    1 or 0 under `<name>.passed` (or under the name itself when there is no value). A score
    with only a note is `no verdict` with the note as its comment, because the SDK refuses
    a result that has neither a score nor a value. A score with nothing gives no feedback.
    """
    verdict = None if score.passed is None else float(score.passed)
    results: list[dict[str, Any]] = []
    if score.value is not None:
        results.append({"key": name, "score": score.value})
        if verdict is not None:
            results.append({"key": f"{name}.passed", "score": verdict})
    elif verdict is not None:
        results.append({"key": name, "score": verdict})
    elif score.note:
        results.append({"key": name, "value": "no verdict"})
    if score.note:
        results[0]["comment"] = score.note
    return results


def make_target(
    run: Run,
    by_inputs: Mapping[str, Any],
    *,
    tags: Sequence[str],
    traceable: Callable[..., Any],
) -> Callable[..., Any]:
    """The function `evaluate()` calls for each example, traced with the experiment's tags.

    It runs the case with the harness's `Run`. A case the run did not run (it had stopped, or
    this case stopped it) raises `StopRun`, and a case whose target failed raises an error,
    so LangSmith shows both as errors. The SDK catches them and goes on to the next example;
    the `Run` is what makes the later ones refuse.
    """

    def target(inputs: dict[str, Any]) -> dict[str, Any]:
        case = by_inputs.get(canonical(inputs))
        if case is None:
            raise RuntimeError("an example that was not selected for this run")
        outcome = run.step(case)
        if outcome is None:
            raise StopRun(run.stopped)
        if outcome.status == "error":
            raise RuntimeError(outcome.error)
        return {"output": jsonable(outcome.output)}

    return traceable(name="target", tags=list(tags))(target)


def make_evaluators(
    suite: Suite, run: Run, by_inputs: Mapping[str, Any]
) -> list[Callable[..., Any]]:
    """One function for each evaluator of the suite. It reports the score the `Run` already
    worked out, so nothing is scored twice."""

    def build(name: str) -> Callable[..., Any]:
        def report_score(run_: Any, example: Any) -> dict[str, Any]:
            case = by_inputs.get(canonical(example.inputs))
            outcome = run.outcomes.get(case.id) if case is not None else None
            if outcome is None or outcome.scores is None or name not in outcome.scores:
                return {"results": []}
            return {"results": feedback_for(name, outcome.scores[name])}

        report_score.__name__ = name
        return report_score

    return [build(evaluator.name) for evaluator in suite.evaluators]


# ── Sending ──────────────────────────────────────────────────


@dataclass(frozen=True)
class SendResult:
    """What was sent and how the run went."""

    report: RunReport
    experiment: str
    dataset: str
    estimate: TraceEstimate


def send_experiment(
    suite: Suite,
    selected: Sequence[Any],
    *,
    area: str,
    set_version: int,
    size: str,
    split: str | None,
    model: str | None,
    traces_used: int,
    prompt_version: str | None = None,
    client: Any = None,
    evaluate: Callable[..., Any] | None = None,
    traceable: Callable[..., Any] | None = None,
    inputs_of: Callable[[Any], Mapping[str, Any]] = default_inputs_of,
    sleep: Callable[[float], None] = time.sleep,
    environ: Mapping[str, str] | None = None,
    env_module: Any = None,
) -> SendResult:
    """Run the selected cases of a suite as a LangSmith experiment.

    `traces_used` is how many traces earlier eval runs used this month. The owner reads it on
    the Usage page, so there is no default. Refusals (`SendError`, or `ConventionError` for a
    bad name or label) come before anything is sent. The checks run in this order: labels,
    budget, client, dataset.
    """
    prefix = experiment_prefix(
        suite.name, size=size, set_version=set_version, model=model
    )
    tags = experiment_tags(
        suite.name, size=size, split=split, model=model, prompt_version=prompt_version
    )
    name = dataset_name(area, set_version)
    metadata = experiment_metadata(
        {
            "suite": suite.name,
            "size": size,
            "split": split,
            "dataset": name,
            "set_version": set_version,
            "model": model,
            "prompt_version": prompt_version,
            "cases": len(selected),
            "repeats": 1,
        }
    )
    estimate = estimate_traces(len(selected), evaluators=len(suite.evaluators))
    problems = budget_problems(estimate, used_this_month=traces_used)
    if problems:
        raise SendError("; ".join(problems))

    client = client if client is not None else build_eval_client(environ)
    require_anonymizer(client)
    if not client.has_dataset(dataset_name=name):
        raise SendError(
            f"the dataset {name} is not in LangSmith. "
            "Run python -m evals.langsmith_upload first"
        )
    examples, by_inputs = match_examples(
        selected, list(client.list_examples(dataset_name=name)), inputs_of
    )

    if evaluate is None:
        from langsmith.evaluation import evaluate
    if traceable is None:
        from langsmith import traceable

    run = Run(suite, size=size, split=split, sleep=sleep)
    target = make_target(run, by_inputs, tags=tags, traceable=traceable)
    with limited_git_info(env_module):
        results = evaluate(
            target,
            data=examples,
            evaluators=make_evaluators(suite, run, by_inputs),
            metadata=metadata,
            experiment_prefix=prefix,
            max_concurrency=0,
            client=client,
        )
    return SendResult(
        report=run.report(selected),
        experiment=getattr(results, "experiment_name", None) or prefix,
        dataset=name,
        estimate=estimate,
    )


def describe_send(result: SendResult) -> str:
    """Two lines about what was sent, for the screen."""
    return (
        f"Experiment {result.experiment} on the dataset {result.dataset}.\n"
        f"It should have cost between {result.estimate.lower} and {result.estimate.upper} "
        "traces. Read the Usage page for what it really cost, and give that figure next time."
    )
