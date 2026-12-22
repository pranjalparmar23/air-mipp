"""InterviewConfig — how one mock interview is set up (Phase 9, task 5).

A config says which kind of interview this is: the role family, the seniority level,
the interview type, how many questions, the language, and whether voice is planned. It
is built from what the candidate chose on the setup screen (or from nothing at all) and
saved with the session, so a session can always be read back the way it was started.

Rules:
  - Every field is optional. `build_config()` with nothing gives the interview the app
    has always run: family `general`, level `mid`, type `general`, 6 questions, English,
    no voice. That is what keeps the old start request ({company, role}) working.
  - A choice is checked against the registries (`roles.yaml`, `interview_types.yaml`).
    A bad value raises `InterviewConfigError` with a message that says what to send
    instead. The route turns it into a 422.
  - A recommendation never blocks: a type that is not recommended for the chosen family
    or level is accepted. Only a type that cannot run yet (selectable: false) is refused.
  - `from_stored()` never raises. A stored config is history, so a value that the
    registry no longer knows falls back to the default instead of making the session
    unreadable.

Pure Python: no network, model or database. The loaded registries are cached by their
own modules.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from app.registry import (
    FALLBACK_TYPE,
    InterviewType,
    content_types_for,
    get_interview_type,
    knowledge_filters,
    list_interview_types,
    resolve_interview_type,
)
from app.registry.roles import (
    FALLBACK_FAMILY,
    RoleFamily,
    SeniorityLevel,
    get_family,
    get_level,
    list_families,
    list_levels,
    normalise_level,
    resolve_family,
)

# The level used when none is given. It is what an unfiltered interview has always been:
# no one asked for "entry" or "senior", so the middle is the neutral choice.
DEFAULT_LEVEL = "mid"
DEFAULT_LANGUAGE = "en"
# Languages the app can run an interview in. Only English until the i18n work (Task 12);
# a code outside this list is refused with "not available yet".
SUPPORTED_LANGUAGES: tuple[str, ...] = ("en",)
# Bump when the stored shape changes, so old rows can be told apart.
STORED_VERSION = 1


class InterviewConfigError(ValueError):
    """A choice that cannot be used. `field` names the input, `str(error)` says why."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field
        self.message = message


@dataclass(frozen=True)
class InterviewConfig:
    """A checked set-up. Build one with `build_config()`, not by hand."""

    role_family: str
    level: str
    interview_type: str
    max_questions: int
    language: str
    voice: bool

    # ── what the ids stand for ─────────────────────────────────────────────

    @property
    def family(self) -> RoleFamily:
        found = get_family(self.role_family)
        return found if found is not None else _fallback_family()

    @property
    def level_info(self) -> SeniorityLevel:
        found = get_level(self.level)
        return found if found is not None else _default_level()

    @property
    def type_info(self) -> InterviewType:
        found = get_interview_type(self.interview_type)
        return found if found is not None else _fallback_type()

    # ── what the rest of the app needs ─────────────────────────────────────

    @property
    def filters(self) -> dict[str, str | None]:
        """`domain`, `role_family` and `level` for the knowledge retriever. A value is
        None when that filter must not be applied (the `general` family)."""
        return knowledge_filters(self.family.id, self.level_info.id)

    @property
    def content_types(self) -> tuple[str, ...]:
        """The knowledge content types this interview type draws on. Empty means no
        knowledge applies: do not pass it to the retriever as "no filter"."""
        return content_types_for(self.type_info.id)

    @property
    def minutes(self) -> int:
        return self.type_info.minutes

    def to_stored(self) -> dict[str, Any]:
        """The form saved in the session row: ids and numbers only."""
        return {
            "v": STORED_VERSION,
            "role_family": self.role_family,
            "level": self.level,
            "interview_type": self.interview_type,
            "max_questions": self.max_questions,
            "language": self.language,
            "voice": self.voice,
        }

    def describe(self) -> dict[str, Any]:
        """The form returned by the API: the ids, their labels, and the size."""
        return {
            "role_family": self.family.id,
            "role_family_label": self.family.label,
            "level": self.level_info.id,
            "level_label": self.level_info.label,
            "interview_type": self.type_info.id,
            "interview_type_label": self.type_info.label,
            "max_questions": self.max_questions,
            "minutes": self.minutes,
            "language": self.language,
            "voice": self.voice,
        }


# ── building a config from a request ─────────────────────────────────────────


def build_config(
    *,
    role_family: str | None = None,
    level: str | None = None,
    interview_type: str | None = None,
    max_questions: int | None = None,
    language: str | None = None,
    voice: bool | None = None,
) -> InterviewConfig:
    """Check what the candidate chose and fill in the rest.

    None or blank text means "not chosen". Raises InterviewConfigError for the first
    choice that cannot be used, in the order of the fields above.
    """
    family = _pick_family(role_family)
    chosen_level = _pick_level(level)
    chosen_type = _pick_type(interview_type)
    count = _pick_count(max_questions, chosen_type)
    return InterviewConfig(
        role_family=family.id,
        level=chosen_level.id,
        interview_type=chosen_type.id,
        max_questions=count,
        language=_pick_language(language),
        voice=_pick_voice(voice),
    )


def default_config() -> InterviewConfig:
    """The interview the app has always run (see the module docstring)."""
    return _default_config()


@lru_cache(maxsize=1)
def _default_config() -> InterviewConfig:
    return build_config()


def from_stored(data: Any) -> InterviewConfig:
    """Read a config back from a session row. Never raises.

    `None` (a session from before configs were saved) or anything that is not a dict
    gives the default config. Inside a dict (an empty one included), each field that is
    missing or no longer valid takes its default. The question count is kept as saved
    whenever it is a whole number of at least 1, even if the type's range has changed
    since: the session started with that many questions and must end with them.
    """
    if not isinstance(data, dict):
        return default_config()

    family = get_family(_text(data.get("role_family")))
    level = get_level(_text(data.get("level")))
    kind = get_interview_type(_text(data.get("interview_type")))
    kind = kind if kind is not None else _fallback_type()

    count = data.get("max_questions")
    if not _is_whole_number(count) or count < 1:
        count = kind.questions.default

    language = _text(data.get("language"))
    voice = data.get("voice")
    return InterviewConfig(
        role_family=family.id if family is not None else FALLBACK_FAMILY,
        level=level.id if level is not None else DEFAULT_LEVEL,
        interview_type=kind.id,
        max_questions=count,
        language=language if language else DEFAULT_LANGUAGE,
        voice=voice if isinstance(voice, bool) else False,
    )


# ── one function per field ───────────────────────────────────────────────────


def _pick_family(value: Any) -> RoleFamily:
    text = _given(value, "role_family")
    if text is None:
        return _fallback_family()
    found = get_family(text) or resolve_family(text)
    if found is None:
        raise InterviewConfigError(
            "role_family",
            f"{text!r} is not a role family. Choose one of: {_family_ids()}.",
        )
    return found


def _pick_level(value: Any) -> SeniorityLevel:
    text = _given(value, "level")
    if text is None:
        return _default_level()
    found = get_level(text) or normalise_level(text)
    if found is None:
        known = ", ".join(lv.id for lv in list_levels())
        raise InterviewConfigError(
            "level", f"{text!r} is not a seniority level. Choose one of: {known}."
        )
    return found


def _pick_type(value: Any) -> InterviewType:
    text = _given(value, "interview_type")
    if text is None:
        return _fallback_type()
    # An exact id first (this also accepts the fallback id, which is what a client
    # sends back after reading a session that was started without a type).
    found = get_interview_type(text) or resolve_interview_type(text)
    if found is None:
        raise InterviewConfigError(
            "interview_type",
            f"{text!r} is not an interview type. Choose one of: {_type_ids()}.",
        )
    if found.id != FALLBACK_TYPE and not found.selectable:
        raise InterviewConfigError(
            "interview_type",
            f"{found.label!r} ({found.id}) is not available yet. "
            f"Choose one of: {_type_ids()}.",
        )
    return found


def _pick_count(value: Any, kind: InterviewType) -> int:
    if value is None:
        return kind.questions.default
    if not _is_whole_number(value):
        raise InterviewConfigError("max_questions", "max_questions must be a number.")
    low, high = kind.questions.minimum, kind.questions.maximum
    if not low <= value <= high:
        if low == high:
            allowed = f"exactly {low}"
        else:
            allowed = f"between {low} and {high}"
        raise InterviewConfigError(
            "max_questions",
            f"{kind.label} has {allowed} questions, not {value}.",
        )
    return value


def _pick_language(value: Any) -> str:
    text = _given(value, "language")
    if text is None:
        return DEFAULT_LANGUAGE
    # "en-GB", "en_gb" and "EN" are all English: the primary part is what counts.
    primary = text.lower().replace("_", "-").split("-")[0]
    if not (2 <= len(primary) <= 3 and primary.isascii() and primary.isalpha()):
        raise InterviewConfigError(
            "language", f"{text!r} is not a language code (for example 'en')."
        )
    if primary not in SUPPORTED_LANGUAGES:
        raise InterviewConfigError(
            "language",
            f"Language {primary!r} is not available yet. "
            f"Available: {', '.join(SUPPORTED_LANGUAGES)}.",
        )
    return primary


def _pick_voice(value: Any) -> bool:
    if value is None:
        return False
    if not isinstance(value, bool):
        raise InterviewConfigError("voice", "voice must be true or false.")
    return value


# ── small helpers ────────────────────────────────────────────────────────────


def _given(value: Any, field: str) -> str | None:
    """The text of a choice, or None when nothing was chosen (None or blank)."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise InterviewConfigError(field, f"{field} must be text.")
    text = value.strip()
    return text or None


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _is_whole_number(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _family_ids() -> str:
    return ", ".join(f.id for f in list_families())


def _type_ids() -> str:
    return ", ".join(t.id for t in list_interview_types())


def _fallback_family() -> RoleFamily:
    found = get_family(FALLBACK_FAMILY)
    assert found is not None  # the roles registry refuses to load without it
    return found


def _default_level() -> SeniorityLevel:
    found = get_level(DEFAULT_LEVEL)
    assert found is not None, f"roles.yaml has no level {DEFAULT_LEVEL!r}"
    return found


def _fallback_type() -> InterviewType:
    found = get_interview_type(FALLBACK_TYPE)
    assert found is not None  # the type registry refuses to load without it
    return found
