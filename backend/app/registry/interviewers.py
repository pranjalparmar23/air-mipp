"""Interviewer guide registry (Phase 9, task 7).

A guide says how the AI interviewer runs one kind of interview: who it is, how it opens,
how it picks the next question, what it must not do, how hard to ask at each seniority
level, and, for a panel, who the voices are. There is one file per interview type,
`app/llm/interviewers/<type id>.yaml`, plus `general.yaml`, which is the mixed mock
interview the app has always run.

This module loads the files, checks every one, and offers lookups. It is pure Python plus
PyYAML: no network, no model, no database. The interviewer turns a guide into prompt text
(task 7, step 3). What an interview *looks at* is not repeated here: that is the `focus`
list of the type in `interview_types.yaml`, and how an answer is *scored* is the rubric in
`app/llm/rubrics/`. One owner for each.

What a file holds (see `.claude/skills/interviewer-guide-authoring/SKILL.md`):

    id             the interview type id, and the file name without `.yaml`
    version        a whole number; raise it whenever any wording changes
    persona        one line: who the interviewer is and the tone they keep
    style          one line: how the questions are asked (one at a time, how long, how
                   formal)
    opening        one line: how the first question is chosen
    next_question  one line: how each later question is chosen (probe or move on)
    avoid          1 to 8 lines: what this interviewer never does in this type
    voices         the people on a panel, or an empty list for a single interviewer.
                   2 to 5 of them, each with a short `name` (shown before the question,
                   for example "Hiring manager") and a `concern` (what that person cares
                   about, so their questions differ)
    level_notes    one line for each seniority level in roles.yaml: how hard to ask, and
                   what to ask about, at that level

The text goes into a prompt template, so a curly brace in any line is refused: it would
be read as a template field. A type with no file uses `general`. Whether every selectable
interview type has a file is a separate question, answered by `types_without_guide`; the
loader does not insist, so the app still starts while files are being added.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Collection, Iterable, Sequence

import yaml

from app.registry.roles import SeniorityLevel, get_registry

DEFAULT_GUIDES_DIR = Path(__file__).resolve().parent.parent / "llm" / "interviewers"

# The guide used when an interview type has none (or the session has no type). It must be
# in the directory.
FALLBACK_GUIDE = "general"

MIN_AVOID = 1
MAX_AVOID = 8
# A panel has at least two people; more than five stops being a panel and becomes a
# crowd the model cannot keep apart.
MIN_VOICES = 2
MAX_VOICES = 5
# A voice name is written in front of a question, so it stays short.
MAX_VOICE_NAME_LENGTH = 30
# One line of guide text. The limit keeps the prompt small and the files readable.
MAX_LINE_LENGTH = 400

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_GUIDE_KEYS = {
    "id",
    "version",
    "persona",
    "style",
    "opening",
    "next_question",
    "avoid",
    "voices",
    "level_notes",
}
_VOICE_KEYS = {"name", "concern"}


class GuideRegistryError(ValueError):
    """A guide file is missing, malformed, or breaks a rule."""


@dataclass(frozen=True)
class Voice:
    name: str  # written before the question, e.g. "Hiring manager"
    concern: str  # what this person cares about


@dataclass(frozen=True)
class InterviewerGuide:
    id: str
    version: int
    persona: str
    style: str
    opening: str
    next_question: str
    avoid: tuple[str, ...]
    voices: tuple[Voice, ...]  # empty for a single interviewer
    level_notes: tuple[
        tuple[str, str], ...
    ]  # (level id, note), in the roles.yaml order

    @property
    def ref(self) -> str:
        """The id and version as one short label, e.g. "panel-v2"."""
        return f"{self.id}-v{self.version}"

    @property
    def is_panel(self) -> bool:
        return bool(self.voices)

    def voice_for(self, question_number: int) -> Voice | None:
        """The voice that asks question number `question_number` (counted from 1), or
        None for a single interviewer. The voices take turns in file order, so the
        choice is made by code and is the same every time."""
        if not self.voices:
            return None
        index = (max(question_number, 1) - 1) % len(self.voices)
        return self.voices[index]

    def level_note(self, level_id: str | None) -> str:
        """The line for this seniority level, or "" for none or an unknown level."""
        wanted = (level_id or "").strip().lower()
        for level, note in self.level_notes:
            if level == wanted:
                return note
        return ""


class GuideRegistry:
    """The checked guides plus their lookups. Build one with `load_interviewer_guides()`."""

    def __init__(self, guides: Iterable[InterviewerGuide]) -> None:
        self._by_id = {g.id: g for g in guides}

    def ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._by_id))

    def has(self, type_id: str | None) -> bool:
        return (type_id or "").strip().lower() in self._by_id

    def get(self, type_id: str | None) -> InterviewerGuide:
        """The guide for an interview type id. No id, an unknown id, or a type that has
        no file gets the fallback, so an interview never fails for a missing file."""
        value = (type_id or "").strip().lower()
        return self._by_id.get(value) or self._by_id[FALLBACK_GUIDE]


# ── loading and checking ─────────────────────────────────────────────────────


def _fail(where: str, message: str) -> GuideRegistryError:
    return GuideRegistryError(f"{where}: {message}")


def _line(value: Any, name: str, where: str) -> str:
    """Non-empty text of at most MAX_LINE_LENGTH characters with no curly brace. Runs of
    white space (including the line breaks of a folded YAML scalar) are squeezed to one
    space, so the result is always one line."""
    if not isinstance(value, str) or not value.strip():
        raise _fail(where, f"'{name}' must be a non-empty string")
    text = " ".join(value.split())
    if len(text) > MAX_LINE_LENGTH:
        raise _fail(where, f"'{name}' must be {MAX_LINE_LENGTH} characters or fewer")
    if "{" in text or "}" in text:
        raise _fail(where, f"'{name}' must not contain a curly brace")
    return text


def _whole_number(value: Any, name: str, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _fail(where, f"'{name}' must be a whole number, 1 or more")
    return value


def _parse_avoid(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not (MIN_AVOID <= len(value) <= MAX_AVOID):
        raise _fail(
            where, f"'avoid' must be a list of {MIN_AVOID} to {MAX_AVOID} lines"
        )
    return tuple(_line(item, "avoid", where) for item in value)


def _parse_voice(raw: Any, index: int, where: str) -> Voice:
    spot = f"{where}, voice {index + 1}"
    if not isinstance(raw, dict):
        raise _fail(spot, "entry must be a mapping")
    unknown = sorted(set(raw) - _VOICE_KEYS)
    if unknown:
        raise _fail(spot, f"unknown key(s) {', '.join(unknown)}")
    missing = sorted(_VOICE_KEYS - set(raw))
    if missing:
        raise _fail(spot, f"missing key(s) {', '.join(missing)}")

    name = _line(raw["name"], "name", spot)
    if len(name) > MAX_VOICE_NAME_LENGTH:
        raise _fail(
            spot,
            f"'name' must be {MAX_VOICE_NAME_LENGTH} characters or fewer ({name!r})",
        )
    if ":" in name:
        raise _fail(spot, f"'name' must not contain a colon ({name!r})")
    return Voice(name=name, concern=_line(raw["concern"], "concern", spot))


def _parse_voices(value: Any, where: str) -> tuple[Voice, ...]:
    if not isinstance(value, list):
        raise _fail(
            where, "'voices' must be a list (an empty one for a single interviewer)"
        )
    if not value:
        return ()
    if not MIN_VOICES <= len(value) <= MAX_VOICES:
        raise _fail(
            where,
            f"'voices' must be empty or have {MIN_VOICES} to {MAX_VOICES} people",
        )
    voices = tuple(_parse_voice(raw, i, where) for i, raw in enumerate(value))
    seen: set[str] = set()
    for voice in voices:
        folded = voice.name.lower()
        if folded in seen:
            raise _fail(where, f"voice name '{voice.name}' appears twice")
        seen.add(folded)
    return voices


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


def build_guide(
    data: Any, *, expected_id: str | None = None, levels: Sequence[SeniorityLevel]
) -> InterviewerGuide:
    """Check one parsed guide file and build it. Raises GuideRegistryError.

    `expected_id` is the file name without `.yaml`; the `id` inside must match it, so a
    copied file cannot quietly run as another type.
    """
    where = f"guide '{expected_id}'" if expected_id else "guide"
    if not isinstance(data, dict):
        raise _fail(where, "the file must be a mapping")
    unknown = sorted(set(data) - _GUIDE_KEYS)
    if unknown:
        raise _fail(where, f"unknown key(s) {', '.join(unknown)}")
    missing = sorted(_GUIDE_KEYS - set(data))
    if missing:
        raise _fail(where, f"missing key(s) {', '.join(missing)}")

    guide_id = data["id"]
    if not isinstance(guide_id, str) or not _ID.match(guide_id):
        raise _fail(where, "id must be lowercase letters, digits and hyphens")
    if expected_id is not None and guide_id != expected_id:
        raise _fail(
            where, f"id {guide_id!r} does not match the file name {expected_id!r}"
        )
    where = f"guide '{guide_id}'"

    return InterviewerGuide(
        id=guide_id,
        version=_whole_number(data["version"], "version", where),
        persona=_line(data["persona"], "persona", where),
        style=_line(data["style"], "style", where),
        opening=_line(data["opening"], "opening", where),
        next_question=_line(data["next_question"], "next_question", where),
        avoid=_parse_avoid(data["avoid"], where),
        voices=_parse_voices(data["voices"], where),
        level_notes=_parse_level_notes(
            data["level_notes"], tuple(lv.id for lv in levels), where
        ),
    )


def build_guides(
    parsed: dict[str, Any], *, levels: Sequence[SeniorityLevel]
) -> GuideRegistry:
    """Build a registry from `{file name without .yaml: parsed data}`. Raises
    GuideRegistryError, and when the fallback guide is missing."""
    guides = [
        build_guide(data, expected_id=name, levels=levels)
        for name, data in sorted(parsed.items())
    ]
    if FALLBACK_GUIDE not in {g.id for g in guides}:
        raise GuideRegistryError(f"the fallback guide '{FALLBACK_GUIDE}' is missing")
    return GuideRegistry(guides)


def load_interviewer_guides(
    directory: Path | str | None = None,
    *,
    levels: Sequence[SeniorityLevel] | None = None,
) -> GuideRegistry:
    """Read and check every `*.yaml` file in a directory. Raises GuideRegistryError.

    The seniority levels default to those in `roles.yaml`.
    """
    folder = Path(directory) if directory else DEFAULT_GUIDES_DIR
    if not folder.is_dir():
        raise GuideRegistryError(f"{folder} is not a directory")

    parsed: dict[str, Any] = {}
    for path in sorted(folder.glob("*.yaml")):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise GuideRegistryError(f"cannot read {path}: {exc}") from exc
        try:
            parsed[path.stem] = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise GuideRegistryError(f"{path} is not valid YAML: {exc}") from exc

    return build_guides(
        parsed, levels=get_registry().list_levels() if levels is None else levels
    )


@lru_cache(maxsize=1)
def get_interviewer_guides() -> GuideRegistry:
    """The registry from `app/llm/interviewers/`, loaded once. Call
    `get_interviewer_guides.cache_clear()` after changing a file in a running process
    (tests do this). It reads the role registry once, so clear that cache too."""
    return load_interviewer_guides()


# ── the functions most callers use ───────────────────────────────────────────


def get_interviewer_guide(type_id: str | None) -> InterviewerGuide:
    """The guide to run an interview of this type with (the fallback if none)."""
    return get_interviewer_guides().get(type_id)


def types_without_guide(
    type_ids: Collection[str], registry: GuideRegistry | None = None
) -> tuple[str, ...]:
    """The ids, in the order given, that have no guide file of their own.

    Pass the ids of the selectable interview types. A test uses this to make sure no type
    the app offers is silently run with `general`.
    """
    known = registry or get_interviewer_guides()
    return tuple(t for t in type_ids if not known.has(t))
