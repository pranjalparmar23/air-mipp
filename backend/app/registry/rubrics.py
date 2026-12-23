"""Interview rubric registry (Phase 9, task 6).

A rubric says how one kind of interview is scored: which dimensions, how much each one
counts, and what a low, middling and high answer looks like on each. There is one file
per interview type, `app/llm/rubrics/<type id>.yaml`, plus `general.yaml`, which is the
rubric of the mixed mock interview the app has always run.

This module loads the files, checks every one, and offers lookups. It is pure Python plus
PyYAML: no network, no model, no database. The model never sees this module. The
evaluator turns a rubric into prompt text (task 6, step 4), and the overall score is
computed in code from the dimension scores and the weights here, never by the model (the
same pattern as the ATS score in Phase 5).

What a file holds (see `.claude/skills/interview-rubric-authoring/SKILL.md`):

    id             the interview type id, and the file name without `.yaml`
    version        a whole number; raise it whenever the wording or a dimension changes,
                   because it is stored with the feedback it produced
    audience       one line: who is scored and in which setting
    dimensions     3 to 5 of them. Each has a snake_case `key` (stable: it is stored in
                   feedback and shown by the app), a `label`, a `short` name (at most
                   16 characters, for the axes of a chart), a `weight`, a one-line
                   `definition`, a one-line `not_this` (what is NOT scored here), and
                   `anchors`: what an answer looks like in each score band, 0-2 to 9-10
    level_notes    one line for each seniority level in roles.yaml: what a strong answer
                   looks like at that level. Anchors are written for a typical mid-level
                   candidate; this line moves the bar up or down
    fairness_notes lines the evaluator is reminded of for this type

The weights of a rubric add up to 1. A type with no file is scored with `general`.
Whether every selectable interview type has a file is a separate question, answered by
`types_without_rubric`; the loader does not insist, so the app still starts while files
are being added.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Collection, Iterable, Sequence

import yaml

from app.registry.roles import SeniorityLevel, get_registry

DEFAULT_RUBRICS_DIR = Path(__file__).resolve().parent.parent / "llm" / "rubrics"

# The rubric used when an interview type has none (or the session has no type). It must
# be in the directory.
FALLBACK_RUBRIC = "general"

# Score bands, lowest first. Every dimension has an anchor for each, and only these.
BANDS = ("0-2", "3-4", "5-6", "7-8", "9-10")

MIN_DIMENSIONS = 3
MAX_DIMENSIONS = 5
# The longest `short` name of a dimension: it is written beside a corner of a chart.
MAX_SHORT_LENGTH = 16

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_KEY = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")
_RUBRIC_KEYS = {
    "id",
    "version",
    "audience",
    "dimensions",
    "level_notes",
    "fairness_notes",
}
_DIMENSION_KEYS = {
    "key",
    "label",
    "short",
    "weight",
    "definition",
    "not_this",
    "anchors",
}
# How far the weights may be from 1 before the file is refused. It only absorbs the way
# decimal fractions such as 0.35 are stored.
_WEIGHT_TOLERANCE = 1e-6


class RubricRegistryError(ValueError):
    """A rubric file is missing, malformed, or breaks a rule."""


@dataclass(frozen=True)
class Dimension:
    key: str  # snake_case; stored in feedback, so it never changes once shipped
    label: str  # shown to the candidate
    short: str  # a name for the axes of a chart; at most MAX_SHORT_LENGTH characters
    weight: float  # share of the overall score; the weights of a rubric add up to 1
    definition: str  # what this dimension measures
    not_this: str  # what it does not measure
    anchors: tuple[tuple[str, str], ...]  # (band, behaviour) for each of BANDS


@dataclass(frozen=True)
class Rubric:
    id: str
    version: int
    audience: str
    dimensions: tuple[Dimension, ...]
    level_notes: tuple[
        tuple[str, str], ...
    ]  # (level id, note), in the roles.yaml order
    fairness_notes: tuple[str, ...]

    @property
    def ref(self) -> str:
        """The id and version as one short label, e.g. "technical-v2". It is what is
        stored with feedback and traced as the rubric version."""
        return f"{self.id}-v{self.version}"

    @property
    def keys(self) -> tuple[str, ...]:
        """The dimension keys, in order."""
        return tuple(d.key for d in self.dimensions)

    def dimension(self, key: str) -> Dimension | None:
        for item in self.dimensions:
            if item.key == key:
                return item
        return None

    def level_note(self, level_id: str | None) -> str:
        """The line for this seniority level, or "" for none or an unknown level."""
        wanted = (level_id or "").strip().lower()
        for level, note in self.level_notes:
            if level == wanted:
                return note
        return ""


class RubricRegistry:
    """The checked rubrics plus their lookups. Build one with `load_rubrics()`."""

    def __init__(self, rubrics: Iterable[Rubric]) -> None:
        self._by_id = {r.id: r for r in rubrics}

    def ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._by_id))

    def has(self, type_id: str | None) -> bool:
        return (type_id or "").strip().lower() in self._by_id

    def get(self, type_id: str | None) -> Rubric:
        """The rubric for an interview type id. No id, an unknown id, or a type that has
        no file gets the fallback, so scoring never fails for a missing file."""
        value = (type_id or "").strip().lower()
        return self._by_id.get(value) or self._by_id[FALLBACK_RUBRIC]


# ── loading and checking ─────────────────────────────────────────────────────


def _fail(where: str, message: str) -> RubricRegistryError:
    return RubricRegistryError(f"{where}: {message}")


def _line(value: Any, name: str, where: str) -> str:
    """Non-empty text. Runs of white space (including the line breaks of a folded YAML
    scalar) are squeezed to one space, so the result is always one line."""
    if not isinstance(value, str) or not value.strip():
        raise _fail(where, f"'{name}' must be a non-empty string")
    return " ".join(value.split())


def _whole_number(value: Any, name: str, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _fail(where, f"'{name}' must be a whole number, 1 or more")
    return value


def _parse_anchors(value: Any, where: str) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, dict):
        raise _fail(where, "'anchors' must be a mapping of score bands")
    got = tuple(str(k) for k in value)
    if set(got) != set(BANDS) or len(got) != len(BANDS):
        raise _fail(
            where,
            f"'anchors' must have exactly the bands {', '.join(BANDS)} (got "
            f"{', '.join(got) or 'none'})",
        )
    return tuple((band, _line(value[band], f"anchors.{band}", where)) for band in BANDS)


def _parse_dimension(raw: Any, index: int, where: str) -> Dimension:
    spot = f"{where}, dimension {index + 1}"
    if not isinstance(raw, dict):
        raise _fail(spot, "entry must be a mapping")
    unknown = sorted(set(raw) - _DIMENSION_KEYS)
    if unknown:
        raise _fail(spot, f"unknown key(s) {', '.join(unknown)}")
    missing = sorted(_DIMENSION_KEYS - set(raw))
    if missing:
        raise _fail(spot, f"missing key(s) {', '.join(missing)}")

    key = raw["key"]
    if not isinstance(key, str) or not _KEY.match(key):
        raise _fail(spot, f"'key' must be snake_case (got {key!r})")
    spot = f"{where}, dimension '{key}'"

    weight = raw["weight"]
    if isinstance(weight, bool) or not isinstance(weight, (int, float)):
        raise _fail(spot, "'weight' must be a number")
    if not 0 < weight <= 1:
        raise _fail(spot, f"'weight' must be above 0 and at most 1 (got {weight})")

    short = _line(raw["short"], "short", spot)
    if len(short) > MAX_SHORT_LENGTH:
        raise _fail(
            spot, f"'short' must be {MAX_SHORT_LENGTH} characters or fewer ({short!r})"
        )

    return Dimension(
        key=key,
        label=_line(raw["label"], "label", spot),
        short=short,
        weight=float(weight),
        definition=_line(raw["definition"], "definition", spot),
        not_this=_line(raw["not_this"], "not_this", spot),
        anchors=_parse_anchors(raw["anchors"], spot),
    )


def _parse_level_notes(
    value: Any, level_ids: Sequence[str], where: str
) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, dict):
        raise _fail(where, "'level_notes' must be a mapping of seniority levels")
    got = [str(k) for k in value]
    if set(got) != set(level_ids):
        missing = [i for i in level_ids if i not in got]
        extra = [i for i in got if i not in level_ids]
        detail = []
        if missing:
            detail.append(f"missing {', '.join(missing)}")
        if extra:
            detail.append(f"unknown {', '.join(extra)}")
        raise _fail(
            where,
            "'level_notes' must have exactly one note for each seniority level ("
            + "; ".join(detail)
            + ")",
        )
    return tuple(
        (level, _line(value[level], f"level_notes.{level}", where))
        for level in level_ids
    )


def _parse_fairness(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise _fail(where, "'fairness_notes' must be a non-empty list")
    return tuple(_line(item, "fairness_notes", where) for item in value)


def build_rubric(
    data: Any, *, expected_id: str | None = None, levels: Sequence[SeniorityLevel]
) -> Rubric:
    """Check one parsed rubric file and build it. Raises RubricRegistryError.

    `expected_id` is the file name without `.yaml`; the `id` inside must match it, so a
    copied file cannot quietly score as another type.
    """
    where = f"rubric '{expected_id}'" if expected_id else "rubric"
    if not isinstance(data, dict):
        raise _fail(where, "the file must be a mapping")
    unknown = sorted(set(data) - _RUBRIC_KEYS)
    if unknown:
        raise _fail(where, f"unknown key(s) {', '.join(unknown)}")
    missing = sorted(_RUBRIC_KEYS - set(data))
    if missing:
        raise _fail(where, f"missing key(s) {', '.join(missing)}")

    rubric_id = data["id"]
    if not isinstance(rubric_id, str) or not _ID.match(rubric_id):
        raise _fail(where, "id must be lowercase letters, digits and hyphens")
    if expected_id is not None and rubric_id != expected_id:
        raise _fail(
            where, f"id {rubric_id!r} does not match the file name {expected_id!r}"
        )
    where = f"rubric '{rubric_id}'"

    raw_dimensions = data["dimensions"]
    if not isinstance(raw_dimensions, list) or not (
        MIN_DIMENSIONS <= len(raw_dimensions) <= MAX_DIMENSIONS
    ):
        raise _fail(
            where,
            f"'dimensions' must be a list of {MIN_DIMENSIONS} to {MAX_DIMENSIONS}",
        )
    dimensions = tuple(
        _parse_dimension(raw, i, where) for i, raw in enumerate(raw_dimensions)
    )

    seen: set[str] = set()
    for item in dimensions:
        if item.key in seen:
            raise _fail(where, f"dimension key '{item.key}' appears twice")
        seen.add(item.key)
    total = sum(d.weight for d in dimensions)
    if abs(total - 1.0) > _WEIGHT_TOLERANCE:
        raise _fail(where, f"the weights must add up to 1 (they add up to {total:g})")

    return Rubric(
        id=rubric_id,
        version=_whole_number(data["version"], "version", where),
        audience=_line(data["audience"], "audience", where),
        dimensions=dimensions,
        level_notes=_parse_level_notes(
            data["level_notes"], tuple(lv.id for lv in levels), where
        ),
        fairness_notes=_parse_fairness(data["fairness_notes"], where),
    )


def build_rubrics(
    parsed: dict[str, Any], *, levels: Sequence[SeniorityLevel]
) -> RubricRegistry:
    """Build a registry from `{file name without .yaml: parsed data}`. Raises
    RubricRegistryError, and when the fallback rubric is missing."""
    rubrics = [
        build_rubric(data, expected_id=name, levels=levels)
        for name, data in sorted(parsed.items())
    ]
    if FALLBACK_RUBRIC not in {r.id for r in rubrics}:
        raise RubricRegistryError(f"the fallback rubric '{FALLBACK_RUBRIC}' is missing")
    return RubricRegistry(rubrics)


def load_rubrics(
    directory: Path | str | None = None,
    *,
    levels: Sequence[SeniorityLevel] | None = None,
) -> RubricRegistry:
    """Read and check every `*.yaml` file in a directory. Raises RubricRegistryError.

    The seniority levels default to those in `roles.yaml`.
    """
    folder = Path(directory) if directory else DEFAULT_RUBRICS_DIR
    if not folder.is_dir():
        raise RubricRegistryError(f"{folder} is not a directory")

    parsed: dict[str, Any] = {}
    for path in sorted(folder.glob("*.yaml")):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise RubricRegistryError(f"cannot read {path}: {exc}") from exc
        try:
            parsed[path.stem] = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise RubricRegistryError(f"{path} is not valid YAML: {exc}") from exc

    return build_rubrics(
        parsed, levels=get_registry().list_levels() if levels is None else levels
    )


@lru_cache(maxsize=1)
def get_rubrics() -> RubricRegistry:
    """The registry from `app/llm/rubrics/`, loaded once. Call
    `get_rubrics.cache_clear()` after changing a file in a running process (tests do
    this). It reads the role registry once, so clear that cache too."""
    return load_rubrics()


# ── the functions most callers use ───────────────────────────────────────────


def get_rubric(type_id: str | None) -> Rubric:
    """The rubric to score an interview of this type with (the fallback if none)."""
    return get_rubrics().get(type_id)


def types_without_rubric(
    type_ids: Collection[str], registry: RubricRegistry | None = None
) -> tuple[str, ...]:
    """The ids, in the order given, that have no rubric file of their own.

    Pass the ids of the selectable interview types. A test uses this to make sure no type
    the app offers is silently scored with `general`.
    """
    known = registry or get_rubrics()
    return tuple(t for t in type_ids if not known.has(t))
