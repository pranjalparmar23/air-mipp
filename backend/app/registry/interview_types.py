"""Interview-type registry (Phase 9, task 4).

One place that answers four questions for the rest of the app:

1. Which interview types exist (technical, behavioural / HR, situational, case, panel,
   phone screen, campus / fresher HR, board-style, and the three that cannot run yet:
   group discussion, presentation, aptitude screen)?
2. Which of them can the app run today (`selectable`)?
3. Which are usually asked for a role family and a level (advice, never a block)?
4. Which knowledge-layer content types can feed a type?

The data lives in `interview_types.yaml`, so adding a type needs no code change. This
module loads it, checks every entry, and offers lookups. It is pure Python plus PyYAML:
no network, no model, no database.

How it fits the rest of Phase 9 (docs/architecture/universal-interviews.md, Decision 4):

    type.recommended_families   are ids from roles.yaml (the knowledge `domain`)
    type.recommended_levels     are ids from roles.yaml
    type.content_types          are knowledge `content_type` values (ingest/schema.py)

The knowledge layer has no interview-type tag on a chunk. A type finds its material
through `content_types_for`, which gives the values for the retriever's `content_type`
filter. An empty result means no knowledge applies (the aptitude screen): the caller must
not pass an empty value on as "no filter", because that would search everything.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Collection, Sequence

import yaml

from app.ingest.schema import INTERVIEW_CONTENT_TYPES
from app.registry.roles import (
    FALLBACK_FAMILY,
    RoleFamily,
    SeniorityLevel,
    _best_match,
    get_registry,
    normalise_text,
)

DEFAULT_TYPES_PATH = Path(__file__).with_name("interview_types.yaml")

# The type a session with no type is. It is what the app has always run. It must be in
# the file, hidden, and without aliases.
FALLBACK_TYPE = "general"

# How an interview is run.
DELIVERIES = ("conversation", "panel", "group", "presentation", "test")
# What the app can run today: one AI interviewer, one question at a time, or one AI
# voicing several interviewers. A type with any other delivery must have
# `selectable: false`. When a new flow is built, add its delivery here.
RUNNABLE_DELIVERIES = ("conversation", "panel")

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_ALL = "all"
_TYPE_KEYS = {
    "id",
    "label",
    "description",
    "delivery",
    "selectable",
    "focus",
    "recommended_families",
    "recommended_levels",
    "content_types",
    "questions",
    "minutes",
    "aliases",
}
_TYPE_REQUIRED = (
    "id",
    "label",
    "description",
    "delivery",
    "focus",
    "recommended_families",
    "recommended_levels",
    "content_types",
    "questions",
    "minutes",
)
_QUESTION_KEYS = {"min", "default", "max"}


class InterviewTypeRegistryError(ValueError):
    """The interview-types file is missing, malformed, or breaks a rule."""


@dataclass(frozen=True)
class QuestionRange:
    """How many prompts the person answers: questions, case steps, topics or test items."""

    minimum: int
    default: int
    maximum: int


@dataclass(frozen=True)
class InterviewType:
    id: str
    label: str
    description: str
    delivery: str  # one of DELIVERIES
    selectable: bool  # False = never offered (cannot run yet, or the fallback)
    focus: tuple[str, ...]  # what the interview looks at, in plain phrases
    recommended_families: tuple[str, ...]  # family ids ("all" is expanded when loaded)
    recommended_levels: tuple[str, ...]  # level ids ("all" is expanded when loaded)
    content_types: tuple[str, ...]  # knowledge content types that can feed it
    questions: QuestionRange
    minutes: int
    aliases: tuple[str, ...] = ()


class InterviewTypeRegistry:
    """The checked registry plus its lookups. Build one with `load_interview_types()`."""

    def __init__(
        self,
        types: tuple[InterviewType, ...],
        *,
        family_ids: Collection[str],
        level_ids: Collection[str],
    ) -> None:
        self._types = types
        self._by_id = {t.id: t for t in types}
        self._family_ids = tuple(family_ids)
        self._level_ids = tuple(level_ids)

        # normalised phrase -> type, for matching text. The fallback is never matched.
        self._phrases: dict[str, InterviewType] = {}
        for item in types:
            if item.id == FALLBACK_TYPE:
                continue
            for phrase in _type_phrases(item):
                self._phrases[phrase] = item

    def list_types(
        self,
        family_id: str | None = None,
        level_id: str | None = None,
        selectable_only: bool = True,
    ) -> tuple[InterviewType, ...]:
        """The types in file order. By default only those the app can run.

        With a family and / or a level, the types recommended for both come first, then
        those recommended for one, then the rest. Nothing is removed: a recommendation is
        advice. The order inside each group is the file order. The fallback family
        ("general") gives no preference. An unknown family or level raises ValueError, so
        a typo fails loudly.
        """
        family = self._family_choice(family_id)
        level = self._level_choice(level_id)
        pool = [t for t in self._types if t.selectable or not selectable_only]
        if family is None and level is None:
            return tuple(pool)

        def misses(item: InterviewType) -> int:
            missed = family is not None and family not in item.recommended_families
            missed_level = level is not None and level not in item.recommended_levels
            return int(missed) + int(missed_level)

        return tuple(sorted(pool, key=misses))  # sorted() is stable

    def get_type(self, type_id: str | None) -> InterviewType | None:
        """The type with this id (any type, including the fallback), or None."""
        return self._by_id.get((type_id or "").strip().lower())

    def resolve_type(self, text: str | None) -> InterviewType | None:
        """Find the type for free text such as "HR round", "GD" or "telephonic interview".

        Longest matching phrase wins (more words first, then more letters), so
        "campus hr round" is the campus type and not the behavioural one. Returns None
        when nothing matches, or when two types match equally well. The result may be a
        type that cannot run yet; check `selectable`. The fallback is never returned.
        """
        return _best_match(normalise_text(text), self._phrases)

    def content_types_for(self, type_id: str) -> tuple[str, ...]:
        """The knowledge `content_type` values for the retriever's filter.

        Empty means no knowledge applies to this type. Do not pass an empty value to the
        retriever as the filter: it would be read as "no filter" and search everything.
        Raises ValueError for an unknown id.
        """
        found = self.get_type(type_id)
        if found is None:
            known = ", ".join(t.id for t in self._types)
            raise ValueError(f"unknown interview type {type_id!r} (known: {known})")
        return found.content_types

    # ── helpers ──────────────────────────────────────────────────────────────

    def _family_choice(self, family_id: str | None) -> str | None:
        value = (family_id or "").strip().lower()
        if not value or value == FALLBACK_FAMILY:
            return None
        if value not in self._family_ids:
            known = ", ".join(self._family_ids)
            raise ValueError(f"unknown role family {family_id!r} (known: {known})")
        return value

    def _level_choice(self, level_id: str | None) -> str | None:
        value = (level_id or "").strip().lower()
        if not value:
            return None
        if value not in self._level_ids:
            known = ", ".join(self._level_ids)
            raise ValueError(f"unknown seniority level {level_id!r} (known: {known})")
        return value


def _type_phrases(item: InterviewType) -> list[str]:
    raw = [item.id, item.label, *item.aliases]
    return [p for p in (normalise_text(r) for r in raw) if p]


# ── loading and checking ─────────────────────────────────────────────────────


def _fail(where: str, message: str) -> InterviewTypeRegistryError:
    return InterviewTypeRegistryError(f"{where}: {message}")


def _check_keys(raw: dict, where: str) -> None:
    unknown = sorted(set(raw) - _TYPE_KEYS)
    if unknown:
        raise _fail(where, f"unknown key(s) {', '.join(unknown)}")
    for key in _TYPE_REQUIRED:
        if raw.get(key) in (None, "", []) and key != "content_types":
            raise _fail(where, f"'{key}' is required")
    if raw.get("content_types") is None:
        raise _fail(where, "'content_types' is required (use [] for none)")


def _text(raw: dict, key: str, where: str, one_line: bool = False) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise _fail(where, f"'{key}' must be a non-empty string")
    if one_line and "\n" in value.strip():
        raise _fail(where, f"'{key}' must be one line")
    return " ".join(value.split())


def _text_list(raw: dict, key: str, where: str, allow_empty: bool) -> tuple[str, ...]:
    value = raw.get(key, [])
    if value is None:
        value = []
    if not isinstance(value, list):
        raise _fail(where, f"'{key}' must be a list")
    items = []
    for item in value:
        if not isinstance(item, str) or not normalise_text(item):
            raise _fail(where, f"'{key}' must hold non-empty text (got {item!r})")
        items.append(" ".join(item.split()))
    if not items and not allow_empty:
        raise _fail(where, f"'{key}' must not be empty")
    return tuple(items)


def _recommended(
    raw: dict, key: str, allowed: tuple[str, ...], kind: str, where: str
) -> tuple[str, ...]:
    """`all` (every allowed id, in file order) or a list of ids from `allowed`."""
    value = raw.get(key)
    if value == _ALL:
        return allowed
    if not isinstance(value, list) or not value:
        raise _fail(where, f"'{key}' must be 'all' or a non-empty list of {kind} ids")
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str) or item not in allowed:
            raise _fail(
                where,
                f"'{key}' has {item!r}, which is not a {kind} id "
                f"(known: {', '.join(allowed)})",
            )
        if item in seen:
            raise _fail(where, f"'{key}' lists {item!r} twice")
        seen.add(item)
    return tuple(value)


def _whole_number(value: Any, name: str, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _fail(where, f"'{name}' must be a whole number, 1 or more")
    return value


def _parse_questions(raw: dict, where: str) -> QuestionRange:
    value = raw.get("questions")
    if not isinstance(value, dict) or set(value) != _QUESTION_KEYS:
        raise _fail(where, "'questions' must have exactly min, default and max")
    low = _whole_number(value["min"], "questions.min", where)
    mid = _whole_number(value["default"], "questions.default", where)
    high = _whole_number(value["max"], "questions.max", where)
    if not low <= mid <= high:
        raise _fail(where, "questions must satisfy min <= default <= max")
    return QuestionRange(minimum=low, default=mid, maximum=high)


def _parse_type(
    raw: Any,
    index: int,
    *,
    family_ids: tuple[str, ...],
    level_ids: tuple[str, ...],
    content_types: tuple[str, ...],
) -> InterviewType:
    if not isinstance(raw, dict):
        raise _fail(f"types[{index}]", "entry must be a mapping")
    where = f"type '{raw.get('id', index)}'"
    _check_keys(raw, where)

    type_id = _text(raw, "id", where)
    if not _ID.match(type_id):
        raise _fail(where, "id must be lowercase letters, digits and hyphens")

    delivery = _text(raw, "delivery", where)
    if delivery not in DELIVERIES:
        raise _fail(
            where, f"delivery must be one of {', '.join(DELIVERIES)} (got {delivery!r})"
        )
    selectable = raw.get("selectable", True)
    if not isinstance(selectable, bool):
        raise _fail(where, "'selectable' must be true or false")
    if selectable and delivery not in RUNNABLE_DELIVERIES:
        raise _fail(
            where,
            f"delivery {delivery!r} cannot run in the app yet, so the type must have "
            "selectable: false",
        )

    aliases = _text_list(raw, "aliases", where, allow_empty=True)
    if type_id == FALLBACK_TYPE:
        if selectable:
            raise _fail(where, "the fallback type must have selectable: false")
        if aliases:
            raise _fail(where, "the fallback type must have no aliases")

    chosen = _text_list(raw, "content_types", where, allow_empty=True)
    for item in chosen:
        if item not in content_types:
            raise _fail(
                where,
                f"content type {item!r} is not a knowledge content type "
                f"(known: {', '.join(content_types)})",
            )
    if len(set(chosen)) != len(chosen):
        raise _fail(where, "'content_types' lists a value twice")

    return InterviewType(
        id=type_id,
        label=_text(raw, "label", where, one_line=True),
        description=_text(raw, "description", where, one_line=True),
        delivery=delivery,
        selectable=selectable,
        focus=_text_list(raw, "focus", where, allow_empty=False),
        recommended_families=_recommended(
            raw, "recommended_families", family_ids, "role family", where
        ),
        recommended_levels=_recommended(
            raw, "recommended_levels", level_ids, "seniority level", where
        ),
        content_types=chosen,
        questions=_parse_questions(raw, where),
        minutes=_whole_number(raw.get("minutes"), "minutes", where),
        aliases=aliases,
    )


def _check_no_shared_phrases(types: Sequence[InterviewType]) -> None:
    """A phrase may point at one type only, or text matching is a coin toss."""
    owner: dict[str, str] = {}
    for item in types:
        if item.id == FALLBACK_TYPE:
            continue
        for phrase in _type_phrases(item):
            other = owner.setdefault(phrase, item.id)
            if other != item.id:
                raise InterviewTypeRegistryError(
                    f"the phrase {phrase!r} belongs to both type '{other}' "
                    f"and type '{item.id}'"
                )


def build_interview_types(
    data: Any,
    *,
    families: Sequence[RoleFamily],
    levels: Sequence[SeniorityLevel],
    content_types: Collection[str] = INTERVIEW_CONTENT_TYPES,
) -> InterviewTypeRegistry:
    """Check parsed YAML data and build a registry. Raises InterviewTypeRegistryError.

    `families` and `levels` are the role registry's lists: a recommendation may only name
    a family that can be chosen (not the fallback) and a level that exists.
    """
    if not isinstance(data, dict):
        raise InterviewTypeRegistryError("the interview-types file must be a mapping")
    unknown = sorted(set(data) - {"types"})
    if unknown:
        raise InterviewTypeRegistryError(
            f"unknown top-level key(s) {', '.join(unknown)}"
        )
    raw_types = data.get("types")
    if not isinstance(raw_types, list) or not raw_types:
        raise InterviewTypeRegistryError("'types' must be a non-empty list")

    choosable_families = tuple(f.id for f in families if f.selectable)
    level_ids = tuple(lv.id for lv in levels)
    types = tuple(
        _parse_type(
            raw,
            i,
            family_ids=choosable_families,
            level_ids=level_ids,
            content_types=tuple(content_types),
        )
        for i, raw in enumerate(raw_types)
    )

    seen: set[str] = set()
    for item in types:
        if item.id in seen:
            raise InterviewTypeRegistryError(f"duplicate type id '{item.id}'")
        seen.add(item.id)

    if FALLBACK_TYPE not in seen:
        raise InterviewTypeRegistryError(
            f"the fallback type '{FALLBACK_TYPE}' is missing"
        )
    if not any(t.selectable for t in types):
        raise InterviewTypeRegistryError("at least one type must be selectable")

    _check_no_shared_phrases(types)
    return InterviewTypeRegistry(
        types,
        family_ids=[f.id for f in families],
        level_ids=level_ids,
    )


def load_interview_types(
    path: Path | str | None = None,
    *,
    families: Sequence[RoleFamily] | None = None,
    levels: Sequence[SeniorityLevel] | None = None,
) -> InterviewTypeRegistry:
    """Read and check an interview-types file. Raises InterviewTypeRegistryError.

    The families and levels default to those in `roles.yaml`.
    """
    file_path = Path(path) if path else DEFAULT_TYPES_PATH
    try:
        text = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise InterviewTypeRegistryError(f"cannot read {file_path}: {exc}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise InterviewTypeRegistryError(
            f"{file_path} is not valid YAML: {exc}"
        ) from exc

    roles = get_registry()
    return build_interview_types(
        data,
        families=(
            roles.list_families(selectable_only=False) if families is None else families
        ),
        levels=roles.list_levels() if levels is None else levels,
    )


@lru_cache(maxsize=1)
def get_interview_types() -> InterviewTypeRegistry:
    """The registry from `interview_types.yaml`, loaded once. Call
    `get_interview_types.cache_clear()` after changing the file in a running process
    (tests do this). It reads the role registry once, so clear that cache too."""
    return load_interview_types()


# ── the functions most callers use ───────────────────────────────────────────


def list_interview_types(
    family_id: str | None = None,
    level_id: str | None = None,
    selectable_only: bool = True,
) -> tuple[InterviewType, ...]:
    return get_interview_types().list_types(family_id, level_id, selectable_only)


def get_interview_type(type_id: str | None) -> InterviewType | None:
    return get_interview_types().get_type(type_id)


def resolve_interview_type(text: str | None) -> InterviewType | None:
    return get_interview_types().resolve_type(text)


def content_types_for(type_id: str) -> tuple[str, ...]:
    return get_interview_types().content_types_for(type_id)
