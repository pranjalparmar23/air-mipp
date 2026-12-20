"""Load the skills extract and map a skill phrase to one canonical skill.

The extract (`data/skills.v1.json`) is built offline by `scripts/build_skills_taxonomy.py`
from ESCO and the O*NET Database. The reviewed alias list is `aliases.yaml`, next to
this file. Nothing here calls a network service, and nothing here guesses.

How a phrase is mapped (`Taxonomy.resolve`)
  1. The phrase is turned into a key with `normalise_label` (case, accents, dashes,
     slashes and apostrophes do not matter; plurals do).
  2. The key is looked up in this order, and the first step that has an answer wins:
       alias               our reviewed list, which overrides everything below
       preferred label     exactly one skill has this preferred label
       alternative label   exactly one skill has this alternative label
  3. If two or more skills tie at the same step, the answer is "ambiguous" and no
     skill is returned. A tie is never broken by guessing.
  4. If nothing matched and the phrase has a bracketed part, such as
     "React (JavaScript library)", the lookup is tried once more without it.

Anything else (a misspelling, a plural, an unusual phrase) returns no skill. That is
the designed behaviour for this task: a missing answer is safe, a wrong answer is not.

A preferred label wins over another skill's alternative label because a preferred
label is the name ESCO gives that concept itself ("ethics"), while an alternative
label is one of several ways to say something else ("morality" lists "ethics").

The result carries `how`, so callers and measurements can tell an alias from a label.
"""

import gzip
import json
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.skills.normalise import NORMALISE_VERSION, normalise_label

DEFAULT_DATA_PATH = Path(__file__).with_name("data") / "skills.v1.json"
DEFAULT_ALIASES_PATH = Path(__file__).with_name("aliases.yaml")

SUPPORTED_FORMAT_VERSION = 1
ALIAS_FILE_VERSION = 1

# How a phrase was resolved (`Resolution.how`).
ALIAS = "alias"
PREFERRED_LABEL = "preferred_label"
ALTERNATIVE_LABEL = "alternative_label"
AMBIGUOUS = "ambiguous"
UNKNOWN = "unknown"
EMPTY = "empty"

_ID_PREFIX = {"esco": "esco:", "onet": "onet:"}
_BRACKETED = re.compile(r"\([^)]*\)")


class SkillTaxonomyError(ValueError):
    """The extract or the alias file is missing, stale, or breaks a rule."""


@dataclass(frozen=True)
class Skill:
    """One canonical skill. `src` is "esco" or "onet"; `kind` is skill, knowledge or tool."""

    id: str
    label: str
    alt: tuple[str, ...]
    src: str
    kind: str | None
    reuse: str | None
    categories: tuple[str, ...] = ()
    hot: bool = False
    in_demand: bool = False
    occupations: int = 0


@dataclass(frozen=True)
class Resolution:
    """The answer for one phrase.

    `skill` is None when `how` is "ambiguous", "unknown" or "empty". For "ambiguous",
    `candidates` lists the ids that tied. `without_brackets` is True when the answer
    came from the second try, after the bracketed part was removed.
    """

    skill: Skill | None
    how: str
    key: str = ""
    candidates: tuple[str, ...] = ()
    without_brackets: bool = False


# ---------------------------------------------------------------------------
# Reading the files
# ---------------------------------------------------------------------------


def _read_json(path: Path) -> Any:
    if not path.is_file():
        raise SkillTaxonomyError(
            f"skills extract not found: {path}. "
            "Build it with `python -m scripts.build_skills_taxonomy` from backend/."
        )
    try:
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        raise SkillTaxonomyError(f"skills extract {path.name} cannot be read: {exc}")


def _skill_from_entry(entry: Any) -> Skill:
    if not isinstance(entry, dict):
        raise SkillTaxonomyError(f"a skill entry is not an object: {entry!r}")
    for field in ("id", "label", "alt", "src"):
        if field not in entry:
            raise SkillTaxonomyError(f"a skill entry lacks {field!r}: {entry!r}")
    skill_id, label, alt, src = entry["id"], entry["label"], entry["alt"], entry["src"]
    if not isinstance(skill_id, str) or not isinstance(label, str) or not label.strip():
        raise SkillTaxonomyError(f"a skill entry has a bad id or label: {entry!r}")
    if not isinstance(alt, list) or not all(isinstance(a, str) for a in alt):
        raise SkillTaxonomyError(f"{skill_id}: 'alt' must be a list of text")
    if src not in _ID_PREFIX or not skill_id.startswith(_ID_PREFIX[src]):
        raise SkillTaxonomyError(f"{skill_id}: id does not match source {src!r}")
    return Skill(
        id=skill_id,
        label=label,
        alt=tuple(alt),
        src=src,
        kind=entry.get("kind"),
        reuse=entry.get("reuse"),
        categories=tuple(entry.get("categories") or ()),
        hot=bool(entry.get("hot", False)),
        in_demand=bool(entry.get("in_demand", False)),
        occupations=int(entry.get("occupations") or 0),
    )


class _UniqueKeyLoader(yaml.SafeLoader):
    """A YAML loader that refuses a repeated key (the default one keeps the last)."""


def _no_repeated_keys(
    loader: yaml.SafeLoader, node: yaml.MappingNode, deep: bool = False
):
    seen: set[Any] = set()
    for key_node, _value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            raise SkillTaxonomyError(f"aliases file repeats the key {key!r}")
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_repeated_keys
)


def _read_aliases(path: Path) -> dict[str, str]:
    """Alias phrase -> target (a skill id, or the exact preferred label of one skill)."""
    if not path.is_file():
        raise SkillTaxonomyError(f"aliases file not found: {path}")
    try:
        document = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
    except yaml.YAMLError as exc:
        raise SkillTaxonomyError(f"aliases file is not valid YAML: {exc}")
    if not isinstance(document, Mapping):
        raise SkillTaxonomyError(
            "aliases file must be a mapping with 'version' and 'aliases'"
        )
    if document.get("version") != ALIAS_FILE_VERSION:
        raise SkillTaxonomyError(
            f"aliases file version must be {ALIAS_FILE_VERSION}, got {document.get('version')!r}"
        )
    aliases = document.get("aliases")
    if not isinstance(aliases, Mapping) or not aliases:
        raise SkillTaxonomyError("aliases file needs a non-empty 'aliases' mapping")
    for alias, target in aliases.items():
        if (
            not isinstance(alias, str)
            or not isinstance(target, str)
            or not target.strip()
        ):
            raise SkillTaxonomyError(
                f"alias {alias!r} must map text to text, got {target!r}"
            )
    return dict(aliases)


# ---------------------------------------------------------------------------
# The taxonomy
# ---------------------------------------------------------------------------


class Taxonomy:
    """All canonical skills, with exact lookups. Build one with `load_taxonomy`."""

    def __init__(
        self,
        meta: Mapping[str, Any],
        skills: Iterable[Skill],
        aliases: Mapping[str, str] | None = None,
    ) -> None:
        self.meta = dict(meta)
        self._by_id: dict[str, Skill] = {}
        preferred: dict[str, set[str]] = defaultdict(set)
        alternative: dict[str, set[str]] = defaultdict(set)
        for skill in skills:
            if skill.id in self._by_id:
                raise SkillTaxonomyError(f"the extract lists {skill.id} twice")
            self._by_id[skill.id] = skill
            key = normalise_label(skill.label)
            if not key:
                raise SkillTaxonomyError(f"{skill.id} has no usable label")
            preferred[key].add(skill.id)
            for label in skill.alt:
                alt_key = normalise_label(label)
                if alt_key:
                    alternative[alt_key].add(skill.id)
        if not self._by_id:
            raise SkillTaxonomyError("the extract has no skills")
        self._preferred = {k: tuple(sorted(v)) for k, v in preferred.items()}
        self._alternative = {k: tuple(sorted(v)) for k, v in alternative.items()}
        self._aliases: dict[str, str] = {}
        self._alias_phrases: dict[str, str] = {}
        for phrase, target in (aliases or {}).items():
            self._add_alias(phrase, target)

    # -- aliases ----------------------------------------------------------

    def _target_id(self, phrase: str, target: str) -> str:
        target = target.strip()
        if target.startswith(tuple(_ID_PREFIX.values())):
            if target not in self._by_id:
                raise SkillTaxonomyError(
                    f"alias {phrase!r}: no skill has the id {target}"
                )
            return target
        owners = self._preferred.get(normalise_label(target), ())
        if not owners:
            raise SkillTaxonomyError(
                f"alias {phrase!r}: no skill has the preferred label {target!r}"
            )
        if len(owners) > 1:
            raise SkillTaxonomyError(
                f"alias {phrase!r}: {len(owners)} skills have the preferred label "
                f"{target!r} ({', '.join(owners)}); give the id instead"
            )
        return owners[0]

    def _add_alias(self, phrase: str, target: str) -> None:
        key = normalise_label(phrase)
        if not key:
            raise SkillTaxonomyError(f"alias {phrase!r} has no usable text")
        if key in self._aliases:
            raise SkillTaxonomyError(
                f"aliases {self._alias_phrases[key]!r} and {phrase!r} are the same after "
                "normalising"
            )
        self._aliases[key] = self._target_id(phrase, target)
        self._alias_phrases[key] = phrase

    @property
    def aliases(self) -> dict[str, str]:
        """Normalised alias key -> skill id (a copy)."""
        return dict(self._aliases)

    # -- lookups ----------------------------------------------------------

    def __len__(self) -> int:
        return len(self._by_id)

    def __contains__(self, skill_id: object) -> bool:
        return skill_id in self._by_id

    def get(self, skill_id: str) -> Skill | None:
        return self._by_id.get(skill_id)

    def skills(self) -> Iterable[Skill]:
        return self._by_id.values()

    def _resolve_key(self, key: str, *, use_aliases: bool = True) -> Resolution:
        if use_aliases and key in self._aliases:
            return Resolution(self._by_id[self._aliases[key]], ALIAS, key)
        for index, how in (
            (self._preferred, PREFERRED_LABEL),
            (self._alternative, ALTERNATIVE_LABEL),
        ):
            owners = index.get(key, ())
            if len(owners) == 1:
                return Resolution(self._by_id[owners[0]], how, key)
            if len(owners) > 1:
                return Resolution(None, AMBIGUOUS, key, owners)
        return Resolution(None, UNKNOWN, key)

    def resolve(self, text: str, *, use_aliases: bool = True) -> Resolution:
        """Map one phrase to a skill, and say how. See the module notes for the rules.

        `use_aliases=False` skips our alias list, which shows what ESCO and O*NET
        alone would answer (used to check that an alias is not redundant).
        """
        key = normalise_label(text)
        if not key:
            return Resolution(None, EMPTY)
        found = self._resolve_key(key, use_aliases=use_aliases)
        if found.how != UNKNOWN or "(" not in text:
            return found
        shorter = normalise_label(_BRACKETED.sub(" ", text))
        if shorter and shorter != key:
            retry = self._resolve_key(shorter, use_aliases=use_aliases)
            if retry.how != UNKNOWN:
                return Resolution(
                    retry.skill, retry.how, retry.key, retry.candidates, True
                )
        return found

    def lookup(self, text: str) -> Skill | None:
        """The skill for a phrase, or None when there is no single clear answer."""
        return self.resolve(text).skill

    def map_skills(self, phrases: Iterable[str]) -> list[Resolution]:
        """Resolve each phrase, in the same order, repeats included."""
        return [self.resolve(phrase) for phrase in phrases]


def load_taxonomy(
    data_path: Path | str | None = None,
    aliases_path: Path | str | None = None,
) -> Taxonomy:
    """Read the extract and the alias file, and check both. Raises `SkillTaxonomyError`."""
    path = Path(data_path) if data_path else DEFAULT_DATA_PATH
    document = _read_json(path)
    if (
        not isinstance(document, dict)
        or "meta" not in document
        or "skills" not in document
    ):
        raise SkillTaxonomyError(f"{path.name} must hold 'meta' and 'skills'")
    meta = document["meta"]
    if (
        not isinstance(meta, dict)
        or meta.get("format_version") != SUPPORTED_FORMAT_VERSION
    ):
        raise SkillTaxonomyError(
            f"{path.name}: format_version must be {SUPPORTED_FORMAT_VERSION}, "
            f"got {meta.get('format_version') if isinstance(meta, dict) else None!r}"
        )
    if meta.get("normalise_version") != NORMALISE_VERSION:
        raise SkillTaxonomyError(
            f"{path.name} was built with text rules version {meta.get('normalise_version')!r} "
            f"but the code uses version {NORMALISE_VERSION}. Rebuild the extract with "
            "`python -m scripts.build_skills_taxonomy`."
        )
    if not isinstance(document["skills"], list):
        raise SkillTaxonomyError(f"{path.name}: 'skills' must be a list")
    skills = [_skill_from_entry(entry) for entry in document["skills"]]
    aliases = _read_aliases(
        Path(aliases_path) if aliases_path else DEFAULT_ALIASES_PATH
    )
    return Taxonomy(meta, skills, aliases)


@lru_cache(maxsize=1)
def get_taxonomy() -> Taxonomy:
    """The shared taxonomy, loaded once (about a second the first time)."""
    return load_taxonomy()


def resolve_skill(text: str) -> Resolution:
    return get_taxonomy().resolve(text)


def lookup_skill(text: str) -> Skill | None:
    return get_taxonomy().lookup(text)


def map_skills(phrases: Iterable[str]) -> list[Resolution]:
    return get_taxonomy().map_skills(phrases)
