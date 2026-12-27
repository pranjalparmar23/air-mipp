"""Protected topics: what an interviewer must not ask, and what a model should not see
(Phase 9, task 14).

`protected_topics.yaml` lists ten topics (age, gender, marital and family status,
pregnancy, religion and caste, national origin and accent, health, sexual orientation,
looks, politics and union membership). For each topic it holds two kinds of pattern:

- `ask`: how a QUESTION to the candidate asks about their own characteristic;
- `state`: how a person STATES the characteristic about themselves in a resume.

This module loads the file, checks every entry, and answers three questions:

    question_topics("Are you married?")        -> ("marital-family",)
    is_discriminatory_question("How would you design for users with disabilities?")
                                               -> False
    statements("Date of birth: 12/03/1996")    -> (Statement(topic="age", start=0, end=26),)

It is pure Python plus PyYAML: no network, no model, no database. It never keeps or
returns the text it matched, only the topic id and the position, so a caller can log the
topic without logging what a person said or wrote.

What it is for: a code check behind the prompt rules (Task 14). Prompts only ask a model
to behave; this finds the questions that slipped through. It is a safety net, not a
promise: a question can be discriminatory in words no list contains (open item in
docs/architecture/universal-interviews.md).
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

DEFAULT_TOPICS_PATH = Path(__file__).with_name("protected_topics.yaml")

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_TOP_KEYS = {"version", "topics"}
_TOPIC_KEYS = {"id", "label", "ask", "state"}
_SUPPORTED_VERSION = 1


class ProtectedTopicsError(ValueError):
    """The protected-topics data is wrong. The message says where."""


@dataclass(frozen=True)
class ProtectedTopic:
    """One topic with its compiled patterns."""

    id: str
    label: str
    ask: tuple[re.Pattern[str], ...]
    state: tuple[re.Pattern[str], ...]


@dataclass(frozen=True)
class Statement:
    """Where a person states a protected characteristic in a text.

    Only the topic and the position are kept, never the words.
    """

    topic: str
    start: int
    end: int


# ── Normalising a question ───────────────────────────────────────────────────

_CONTRACTIONS = (
    (re.compile(r"\bwon't\b"), "will not"),
    (re.compile(r"\bcan't\b"), "can not"),
    (re.compile(r"n't\b"), " not"),
    (re.compile(r"'re\b"), " are"),
    (re.compile(r"'m\b"), " am"),
    (re.compile(r"'ve\b"), " have"),
    (re.compile(r"'ll\b"), " will"),
    (re.compile(r"'d\b"), " would"),
    (re.compile(r"\b(what|who|where|how|that|there|it|he|she)'s\b"), r"\1 is"),
)


# "Aren't you married?" is spoken as "are not you married". The patterns are written for
# the plain form ("are you married"), so a "not" between the verb and "you" is dropped.
_TAG_QUESTION = re.compile(
    r"\b(are|do|did|were|have|will|would|could|should|can) not (you|your)\b"
)


def normalise_question(text: str | None) -> str:
    """Lower case, contractions spelled out, punctuation turned into single spaces.

    "What's your age?" -> "what is your age". "Aren't you married?" -> "are you
    married", so asking it in the negative does not get past a pattern for the plain form.
    """
    if not text:
        return ""
    lowered = text.casefold().replace("\u2019", "'").replace("\u2018", "'")
    for pattern, replacement in _CONTRACTIONS:
        lowered = pattern.sub(replacement, lowered)
    lowered = lowered.replace("'", "")
    lowered = re.sub(r"[\W_]+", " ", lowered).strip()
    return _TAG_QUESTION.sub(r"\1 \2", lowered)


# ── The registry ─────────────────────────────────────────────────────────────


class ProtectedTopics:
    """All topics, with the checks. Build one with `load_protected_topics`."""

    def __init__(self, topics: tuple[ProtectedTopic, ...]) -> None:
        self._topics = topics
        self._by_id = {topic.id: topic for topic in topics}

    @property
    def topics(self) -> tuple[ProtectedTopic, ...]:
        return self._topics

    def ids(self) -> tuple[str, ...]:
        return tuple(topic.id for topic in self._topics)

    def get(self, topic_id: str | None) -> ProtectedTopic | None:
        return self._by_id.get((topic_id or "").strip().lower())

    def question_topics(self, text: str | None) -> tuple[str, ...]:
        """The ids of the topics a question asks about, in file order. Empty if none."""
        normalised = normalise_question(text)
        if not normalised:
            return ()
        return tuple(
            topic.id
            for topic in self._topics
            if any(pattern.search(normalised) for pattern in topic.ask)
        )

    def is_discriminatory_question(self, text: str | None) -> bool:
        return bool(self.question_topics(text))

    def statements(self, text: str | None) -> tuple[Statement, ...]:
        """Every place a text states a protected characteristic, in order of position.

        Positions are into `text` as given. Overlapping matches are all reported;
        whoever cuts the text out should merge them.
        """
        if not text:
            return ()
        found = [
            Statement(topic=topic.id, start=match.start(), end=match.end())
            for topic in self._topics
            for pattern in topic.state
            for match in pattern.finditer(text)
        ]
        return tuple(sorted(found, key=lambda s: (s.start, s.end, s.topic)))


# ── Loading and checking ─────────────────────────────────────────────────────


def _compile(pattern: Any, where: str) -> re.Pattern[str]:
    if not isinstance(pattern, str) or not pattern.strip():
        raise ProtectedTopicsError(f"{where}: a pattern must be a non-empty string")
    try:
        compiled = re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        raise ProtectedTopicsError(f"{where}: bad pattern {pattern!r}: {exc}") from exc
    if compiled.search(""):
        raise ProtectedTopicsError(f"{where}: pattern {pattern!r} matches empty text")
    return compiled


def _compile_list(
    value: Any, where: str, *, required: bool
) -> tuple[re.Pattern[str], ...]:
    if value is None:
        value = []
    if not isinstance(value, list):
        raise ProtectedTopicsError(f"{where} must be a list")
    if required and not value:
        raise ProtectedTopicsError(f"{where} must not be empty")
    seen: set[str] = set()
    compiled = []
    for index, pattern in enumerate(value):
        item = f"{where}[{index}]"
        built = _compile(pattern, item)
        if built.pattern in seen:
            raise ProtectedTopicsError(f"{item}: the pattern is listed twice")
        seen.add(built.pattern)
        compiled.append(built)
    return tuple(compiled)


def build_protected_topics(data: Any) -> ProtectedTopics:
    """Check parsed YAML and build the topics. Raises `ProtectedTopicsError`."""
    if not isinstance(data, dict):
        raise ProtectedTopicsError("the file must hold a mapping")
    extra = set(data) - _TOP_KEYS
    if extra:
        raise ProtectedTopicsError(f"unknown top-level key: {sorted(extra)[0]}")
    if data.get("version") != _SUPPORTED_VERSION:
        raise ProtectedTopicsError(f"version must be {_SUPPORTED_VERSION}")
    raw_topics = data.get("topics")
    if not isinstance(raw_topics, list) or not raw_topics:
        raise ProtectedTopicsError("topics must be a non-empty list")

    topics: list[ProtectedTopic] = []
    ids: set[str] = set()
    for index, raw in enumerate(raw_topics):
        where = f"topics[{index}]"
        if not isinstance(raw, dict):
            raise ProtectedTopicsError(f"{where} must be a mapping")
        topic_id = raw.get("id")
        if not isinstance(topic_id, str) or not _ID.match(topic_id):
            raise ProtectedTopicsError(f"{where}: id must be a lower-case slug")
        where = f"topic {topic_id}"
        extra = set(raw) - _TOPIC_KEYS
        if extra:
            raise ProtectedTopicsError(f"{where}: unknown key {sorted(extra)[0]}")
        if topic_id in ids:
            raise ProtectedTopicsError(f"{where}: the id is used twice")
        ids.add(topic_id)
        label = raw.get("label")
        if not isinstance(label, str) or not label.strip():
            raise ProtectedTopicsError(f"{where}: label must be a non-empty string")
        topics.append(
            ProtectedTopic(
                id=topic_id,
                label=label.strip(),
                ask=_compile_list(raw.get("ask"), f"{where} ask", required=True),
                state=_compile_list(raw.get("state"), f"{where} state", required=False),
            )
        )
    return ProtectedTopics(tuple(topics))


def load_protected_topics(path: Path | None = None) -> ProtectedTopics:
    """Read and check a protected-topics file (the shipped one by default)."""
    source = path or DEFAULT_TOPICS_PATH
    try:
        data = yaml.safe_load(source.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ProtectedTopicsError(f"cannot read {source.name}: {exc}") from exc
    return build_protected_topics(data)


@lru_cache(maxsize=1)
def get_protected_topics() -> ProtectedTopics:
    """The shipped topics, loaded once."""
    return load_protected_topics()


# ── Short forms for callers ──────────────────────────────────────────────────


def question_topics(text: str | None) -> tuple[str, ...]:
    return get_protected_topics().question_topics(text)


def is_discriminatory_question(text: str | None) -> bool:
    return get_protected_topics().is_discriminatory_question(text)


def statements(text: str | None) -> tuple[Statement, ...]:
    return get_protected_topics().statements(text)
