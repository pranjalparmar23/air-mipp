"""Role-family and seniority registry (Phase 9, task 1).

One place that answers three questions for the rest of the app:

1. Which role families exist (software engineering, data, product, design, marketing,
   sales, finance, HR, operations, support, healthcare, education)?
2. Which seniority levels exist (intern, entry, mid, senior, lead, executive)?
3. For a chosen family and level, which filters does the knowledge retriever need?

The data lives in `roles.yaml`, so adding a family needs no code change. This module
loads it, checks every entry, and offers lookups. It is pure Python plus PyYAML: no
network, no model, no database.

How it fits the knowledge layer (docs/architecture/universal-interviews.md):

    family.id            is the knowledge `domain`        e.g. "marketing"
    family.track         is the knowledge `role_family`   "technical" or "non_technical"
    level.knowledge_level is the knowledge `level`        "entry", "mid" or "senior"

The knowledge layer already stores those three tags on every chunk. The registry never
changes them. It only turns a family and a level into the exact filters the retriever
accepts (see `knowledge_filters`).
"""

import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.ingest.schema import LEVELS, ROLE_FAMILIES

DEFAULT_REGISTRY_PATH = Path(__file__).with_name("roles.yaml")

# The tracks and levels come from the knowledge schema, so the two cannot drift apart.
# "all" means "no filter" there, so it is not a choice for a person.
TRACKS = tuple(t for t in ROLE_FAMILIES if t != "all")
KNOWLEDGE_LEVELS = tuple(lv for lv in LEVELS if lv != "all")

# The family used when no specific one fits. It must be in the registry.
FALLBACK_FAMILY = "general"

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")  # same shape as a knowledge `domain`
_FAMILY_KEYS = {
    "id",
    "label",
    "track",
    "description",
    "example_roles",
    "keywords",
    "selectable",
    "matching_weights",
}
_FAMILY_REQUIRED = ("id", "label", "track", "description", "example_roles")
_LEVEL_KEYS = {
    "id",
    "label",
    "knowledge_level",
    "years_min",
    "years_max",
    "aliases",
}
_LEVEL_REQUIRED = ("id", "label", "knowledge_level", "years_min")


# The three signals of the recruiter's match score (MatchingAgent). A family may give its
# own weights; every weight must be at least MIN and at most MAX, so no signal is switched
# off and no single signal decides the score. The weights of one family add up to 1.
MATCHING_SIGNALS = ("skills", "experience", "semantic")
MIN_SIGNAL_WEIGHT = 0.05
MAX_SIGNAL_WEIGHT = 0.80
_WEIGHT_SUM_TOLERANCE = 1e-6


class RoleRegistryError(ValueError):
    """The registry file is missing, malformed, or breaks a rule."""


@dataclass(frozen=True)
class MatchingWeights:
    """How much each signal counts in a match score. The three add up to 1."""

    skills: float
    experience: float
    semantic: float

    def as_dict(self) -> dict[str, float]:
        return {
            "skills": self.skills,
            "experience": self.experience,
            "semantic": self.semantic,
        }


# What every family without its own weights uses. These are the numbers the recruiter
# match score has always used.
DEFAULT_MATCHING_WEIGHTS = MatchingWeights(skills=0.50, experience=0.20, semantic=0.30)


@dataclass(frozen=True)
class RoleFamily:
    id: str  # also the knowledge `domain`
    label: str
    track: str  # "technical" or "non_technical" ("all" for the fallback only)
    description: str
    example_roles: tuple[str, ...]
    keywords: tuple[str, ...] = ()
    selectable: bool = True  # False = never shown in a list or matched from text
    matching_weights: MatchingWeights | None = None  # None = the default weights


@dataclass(frozen=True)
class SeniorityLevel:
    id: str
    label: str
    knowledge_level: str  # "entry", "mid" or "senior"
    years_min: int
    years_max: int | None  # None = "and above"
    aliases: tuple[str, ...] = ()


def normalise_text(text: str | None) -> str:
    """Lowercase, turn every run of punctuation into one space. "Sr. Dev" -> "sr dev"."""
    if not text:
        return ""
    return re.sub(r"[\W_]+", " ", text.casefold()).strip()


def _contains_phrase(normalised_text: str, normalised_phrase: str) -> bool:
    """Whole-word containment, so "hr" is found in "hr manager" but not in "chrome"."""
    return f" {normalised_phrase} " in f" {normalised_text} "


class RoleRegistry:
    """The checked registry plus its lookups. Build one with `load_registry()`."""

    def __init__(
        self,
        families: tuple[RoleFamily, ...],
        levels: tuple[SeniorityLevel, ...],
    ) -> None:
        self._families = families
        self._levels = levels
        self._family_by_id = {f.id: f for f in families}
        self._level_by_id = {lv.id: lv for lv in levels}

        # normalised phrase -> family, for matching text. The fallback is never matched.
        self._family_phrases: dict[str, RoleFamily] = {}
        for family in families:
            if not family.selectable:
                continue
            for phrase in _family_phrases(family):
                self._family_phrases[phrase] = family

        # normalised phrase -> level (the id, the label and every alias)
        self._level_phrases: dict[str, SeniorityLevel] = {}
        for level in levels:
            for phrase in _level_phrases(level):
                self._level_phrases[phrase] = level

    # ── families ─────────────────────────────────────────────────────────────

    def list_families(self, selectable_only: bool = True) -> tuple[RoleFamily, ...]:
        """All families in file order. By default without the fallback."""
        if selectable_only:
            return tuple(f for f in self._families if f.selectable)
        return self._families

    def get_family(self, family_id: str | None) -> RoleFamily | None:
        """The family with this id, or None if there is none."""
        return self._family_by_id.get((family_id or "").strip().lower())

    def resolve_family(self, text: str | None) -> RoleFamily | None:
        """Find the family for free text such as "Staff Nurse" or "FP&A analyst".

        Longest matching phrase wins (more words first, then more letters), so
        "product designer" is Design and not Product. Returns None when nothing
        matches, or when two families match equally well. The caller then asks the
        person to choose, which is better than guessing.
        """
        return _best_match(normalise_text(text), self._family_phrases)

    def matching_weights(self, family_id: str | None = None) -> MatchingWeights:
        """The weights of the recruiter match score for a family.

        A family with no block of its own, the fallback, an unknown id and None all give
        `DEFAULT_MATCHING_WEIGHTS`. It never raises: matching candidates is not the place
        to refuse a request over a family id.
        """
        family = self.get_family(family_id)
        if family is not None and family.matching_weights is not None:
            return family.matching_weights
        return DEFAULT_MATCHING_WEIGHTS

    # ── levels ───────────────────────────────────────────────────────────────

    def list_levels(self) -> tuple[SeniorityLevel, ...]:
        """All levels, lowest first."""
        return self._levels

    def get_level(self, level_id: str | None) -> SeniorityLevel | None:
        """The level with this id, or None if there is none."""
        return self._level_by_id.get((level_id or "").strip().lower())

    def normalise_level(self, text: str | None) -> SeniorityLevel | None:
        """Map free text ("Sr", "fresher", "senior-level", "Tech Lead") to a level.

        Use it on a level field, such as the JD analyzer's `role_level`, not on a job
        title: "Product Manager" says nothing about seniority. Returns None if no alias
        matches or two levels match equally well.
        """
        return _best_match(normalise_text(text), self._level_phrases)

    # ── the link to the knowledge layer ──────────────────────────────────────

    def knowledge_filters(
        self, family_id: str | None = None, level_id: str | None = None
    ) -> dict[str, str | None]:
        """The filters for `Retriever.search(...)` for a family and a level.

        Returns the keys `domain`, `role_family` and `level`. A value is None when
        that filter should not be applied: nothing was given, or the family is the
        fallback (any domain, any track). Raises ValueError for an unknown id, so a
        typo fails loudly instead of quietly searching everything.
        """
        domain: str | None = None
        track: str | None = None
        level: str | None = None

        if family_id:
            family = self.get_family(family_id)
            if family is None:
                known = ", ".join(f.id for f in self._families)
                raise ValueError(f"unknown role family {family_id!r} (known: {known})")
            if family.id != FALLBACK_FAMILY:
                domain = family.id
                track = family.track
        if level_id:
            found = self.get_level(level_id)
            if found is None:
                known = ", ".join(lv.id for lv in self._levels)
                raise ValueError(
                    f"unknown seniority level {level_id!r} (known: {known})"
                )
            level = found.knowledge_level
        return {"domain": domain, "role_family": track, "level": level}


def _family_phrases(family: RoleFamily) -> list[str]:
    raw = [family.id, family.label, *family.example_roles, *family.keywords]
    return [p for p in (normalise_text(r) for r in raw) if p]


def _level_phrases(level: SeniorityLevel) -> list[str]:
    raw = [level.id, level.label, *level.aliases]
    return [p for p in (normalise_text(r) for r in raw) if p]


def _best_match(normalised_text: str, phrases: dict[str, Any]) -> Any:
    """The item whose phrase is the longest whole-word match in the text.

    Ties between different items give None. Ties inside one item are fine.
    """
    if not normalised_text:
        return None
    best_score: tuple[int, int] | None = None
    winners: dict[str, Any] = {}
    for phrase, item in phrases.items():
        if not _contains_phrase(normalised_text, phrase):
            continue
        score = (len(phrase.split()), len(phrase))
        if best_score is None or score > best_score:
            best_score = score
            winners = {item.id: item}
        elif score == best_score:
            winners[item.id] = item
    if len(winners) == 1:
        return next(iter(winners.values()))
    return None


# ── loading and checking ─────────────────────────────────────────────────────


def _fail(where: str, message: str) -> RoleRegistryError:
    return RoleRegistryError(f"{where}: {message}")


def _check_keys(raw: dict, allowed: set[str], required: tuple[str, ...], where: str):
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise _fail(where, f"unknown key(s) {', '.join(unknown)}")
    for key in required:
        if raw.get(key) in (None, "", []):
            raise _fail(where, f"'{key}' is required")


def _text(raw: dict, key: str, where: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise _fail(where, f"'{key}' must be a non-empty string")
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


def _parse_matching_weights(raw: Any, where: str) -> MatchingWeights | None:
    """The `matching_weights` block of a family, or None when it has none."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise _fail(where, "'matching_weights' must be a mapping")
    unknown = sorted(str(k) for k in set(raw) - set(MATCHING_SIGNALS))
    if unknown:
        raise _fail(
            where, f"'matching_weights' has unknown key(s) {', '.join(unknown)}"
        )
    values: dict[str, float] = {}
    for signal in MATCHING_SIGNALS:
        value = raw.get(signal)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise _fail(where, f"matching_weights '{signal}' must be a number")
        if not math.isfinite(value):
            raise _fail(where, f"matching_weights '{signal}' must be a finite number")
        if not MIN_SIGNAL_WEIGHT <= value <= MAX_SIGNAL_WEIGHT:
            raise _fail(
                where,
                f"matching_weights '{signal}' must be from {MIN_SIGNAL_WEIGHT} to "
                f"{MAX_SIGNAL_WEIGHT} (got {value})",
            )
        values[signal] = float(value)
    if abs(sum(values.values()) - 1.0) > _WEIGHT_SUM_TOLERANCE:
        raise _fail(
            where,
            f"matching_weights must add up to 1 (got {round(sum(values.values()), 6)})",
        )
    return MatchingWeights(**values)


def _parse_family(raw: Any, index: int) -> RoleFamily:
    if not isinstance(raw, dict):
        raise _fail(f"families[{index}]", "entry must be a mapping")
    where = f"family '{raw.get('id', index)}'"
    _check_keys(raw, _FAMILY_KEYS, _FAMILY_REQUIRED, where)

    family_id = _text(raw, "id", where)
    if not _ID.match(family_id):
        raise _fail(
            where,
            "id must be lowercase letters, digits and hyphens (it is a knowledge domain)",
        )
    selectable = raw.get("selectable", True)
    if not isinstance(selectable, bool):
        raise _fail(where, "'selectable' must be true or false")

    track = _text(raw, "track", where)
    if family_id == FALLBACK_FAMILY:
        if track != "all":
            raise _fail(where, "the fallback family must have track 'all'")
        if selectable:
            raise _fail(where, "the fallback family must have selectable: false")
    elif track not in TRACKS:
        raise _fail(where, f"track must be one of {', '.join(TRACKS)} (got {track!r})")

    return RoleFamily(
        id=family_id,
        label=_text(raw, "label", where),
        track=track,
        description=_text(raw, "description", where),
        example_roles=_text_list(raw, "example_roles", where, allow_empty=False),
        keywords=_text_list(raw, "keywords", where, allow_empty=True),
        selectable=selectable,
        matching_weights=_parse_matching_weights(raw.get("matching_weights"), where),
    )


def _parse_level(raw: Any, index: int) -> SeniorityLevel:
    if not isinstance(raw, dict):
        raise _fail(f"levels[{index}]", "entry must be a mapping")
    where = f"level '{raw.get('id', index)}'"
    _check_keys(raw, _LEVEL_KEYS, _LEVEL_REQUIRED, where)

    level_id = _text(raw, "id", where)
    if not _ID.match(level_id):
        raise _fail(where, "id must be lowercase letters, digits and hyphens")
    knowledge_level = _text(raw, "knowledge_level", where)
    if knowledge_level not in KNOWLEDGE_LEVELS:
        raise _fail(
            where,
            f"knowledge_level must be one of {', '.join(KNOWLEDGE_LEVELS)} "
            f"(got {knowledge_level!r})",
        )

    years_min = raw.get("years_min")
    years_max = raw.get("years_max")
    for name, value in (("years_min", years_min), ("years_max", years_max)):
        if value is None and name == "years_max":
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise _fail(where, f"'{name}' must be a whole number, 0 or more")
    if years_max is not None and years_max < years_min:
        raise _fail(where, "years_max must not be below years_min")

    return SeniorityLevel(
        id=level_id,
        label=_text(raw, "label", where),
        knowledge_level=knowledge_level,
        years_min=years_min,
        years_max=years_max,
        aliases=_text_list(raw, "aliases", where, allow_empty=True),
    )


def _check_no_shared_phrases(items, phrases_of, kind: str) -> None:
    """A phrase may point at one family (or level) only, or text matching is a coin toss."""
    owner: dict[str, str] = {}
    for item in items:
        for phrase in phrases_of(item):
            other = owner.setdefault(phrase, item.id)
            if other != item.id:
                raise RoleRegistryError(
                    f"the phrase {phrase!r} belongs to both {kind} '{other}' "
                    f"and {kind} '{item.id}'"
                )


def build_registry(data: Any) -> RoleRegistry:
    """Check parsed YAML data and build a registry. Raises RoleRegistryError."""
    if not isinstance(data, dict):
        raise RoleRegistryError("the registry file must be a mapping")
    unknown = sorted(set(data) - {"families", "levels"})
    if unknown:
        raise RoleRegistryError(f"unknown top-level key(s) {', '.join(unknown)}")
    raw_families = data.get("families")
    raw_levels = data.get("levels")
    if not isinstance(raw_families, list) or not raw_families:
        raise RoleRegistryError("'families' must be a non-empty list")
    if not isinstance(raw_levels, list) or not raw_levels:
        raise RoleRegistryError("'levels' must be a non-empty list")

    families = tuple(_parse_family(raw, i) for i, raw in enumerate(raw_families))
    levels = tuple(_parse_level(raw, i) for i, raw in enumerate(raw_levels))

    for items, kind in ((families, "family"), (levels, "level")):
        seen: set[str] = set()
        for item in items:
            if item.id in seen:
                raise RoleRegistryError(f"duplicate {kind} id '{item.id}'")
            seen.add(item.id)

    if FALLBACK_FAMILY not in {f.id for f in families}:
        raise RoleRegistryError(f"the fallback family '{FALLBACK_FAMILY}' is missing")
    if not any(f.selectable for f in families):
        raise RoleRegistryError("at least one family must be selectable")

    used = {lv.knowledge_level for lv in levels}
    missing = [lv for lv in KNOWLEDGE_LEVELS if lv not in used]
    if missing:
        raise RoleRegistryError(
            f"no level uses knowledge_level {', '.join(missing)}, so knowledge "
            "at that level could never be found"
        )

    _check_no_shared_phrases(
        [f for f in families if f.selectable], _family_phrases, "family"
    )
    _check_no_shared_phrases(levels, _level_phrases, "level")
    return RoleRegistry(families, levels)


def load_registry(path: Path | str | None = None) -> RoleRegistry:
    """Read and check a registry file. Raises RoleRegistryError on any problem."""
    file_path = Path(path) if path else DEFAULT_REGISTRY_PATH
    try:
        text = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RoleRegistryError(f"cannot read {file_path}: {exc}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise RoleRegistryError(f"{file_path} is not valid YAML: {exc}") from exc
    return build_registry(data)


@lru_cache(maxsize=1)
def get_registry() -> RoleRegistry:
    """The registry from `roles.yaml`, loaded once. Call `get_registry.cache_clear()`
    after changing the file in a running process (tests do this)."""
    return load_registry()


# ── the functions most callers use ───────────────────────────────────────────


def list_families(selectable_only: bool = True) -> tuple[RoleFamily, ...]:
    return get_registry().list_families(selectable_only)


def get_family(family_id: str | None) -> RoleFamily | None:
    return get_registry().get_family(family_id)


def resolve_family(text: str | None) -> RoleFamily | None:
    return get_registry().resolve_family(text)


def matching_weights(family_id: str | None = None) -> MatchingWeights:
    return get_registry().matching_weights(family_id)


def list_levels() -> tuple[SeniorityLevel, ...]:
    return get_registry().list_levels()


def get_level(level_id: str | None) -> SeniorityLevel | None:
    return get_registry().get_level(level_id)


def normalise_level(text: str | None) -> SeniorityLevel | None:
    return get_registry().normalise_level(text)


def knowledge_filters(
    family_id: str | None = None, level_id: str | None = None
) -> dict[str, str | None]:
    return get_registry().knowledge_filters(family_id, level_id)
