"""Names, labels and the trace estimate for an eval experiment.

An experiment is one run of a suite over a dataset. LangSmith keeps it, and two runs can only
be compared later if each says what it was: which suite, how big, which dataset version,
which model, which prompt. It also costs traces, and the free plan allows about 5,000 a
month for the whole account (`docs/architecture/tracing.md`). This file holds the three
small rules that the harness (Task 4) follows, so they are decided and tested before it exists
(Decision 2 in `docs/architecture/evaluation.md`):

    - `experiment_prefix`   the name an experiment gets (LangSmith adds its own suffix),
    - `experiment_tags` and `experiment_metadata`
                            the labels on it, from a fixed vocabulary,
    - `estimate_traces` and `budget_problems`
                            how many traces a run may cost, and whether the month can pay.

Labels are strict on purpose. The installed LangSmith SDK cannot mask metadata, so nothing
free-form may go into a tag or a metadata value: an unknown key, or a value that is not a short
lower-case label, raises `ConventionError`. The message names the key and never repeats the
value. (The app's own `build_run_config` drops bad labels quietly, because a typo must not
break a request. An eval run is started by a developer, who is better served by an error.)

Nothing here calls LangSmith or a model.
"""

import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional

from app.observability.tracing import PROJECT_NAMES
from evals.cases import SPLITS

# The project for traces the harness starts itself, never production (Decision 6, rule g).
# `evaluate()` does not use it: it puts each experiment in a project of its own and the
# evaluator runs in one called `evaluators` (Decision 2, choice a).
EVAL_PROJECT = PROJECT_NAMES["ci"]
PRODUCTION_PROJECT = PROJECT_NAMES["prod"]

# One name for each suite the harness runs (`python -m evals.run --suite X`). A suite is added
# here by the task that builds it (see the table in Decision 1).
SUITES = (
    "resume_parser",
    "ats",
    "skill_gap",
    "jd_analyzer",
    "retrieval",
    "answers",
    "roadmap",
    "interview",
    "evaluator",
    "recruiter",
    "fairness",
    "judge",
    "skills",
    "voice",
    "qa",
)

# offline: no model call. smoke: a small fixed slice. full: every case (Decision 1, choice h).
SIZES = ("offline", "smoke", "full")

# Traces a month set aside for eval runs: the "Eval runs" row of the split in Decision 1.
EVAL_TRACES_PER_MONTH = 2_000

# The experiment name stays short enough to read in a list.
MAX_PREFIX_CHARS = 64

# The same shape as a label in `app.observability.tracing` (its `_SLUG`), so a tag written by an
# eval run reads like one written by the app. A test keeps the two in step.
_LABEL = re.compile(r"^[a-z0-9][a-z0-9._/\-]{0,63}$")

# The only metadata keys an experiment may carry. Every value is a label, except the three that
# are counts. The SDK adds `git`, `dataset_version` and `dataset_splits` by itself and
# overwrites any key of those names, so they are not allowed here (`set_version` is the number
# in the file name, `air-mipp-<area>-v<N>`).
COUNT_KEYS = ("set_version", "cases", "repeats")
LABEL_KEYS = (
    "suite",
    "size",
    "split",
    "dataset",
    "model",
    "judge_model",
    "prompt_version",
    "rubric_version",
    "judge_prompt_version",
    "git_sha",
)
EXPERIMENT_METADATA_KEYS = frozenset(COUNT_KEYS + LABEL_KEYS)


class ConventionError(ValueError):
    """A name, label or number broke a convention. The message never repeats a label value."""


def _count(name: str, value: Any, minimum: int) -> int:
    """A whole number (a `bool` is not one) of at least `minimum`."""
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ConventionError(f"{name} must be a whole number of at least {minimum}")
    return value


def _label(name: str, value: Any) -> str:
    """A short lower-case label: letters, digits and . _ / - only, up to 64 characters."""
    if isinstance(value, str):
        candidate = value.strip().lower()
        if _LABEL.match(candidate):
            return candidate
    raise ConventionError(
        f"{name} must be a short lower-case label (no spaces or free text)"
    )


def _one_of(name: str, value: Any, allowed: tuple[str, ...]) -> str:
    if value not in allowed:
        raise ConventionError(f"{name} must be one of: {', '.join(allowed)}")
    return value


def _suite(value: Any) -> str:
    return _one_of("suite", value, SUITES)


def _size(value: Any) -> str:
    return _one_of("size", value, SIZES)


def _split(value: Any) -> str:
    return _one_of("split", value, SPLITS)


def slugify(text: str) -> str:
    """A model id such as `openai/gpt-oss-120b` as a name part: `openai-gpt-oss-120b`."""
    return re.sub(r"[^a-z0-9.]+", "-", text.lower()).strip("-.")


def experiment_prefix(
    suite: str, *, size: str, set_version: int, model: Optional[str] = None
) -> str:
    """`<suite>-v<N>-<size>[-<model>]`, for example `fairness-v1-smoke-openai-gpt-oss-120b`.

    The size is part of the name because a smoke run and a full run are not comparable.
    LangSmith adds a random suffix, so two runs with the same prefix do not clash.
    """
    parts = [
        _suite(suite),
        f"v{_count('set_version', set_version, 1)}",
        _size(size),
    ]
    if model is not None:
        model_part = slugify(model)
        if not model_part:
            raise ConventionError("model has no letters or digits to put in a name")
        parts.append(model_part)
    name = "-".join(parts)
    if len(name) > MAX_PREFIX_CHARS:
        raise ConventionError(
            f"the experiment name is {len(name)} characters; the limit is {MAX_PREFIX_CHARS}"
        )
    return name


def experiment_tags(
    suite: str,
    *,
    size: str,
    split: Optional[str] = None,
    model: Optional[str] = None,
    prompt_version: Optional[str] = None,
) -> list[str]:
    """`eval`, `suite:`, `size:`, and where given `split:`, `model:` and `prompt:`.

    `model:` and `prompt:` are written the way `build_run_config` writes them, so one filter
    finds both a request and an eval run.
    """
    tags = ["eval", f"suite:{_suite(suite)}", f"size:{_size(size)}"]
    if split is not None:
        tags.append(f"split:{_split(split)}")
    if model is not None:
        tags.append(f"model:{_label('model', model)}")
    if prompt_version is not None:
        tags.append(f"prompt:{_label('prompt_version', prompt_version)}")
    return tags


def experiment_metadata(items: Mapping[str, Any]) -> dict[str, Any]:
    """The metadata of an experiment, or `ConventionError` if a key or value is not allowed.

    A value of `None` is left out, so a caller can pass an optional value as it is.
    """
    result: dict[str, Any] = {}
    for key, value in items.items():
        if key not in EXPERIMENT_METADATA_KEYS:
            raise ConventionError(f"metadata key {key!r} is not allowed")
        if value is None:
            continue
        if key in COUNT_KEYS:
            result[key] = _count(key, value, 0)
        elif key == "suite":
            result[key] = _suite(value)
        elif key == "size":
            result[key] = _size(value)
        elif key == "split":
            result[key] = _split(value)
        else:
            result[key] = _label(key, value)
    return result


def require_eval_project(project: Optional[str] = None) -> str:
    """The project an experiment goes to: staging. Anything else, production above all, is refused."""
    if project is None or project == EVAL_PROJECT:
        return EVAL_PROJECT
    if project == PRODUCTION_PROJECT:
        raise ConventionError("eval runs never go to the production project")
    raise ConventionError(f"eval runs go to the project {EVAL_PROJECT}")


@dataclass(frozen=True)
class TraceEstimate:
    """How many traces a run may cost: at least `lower`, and at most `upper`."""

    lower: int
    upper: int


def estimate_traces(
    cases: int, *, repeats: int = 1, evaluators: int = 0
) -> TraceEstimate:
    """The least and the most traces a run can cost.

    Least: one trace for each case, each time it is run (Decision 1: "at least one trace for
    each case"). Most: every evaluator that runs on a case may add a trace of its own. Whether
    LangSmith counts evaluator runs is not known yet (open item P10-8), so the upper figure is
    the safe side. Calls the model makes inside a case are taken to belong to that case's trace (also
    unconfirmed, P10-8).
    """
    cases = _count("cases", cases, 0)
    repeats = _count("repeats", repeats, 1)
    evaluators = _count("evaluators", evaluators, 0)
    lower = cases * repeats
    return TraceEstimate(lower=lower, upper=lower * (1 + evaluators))


def budget_problems(
    estimate: TraceEstimate,
    *,
    used_this_month: int = 0,
    per_month: int = EVAL_TRACES_PER_MONTH,
) -> list[str]:
    """Why the month cannot pay for this run, or an empty list if it can.

    The run is checked at its upper figure, so an unknown evaluator cost cannot push the
    account over its cap. `used_this_month` is what earlier eval runs used, read from the
    LangSmith Usage page; nothing here can read it.
    """
    used = _count("used_this_month", used_this_month, 0)
    budget = _count("per_month", per_month, 0)
    left = max(budget - used, 0)
    if estimate.upper <= left:
        return []
    return [
        f"this run may use up to {estimate.upper} traces (at least {estimate.lower}); "
        f"{left} of the {budget} traces set aside for eval runs this month are left"
    ]
