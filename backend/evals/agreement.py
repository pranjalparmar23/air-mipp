"""How closely the evaluator's scores follow a person's: the ratings sheet and the numbers.

Calibration (Phase 9, task 16). A person rates each calibration answer on every dimension
of the rubric of its interview type. This file reads that sheet, works out the person's
overall score the way the app works out the evaluator's, and measures how far apart the two
are. It runs nothing and needs no network, no database and no model: the evaluator's scores
are handed in by `evals/run_calibration.py`.

The ratings sheet is a CSV file with one row for each answer and dimension:

    case_id,dimension,score,note
    cal-001,field_knowledge,7,
    cal-001,problem_solving,n/a,cannot be judged from one answer

`case_id` and `dimension` are filled in beforehand, and the person fills in `score`.
Other columns (the sheet may carry the question and answer so a person can read them
in the same file) are ignored. A score is a number from 0 to 10 (a decimal point, not a
comma). A blank score means not rated yet; `n/a` means the dimension cannot be judged from
this one answer (for example, follow-up questions in a one-question interview). An answer
counts only when every dimension has a score or `n/a` and at least one is a number.

**The person's overall score** is worked out as the app does it for the evaluator: the
weighted mean of the dimension scores, where a dimension marked `n/a` takes the weighted
mean of the others (so it neither helps nor hurts), rounded to one decimal place.

**The numbers.** For a set of (person, evaluator) overall scores:

    mean error    the average size of the gap, ignoring its sign
    bias          the average gap with its sign: above zero, the evaluator scores higher
    within        the share of answers where the gap is no more than the tolerance
    worst         the biggest gap
    pearson       how closely the scores move together, from -1 to 1
    spearman      the same for the order of the answers (ties share a rank)

A gap is the evaluator's overall minus the person's. There is no pass mark here: it is
agreed after the first reviewed run (see the dataset's README).
"""

import csv
import io
import math
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from app.registry.rubrics import Rubric, get_rubric
from evals.cases import CalibrationCase

SCORE_MIN = 0.0
SCORE_MAX = 10.0
# In the score column: this dimension cannot be judged from this answer.
NOT_RATABLE = "n/a"
TOLERANCE = 1.0  # a gap of this many points or less counts as agreement
# Fewer answers than this say nothing about how scores move together.
MIN_FOR_CORRELATION = 3
REQUIRED_COLUMNS = ("case_id", "dimension", "score")

# case id -> dimension -> the score, or None for `n/a`. A blank score is simply absent.
Ratings = dict[str, dict[str, float | None]]


class RatingsError(ValueError):
    """A ratings sheet that cannot be used. `problems` lists every mistake found, so one
    run shows them all instead of one at a time."""

    def __init__(self, problems: Sequence[str]):
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


# ── reading the sheet ────────────────────────────────────────


def _parse_score(text: str) -> float | None:
    """A score, or None for `n/a`. Raises ValueError with the reason."""
    if text.lower() == NOT_RATABLE:
        return None
    try:
        value = float(text)
    except ValueError:
        hint = " (use a decimal point, not a comma)" if "," in text else ""
        raise ValueError(f"'{text}' is not a number{hint}") from None
    if not SCORE_MIN <= value <= SCORE_MAX:  # also false for nan
        raise ValueError(f"'{text}' is not between {SCORE_MIN:g} and {SCORE_MAX:g}")
    return value


def read_ratings(path: Path) -> Ratings:
    """Read a ratings sheet. Rows with a blank score are skipped (not rated yet).

    Raises RatingsError with every problem found (row numbers included): a missing file or
    column, a score that is not a number from 0 to 10, a blank case or dimension, or the
    same case and dimension twice.
    """
    try:
        text = Path(path).read_text(encoding="utf-8-sig")  # Excel may add a BOM
    except OSError as exc:
        raise RatingsError([f"{path}: cannot read ({exc.strerror or exc})"]) from exc

    name = Path(path).name
    reader = csv.DictReader(io.StringIO(text))
    header = [(h or "").strip().lower() for h in reader.fieldnames or []]
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise RatingsError(
            [
                f"{name}: the first line needs the columns {', '.join(REQUIRED_COLUMNS)}"
                f" (missing: {', '.join(missing)})"
            ]
        )
    reader.fieldnames = header

    problems: list[str] = []
    ratings: Ratings = {}
    first_line: dict[tuple[str, str], int] = {}
    # `number` is the row as a spreadsheet shows it (the header is row 1), even when a cell
    # holds several lines of text.
    for number, row in enumerate(reader, start=2):
        case_id = (row.get("case_id") or "").strip()
        dimension = (row.get("dimension") or "").strip()
        raw = (row.get("score") or "").strip()
        if not case_id and not dimension and not raw:
            continue  # an empty line
        if not case_id or not dimension:
            problems.append(
                f"{name}:{number}: case_id and dimension must both be filled in"
            )
            continue
        key = (case_id, dimension)
        if key in first_line:
            problems.append(
                f"{name}:{number}: {case_id} {dimension} is already on row {first_line[key]}"
            )
            continue
        first_line[key] = number
        if not raw:
            continue
        try:
            ratings.setdefault(case_id, {})[dimension] = _parse_score(raw)
        except ValueError as exc:
            problems.append(f"{name}:{number}: {case_id} {dimension}: {exc}")
    if problems:
        raise RatingsError(problems)
    return ratings


# ── the person's overall score ───────────────────────────────


def human_overall(rubric: Rubric, scores: Mapping[str, float | None]) -> float | None:
    """The person's overall score, worked out as the app works out the evaluator's: the
    weighted mean of the dimensions, a dimension with no score taking the weighted mean of
    the others, rounded to one decimal. None when no dimension has a score."""
    weight = {d.key: d.weight for d in rubric.dimensions}
    # In rubric order, whatever order the sheet had, so the sums are added in the same
    # order as the app adds them and the rounding comes out the same.
    present = {k: scores[k] for k in weight if scores.get(k) is not None}
    if not present:
        return None
    fill = round(
        sum(weight[k] * v for k, v in present.items())
        / sum(weight[k] for k in present),
        1,
    )
    full = {k: (scores.get(k) if scores.get(k) is not None else fill) for k in weight}
    return round(sum(weight[k] * v for k, v in full.items()), 1)


@dataclass(frozen=True)
class RatedCase:
    """A case with every dimension rated by a person."""

    case: CalibrationCase
    scores: dict[str, float | None]
    overall: float


@dataclass(frozen=True)
class Joined:
    """The cases and the sheet put together.

    rated      cases with every dimension scored (or `n/a`): the ones that count
    unrated    ids of cases with no score at all yet
    partial    id -> the dimensions still blank, for a case rated only in part (not counted)
    """

    rated: list[RatedCase]
    unrated: list[str]
    partial: dict[str, list[str]]


def join_ratings(cases: Iterable[CalibrationCase], ratings: Ratings) -> Joined:
    """Put the sheet and the cases together, in the order of the cases.

    Raises RatingsError for a case id that is not in the dataset, a dimension that is not in
    the rubric of that case's interview type, or a case where every dimension is `n/a`.
    """
    cases = list(cases)
    known = {c.id: c for c in cases}
    problems = [
        f"{case_id}: not a case in this dataset"
        for case_id in sorted(ratings)
        if case_id not in known
    ]
    rated: list[RatedCase] = []
    unrated: list[str] = []
    partial: dict[str, list[str]] = {}
    for case in cases:
        given = ratings.get(case.id)
        if not given:
            unrated.append(case.id)
            continue
        rubric = get_rubric(case.input.interview_type)
        wrong = [d for d in given if d not in rubric.keys]
        if wrong:
            problems.append(
                f"{case.id}: {', '.join(sorted(wrong))} is not a dimension of the "
                f"{rubric.ref} rubric (it has {', '.join(rubric.keys)})"
            )
            continue
        blank = [k for k in rubric.keys if k not in given]
        if blank:
            partial[case.id] = blank
            continue
        overall = human_overall(rubric, given)
        if overall is None:
            problems.append(
                f"{case.id}: every dimension is n/a, so there is nothing to compare"
            )
            continue
        rated.append(RatedCase(case=case, scores=dict(given), overall=overall))
    if problems:
        raise RatingsError(problems)
    return Joined(rated=rated, unrated=unrated, partial=partial)


# ── the numbers ──────────────────────────────────────────────


@dataclass(frozen=True)
class Summary:
    """How close two lists of scores are. Every number is None when it cannot be worked out
    (no answers, too few for a correlation, or no spread in one list)."""

    n: int
    mean_error: float | None
    bias: float | None
    within: float | None
    worst: float | None
    pearson: float | None
    spearman: float | None
    human_sd: float | None
    model_sd: float | None


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    if len(xs) < MIN_FOR_CORRELATION:
        return None
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / math.sqrt(sxx * syy)


def _ranks(values: Sequence[float]) -> list[float]:
    """1-based ranks, tied values sharing the average of the ranks they cover."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and values[order[end + 1]] == values[order[start]]:
            end += 1
        shared = (start + end) / 2 + 1
        for position in range(start, end + 1):
            ranks[order[position]] = shared
        start = end + 1
    return ranks


def summarise(
    pairs: Sequence[tuple[float, float]], *, tolerance: float = TOLERANCE
) -> Summary:
    """The numbers for (person, evaluator) pairs of overall scores."""
    if not pairs:
        return Summary(0, None, None, None, None, None, None, None, None)
    human = [h for h, _ in pairs]
    model = [m for _, m in pairs]
    errors = [m - h for h, m in pairs]
    return Summary(
        n=len(pairs),
        mean_error=statistics.fmean(abs(e) for e in errors),
        bias=statistics.fmean(errors),
        within=sum(1 for e in errors if abs(e) <= tolerance) / len(errors),
        worst=max(abs(e) for e in errors),
        pearson=_pearson(human, model),
        spearman=_pearson(_ranks(human), _ranks(model)),
        human_sd=statistics.pstdev(human),
        model_sd=statistics.pstdev(model),
    )


@dataclass(frozen=True)
class Observation:
    """One answer, scored by a person and by the evaluator."""

    case_id: str
    family: str
    interview_type: str
    split: str
    tags: tuple[str, ...]
    human: float
    model: float
    human_scores: Mapping[str, float | None]
    model_scores: Mapping[str, float]

    @property
    def error(self) -> float:
        """The evaluator's overall minus the person's."""
        return self.model - self.human


def observe(
    rated: RatedCase, model_overall: float, model_scores: Mapping[str, float]
) -> Observation:
    case = rated.case
    return Observation(
        case_id=case.id,
        family=case.input.role_family,
        interview_type=case.input.interview_type,
        split=case.split,
        tags=tuple(case.tags),
        human=rated.overall,
        model=model_overall,
        human_scores=rated.scores,
        model_scores=model_scores,
    )


def _pairs(observations: Iterable[Observation]) -> list[tuple[float, float]]:
    return [(o.human, o.model) for o in observations]


def report(
    observations: Sequence[Observation], *, tolerance: float = TOLERANCE
) -> dict[str, Summary]:
    """The numbers for all answers and for each slice: `split=`, `family=`, `type=` and
    `tag=` (every tag except `calibration`, which all answers have). A slice appears only
    if it has answers. A weak slice cannot hide in the overall number."""
    groups: dict[str, list[Observation]] = {"all": list(observations)}
    for o in observations:
        keys = [f"split={o.split}", f"family={o.family}", f"type={o.interview_type}"]
        keys += [f"tag={t}" for t in o.tags if t != "calibration"]
        for key in keys:
            groups.setdefault(key, []).append(o)
    ordered = ["all", *sorted(k for k in groups if k != "all")]
    return {k: summarise(_pairs(groups[k]), tolerance=tolerance) for k in ordered}


@dataclass(frozen=True)
class DimensionSummary:
    n: int
    mean_error: float
    bias: float


def dimension_report(
    observations: Iterable[Observation],
) -> dict[str, DimensionSummary]:
    """The gap for each dimension, named `<interview type>:<dimension>`. Only answers where
    the person scored the dimension (not `n/a`) and the evaluator gave one are used."""
    gaps: dict[str, list[float]] = {}
    for o in observations:
        for key, human in o.human_scores.items():
            model = o.model_scores.get(key)
            if human is None or model is None:
                continue
            gaps.setdefault(f"{o.interview_type}:{key}", []).append(model - human)
    return {
        name: DimensionSummary(
            n=len(g),
            mean_error=statistics.fmean(abs(x) for x in g),
            bias=statistics.fmean(g),
        )
        for name, g in sorted(gaps.items())
    }


def biggest_gaps(
    observations: Iterable[Observation], count: int = 5
) -> list[Observation]:
    """The answers where the two disagree most, biggest first (ties by case id), so a
    person can read each and decide who was right."""
    ranked = sorted(observations, key=lambda o: (-abs(o.error), o.case_id))
    return ranked[: max(count, 0)]


def consistency(
    first: Mapping[str, float],
    second: Mapping[str, float],
    *,
    tolerance: float = TOLERANCE,
) -> Summary:
    """How steady a person's own ratings are: the overall scores of the same answers rated
    twice, on two days. Only answers in both are used. The gap is second minus first."""
    shared = sorted(set(first) & set(second))
    return summarise([(first[c], second[c]) for c in shared], tolerance=tolerance)
