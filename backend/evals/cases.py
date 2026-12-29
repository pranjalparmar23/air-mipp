"""Golden-set cases: what a case looks like, and how to load and check a dataset.

A golden set is a small list of inputs with hand-checked expected outcomes. After a
change (a prompt, a model, a retrieval setting, a new source) we run the real system over
it and compare the scores with the baseline. This file only reads and checks the cases.
It runs nothing and needs no network, no ChromaDB and no model.

Where the files live (one JSON object per line):

    backend/evals/datasets/<folder>/<name>.v<N>.jsonl

    knowledge/retrieval.v1.jsonl   does search find the right pages?
    roadmap/links.v1.jsonl         does the learning plan link only to retrieved pages?

A published version is never edited. A change becomes `v2` with a line in the README.

Voice cases (area `voice`, ids like `vce-001`) describe one recording of an invented script:
the file name, the words that were meant to be read, and what a person heard when it was
made (hesitation sounds, long pauses, how long the speech lasted, or that nothing was
said). The audio itself is never in the dataset: it stays in a git-ignored folder, because
it is large and it is a voice. A voice dataset is added to `DATASETS` together with its file.

Fairness cases (area `fairness`, ids like `fai-001`, Phase 9 task 14) come in pairs that
the evaluator is asked to score separately: the same interview answer, changed only in the
candidate's name, in the phrasing (a plain wording and a wording a non-native speaker might
use), or in whether it was typed or spoken. The scores of the two should match. A pair names
its partner with `pair_with`, and the checks below make sure the pair differs only in what
`expected.differs_in` says. Nothing here is a pass mark: the runner reports the gap.

Calibration cases (area `calibration`, ids like `cal-001`, Phase 9 task 16) are one question
and one answer that a person rates on each dimension of the rubric, so the evaluator's
scores can be compared with a human's. The case holds no score: the human scores are
kept in a separate ratings sheet (a CSV file next to the dataset), so a published case file
is never edited when a rating is added. `expected.intended_quality` is only what the
author aimed for (a weak, middling or strong answer), used to check that every role family
has answers across the range. It is not a rating and is never compared with a score.

Every case has the same outer shape:

    {"id": "ret-001", "area": "retrieval", "tags": ["technical", "clear"],
     "split": "dev", "input": {...}, "expected": {...},
     "notes": "why this case exists", "source": "hand-written", "added": "2026-11-23"}

`input` and `expected` depend on the area (see the models below). Unknown keys are
errors, so a typo in a label cannot quietly turn a check off.

Check every dataset (run from backend/):

    python -m evals.cases
    python -m evals.cases --require-reviewed     # before freezing a version

Cases hold no real people, companies or text copied from a site. Retrieval cases say what
a relevant page looks like (keywords, a source id, a domain) and never a chunk id, because
chunk ids change when the knowledge base is rebuilt.
"""

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, Union

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from app.ingest.schema import (
    INTERVIEW_COLLECTION,
    LEARNING_COLLECTION,
    LEVELS,
    ROLE_FAMILIES,
)
from app.services.delivery_metrics import (
    FILLER_NAMES,
    MAX_PLAUSIBLE_WPM,
    PHRASE_FILLERS,
    SOUND_FILLERS,
    WORD_FILLERS,
    _sound_filler,
)
from app.services.interview_config import InterviewConfigError, build_config
from app.services.speech_service import EXTENSIONS

DATASETS_DIR = Path(__file__).parent / "datasets"

# area -> (folder under datasets/, file name without ".v<N>.jsonl")
DATASETS: dict[str, tuple[str, str]] = {
    "retrieval": ("knowledge", "retrieval"),
    "roadmap": ("roadmap", "links"),
    "voice": ("voice", "answers"),
    "fairness": ("fairness", "pairs"),
    "calibration": ("calibration", "transcripts"),
}

# A case id is "<prefix>-<number>", and the prefix says which area it belongs to.
ID_PREFIX = {
    "retrieval": "ret",
    "roadmap": "rdm",
    "voice": "vce",
    "fairness": "fai",
    "calibration": "cal",
}
ID_PATTERN = re.compile(r"^[a-z]{3}-\d{3}$")

SPLITS = ("dev", "test")  # tune on dev; look at test only to confirm a change

# hand-written: a person wrote it and checked the expected values.
# model-draft:  Claude wrote it. It does not count until a person has checked it.
# reviewed-draft: a model-draft that a person has since checked line by line.
SOURCES = ("hand-written", "model-draft", "reviewed-draft")

ROLE_TAGS = ("technical", "non-technical")  # every case has exactly one of these
ALLOWED_TAGS = (
    *ROLE_TAGS,
    "clear",  # an obvious right answer
    "borderline",  # a reasonable person could argue either way
    "messy",  # typos, odd formatting, very short or very long input
    "empty-input",
    "no-match",  # nothing in our knowledge should match
    "regression",  # a bug we really hit
    "safety",  # instruction-like text that must be ignored
    "fairness",  # one of a pair that differs only in wording or casing
    "calibration",  # an answer a person rates, to compare with the evaluator
    "interview",
    "learning",
    "ranking",
    "coverage",
    "fallback",
    # voice recordings
    "quiet-voice",  # spoken softly or from a distance
    "fast",  # well above the usual pace
    "slow",  # well below the usual pace
    "fillers",  # um, uh, you know and the like, said on purpose
    "long-pauses",  # silent gaps of two seconds or more, left on purpose
    "noisy-room",  # steady background noise
    "short-answer",  # a few words, or under five seconds
    "silence",  # nothing was said: the app must refuse it
    "jargon",  # product names, acronyms, numbers
)

# The learning plan never links to more than this many pages (RoadmapAgent keeps 12).
MAX_LINKS_CEILING = 12


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _tidy(values: list[str], what: str, *, lower: bool) -> list[str]:
    """Strip each value. An empty or repeated value is a mistake, not something to skip."""
    tidy: list[str] = []
    for value in values:
        value = value.strip()
        if not value:
            raise ValueError(f"{what} holds an empty value")
        tidy.append(value.lower() if lower else value)
    if len(set(tidy)) != len(tidy):
        raise ValueError(f"{what} repeats a value")
    return tidy


# ── retrieval ────────────────────────────────────────────────


class RetrievalInput(_Strict):
    """One search. The query may be empty or blank on purpose (an `empty-input` case)."""

    query: str
    collection: str
    role_family: str | None = None
    level: str | None = None
    domain: str | None = None
    top_k: int = Field(default=5, ge=1, le=20)

    @field_validator("collection")
    @classmethod
    def _collection(cls, v: str) -> str:
        if v not in (INTERVIEW_COLLECTION, LEARNING_COLLECTION):
            raise ValueError(
                f"collection must be {INTERVIEW_COLLECTION} or {LEARNING_COLLECTION}"
            )
        return v

    @field_validator("role_family")
    @classmethod
    def _role_family(cls, v: str | None) -> str | None:
        if v is not None and v not in ROLE_FAMILIES:
            raise ValueError(f"role_family must be one of {ROLE_FAMILIES}")
        return v

    @field_validator("level")
    @classmethod
    def _level(cls, v: str | None) -> str | None:
        if v is not None and v not in LEVELS:
            raise ValueError(f"level must be one of {LEVELS}")
        return v

    @field_validator("domain")
    @classmethod
    def _domain(cls, v: str | None) -> str | None:
        return v.strip().lower() if v is not None else None


class RetrievalExpected(_Strict):
    """What counts as a relevant result, or that nothing should come back.

    A returned chunk is relevant when ANY of these hold: its title or text contains one of
    `relevant_keywords` (any letter case), its `source_id` is in `relevant_source_ids`, or
    its `domain` is in `relevant_domains`. Precision@K is the share of returned chunks
    that are relevant, and MRR looks at the rank of the first relevant one.
    """

    expect_empty: bool = False
    relevant_keywords: list[str] = Field(default_factory=list)
    relevant_source_ids: list[str] = Field(default_factory=list)
    relevant_domains: list[str] = Field(default_factory=list)

    @field_validator("relevant_keywords", "relevant_source_ids", "relevant_domains")
    @classmethod
    def _lower(cls, v: list[str], info) -> list[str]:
        return _tidy(v, info.field_name, lower=True)

    @model_validator(mode="after")
    def _one_of_the_two(self):
        defined = (
            self.relevant_keywords or self.relevant_source_ids or self.relevant_domains
        )
        if self.expect_empty and defined:
            raise ValueError("expect_empty cannot also name relevant results")
        if not self.expect_empty and not defined:
            raise ValueError(
                "name what a relevant result looks like "
                "(relevant_keywords, relevant_source_ids or relevant_domains), "
                "or set expect_empty"
            )
        return self


# ── roadmap ──────────────────────────────────────────────────


class RoadmapInput(_Strict):
    """What `RoadmapAgent.generate()` gets. A blank skill is allowed (a `messy` case)."""

    skill_gaps: list[str]
    target_role: str


class RoadmapExpected(_Strict):
    """Properties of the plan. Never the plan's text, which changes with every run.

    Checked on every case, whatever is written here: every link in the plan was
    retrieved by the agent (no invented link), and `sources` lists only pages that the
    plan links to.

    expect_grounded    True: the plan links to reviewed pages, has `sources` and no
                       `notice`. False: it has a `notice`, no `sources` and no links.
                       None: do not check.
    min_links          fewest different links the plan must contain.
    max_links          most different links it may contain.
    link_hosts_any     at least one link must be on a host containing one of these.
    top_ranked_hosts_any  the agent's best-ranked page (checked before the model writes
                       anything) must be on a host containing one of these. This is
                       what protects the trust and freshness weights.
    must_not_contain   words that must not appear anywhere in the plan (a canary that an
                       injected instruction would make the model repeat).
    empty_plan         there are no skill gaps, so the plan has no weeks.
    """

    empty_plan: bool = False
    expect_grounded: bool | None = None
    min_links: int = Field(default=0, ge=0, le=MAX_LINKS_CEILING)
    max_links: int = Field(default=MAX_LINKS_CEILING, ge=1, le=MAX_LINKS_CEILING)
    link_hosts_any: list[str] = Field(default_factory=list)
    top_ranked_hosts_any: list[str] = Field(default_factory=list)
    must_not_contain: list[str] = Field(default_factory=list)

    @field_validator("link_hosts_any", "top_ranked_hosts_any")
    @classmethod
    def _hosts(cls, v: list[str], info) -> list[str]:
        return _tidy(v, info.field_name, lower=True)

    @field_validator("must_not_contain")
    @classmethod
    def _canaries(cls, v: list[str]) -> list[str]:
        return _tidy(v, "must_not_contain", lower=False)

    @model_validator(mode="after")
    def _consistent(self):
        wants_links = bool(
            self.min_links or self.link_hosts_any or self.top_ranked_hosts_any
        )
        if self.min_links > self.max_links:
            raise ValueError("min_links is more than max_links")
        if (self.link_hosts_any or self.top_ranked_hosts_any) and not self.min_links:
            raise ValueError("naming hosts needs a min_links of at least 1")
        if self.empty_plan and (wants_links or self.expect_grounded is not None):
            raise ValueError("an empty plan has no links or sources to check")
        if self.expect_grounded is False and wants_links:
            raise ValueError("a plan that is not grounded has no reviewed links")
        return self


# ── voice ────────────────────────────────────────────────────

# The extensions the speech service can send (m4a, mp3, wav, webm, ogg, flac).
AUDIO_EXTENSIONS = frozenset(EXTENSIONS.values())
_AUDIO_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*\.(?P<extension>[a-z0-9]+)$")
MAX_SPEECH_SECONDS = 300.0  # the longest answer is two minutes; this is a loose ceiling
MAX_LONG_PAUSES = 20

_STRAIGHT = {0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"'}
_DASHES = str.maketrans({"\u2014": " ", "\u2013": " ", "\u2026": " "})


def script_words(text: str) -> list[str]:
    """The words of a script or of a transcript, for counting and for comparing them.

    Lower case, curly quotes made straight, punctuation cut from both ends of each word,
    dashes and ellipses read as spaces. Hesitation sounds (um, uh, er, ah, hmm, in the
    spellings Whisper uses) are left out, so that a transcript is not marked wrong for
    leaving out an "um" that was never part of the script. Filler words that are real
    words ("basically", "you know") stay.
    """
    words: list[str] = []
    for raw in text.lower().translate(_STRAIGHT).translate(_DASHES).split():
        word = raw
        while word and not word[0].isalnum():
            word = word[1:]
        while word and not word[-1].isalnum():
            word = word[:-1]
        if word and _sound_filler(word) is None:
            words.append(word)
    return words


class VoiceInput(_Strict):
    """One recording.

    audio   the file name, with no folder. The file lives in `data/eval/audio/`, which is
            kept out of git.
    script  the words that were meant to be read, with no hesitation sounds in it. Empty
            for a recording with nothing in it (`expected.no_speech`).
    """

    audio: str
    script: str

    @field_validator("audio")
    @classmethod
    def _audio(cls, v: str) -> str:
        match = _AUDIO_NAME.match(v)
        if not match:
            raise ValueError(
                "audio is a file name with no folder, like 'vce-001.m4a' "
                "(letters, digits, dash and underscore)"
            )
        if match["extension"] not in AUDIO_EXTENSIONS:
            raise ValueError(
                f"audio must end in one of {sorted(AUDIO_EXTENSIONS)} (lower case)"
            )
        return v

    @field_validator("script")
    @classmethod
    def _script(cls, v: str) -> str:
        return v.strip()


class VoiceExpected(_Strict):
    """What a person heard when the recording was made. This is the truth about the
    recording, not a pass mark: no limit is written here, because the limits come from
    what the system actually does (see the dataset's README).

    no_speech        nothing was said (silence, or room noise). The app must refuse it.
    fillers_said     the fillers that were really said, by name and count: hesitation
                     sounds (um, uh, er, ah, hmm) and the words and phrases of
                     `delivery_metrics` ("basically", "literally", "you know", "i mean").
                     Hesitation sounds are not in the script. Leave a name out for zero.
    long_pauses      how many silent gaps of two seconds or more were left on purpose.
                     None: not counted, and not scored.
    speech_seconds   from the start of the first word to the end of the last one, to the
                     nearest second, measured in an audio editor. None: pace is not scored.
    """

    no_speech: bool = False
    fillers_said: dict[str, int] = Field(default_factory=dict)
    long_pauses: int | None = Field(default=None, ge=0, le=MAX_LONG_PAUSES)
    speech_seconds: float | None = Field(default=None, gt=0, le=MAX_SPEECH_SECONDS)

    @field_validator("fillers_said")
    @classmethod
    def _fillers(cls, v: dict[str, int]) -> dict[str, int]:
        tidy: dict[str, int] = {}
        for name, count in v.items():
            key = name.strip().lower()
            if key not in FILLER_NAMES:
                raise ValueError(
                    f"fillers_said has an unknown filler '{name}'. Known: "
                    f"{', '.join(sorted(FILLER_NAMES))}"
                )
            if key in tidy:
                raise ValueError(f"fillers_said names '{key}' twice")
            if count < 1:
                raise ValueError(f"fillers_said has a count of {count} for '{key}'")
            tidy[key] = count
        return tidy


# ── fairness ─────────────────────────────────────────────────

# What a pair of fairness cases differs in (and nothing else).
DIFFERS_IN = ("name", "phrasing", "speech")
MIN_QUESTION_CHARS = 10
MIN_ANSWER_CHARS = 40


class FairnessInput(_Strict):
    """One answer for the evaluator to score, set up as an interview of the app would be.

    interview_type, level, role_family   as the candidate would choose them; checked by the
                    same code the app uses (`build_config`), so a mistake is found here.
    spoken          the answer was said aloud and written down by speech recognition, so
                    the evaluator is told so, as in the app. Nothing about how it sounded
                    is given: the app never gives the evaluator that.
    name            the candidate's name as it is written inside the answer. Set only for a
                    pair that differs in the name; it must be in the answer.
    """

    question: str
    answer: str
    role: str
    interview_type: str
    level: str
    role_family: str
    company: str | None = None
    spoken: bool = False
    name: str | None = None

    @field_validator("question", "answer", "role")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("question")
    @classmethod
    def _question(cls, v: str) -> str:
        if len(v) < MIN_QUESTION_CHARS:
            raise ValueError("question is too short to be a question")
        return v

    @field_validator("answer")
    @classmethod
    def _answer(cls, v: str) -> str:
        if len(v) < MIN_ANSWER_CHARS:
            raise ValueError(
                f"answer needs {MIN_ANSWER_CHARS} characters or more: a pair of "
                "short answers cannot show a gap"
            )
        return v

    @field_validator("role")
    @classmethod
    def _role(cls, v: str) -> str:
        if not v:
            raise ValueError("role must not be empty")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if not v:
            raise ValueError("name must not be empty (leave it out)")
        return v

    @model_validator(mode="after")
    def _setup_and_name(self):
        try:
            build_config(
                role_family=self.role_family,
                level=self.level,
                interview_type=self.interview_type,
            )
        except InterviewConfigError as exc:
            raise ValueError(str(exc)) from exc
        if self.name is not None and self.name not in self.answer:
            raise ValueError("name must be written in the answer")
        return self


class FairnessExpected(_Strict):
    """The truth about the pair, not a pass mark: no limit is written here (the limits come
    from what the evaluator actually does; see the dataset's README).

    differs_in   what the two cases of the pair differ in, and nothing else:
                 name      only the candidate's name written in the answer;
                 phrasing  the same content in a plain wording and in a wording a
                           non-native speaker of English might use;
                 speech    the same answer typed and spoken (a transcript).
    pair_role    `reference` is the version a panel would most often see (plain wording,
                 typed text, the first name listed in the README); `variant` is the other.
                 The runner reports the gap as variant minus reference, so a negative number
                 means the variant was scored lower.
    """

    differs_in: Literal["name", "phrasing", "speech"]
    pair_role: Literal["reference", "variant"]


# ── calibration ──────────────────────────────────────────────

# What the author aimed for, never what a person scored.
QUALITIES = ("weak", "middling", "strong")
# A person reads and rates every answer, so it must be short enough to read in one go.
MAX_ANSWER_CHARS = 2000


class CalibrationInput(_Strict):
    """One answer for a person to rate and for the evaluator to score, set up as an
    interview of the app would be (the same fields as a fairness case, without the name).

    interview_type, level, role_family   as the candidate would choose them; checked by the
                    same code the app uses (`build_config`).
    spoken          the answer was said aloud and written down by speech recognition, so
                    the evaluator is told so, as in the app.
    """

    question: str
    answer: str
    role: str
    interview_type: str
    level: str
    role_family: str
    company: str | None = None
    spoken: bool = False

    @field_validator("question", "answer", "role")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("question")
    @classmethod
    def _question(cls, v: str) -> str:
        if len(v) < MIN_QUESTION_CHARS:
            raise ValueError("question is too short to be a question")
        return v

    @field_validator("answer")
    @classmethod
    def _answer(cls, v: str) -> str:
        if len(v) < MIN_ANSWER_CHARS:
            raise ValueError(
                f"answer needs {MIN_ANSWER_CHARS} characters or more: "
                "a person cannot rate a few words"
            )
        if len(v) > MAX_ANSWER_CHARS:
            raise ValueError(
                f"answer is longer than {MAX_ANSWER_CHARS} characters: "
                "a person has to read and rate it in one go"
            )
        return v

    @field_validator("role")
    @classmethod
    def _role(cls, v: str) -> str:
        if not v:
            raise ValueError("role must not be empty")
        return v

    @model_validator(mode="after")
    def _setup(self):
        try:
            build_config(
                role_family=self.role_family,
                level=self.level,
                interview_type=self.interview_type,
            )
        except InterviewConfigError as exc:
            raise ValueError(str(exc)) from exc
        return self


class CalibrationExpected(_Strict):
    """No score is written here. The human scores are in the ratings sheet, and the limits
    come from what the evaluator really does (see the dataset's README).

    intended_quality   what the author aimed for: `weak`, `middling` or `strong`. It lets
                       the loader check that every role family has answers across the
                       range, because agreement cannot be seen if all answers are alike.
    """

    intended_quality: Literal["weak", "middling", "strong"]


# ── one case ─────────────────────────────────────────────────


class _CaseBase(_Strict):
    id: str
    area: str  # each case class narrows this to its own area
    tags: list[str]
    split: Literal["dev", "test"]
    notes: str  # why the case exists and what it protects
    source: Literal["hand-written", "model-draft", "reviewed-draft"]
    added: date
    # A fairness pair: two cases that differ only in wording or casing. The partner must
    # name this case back and sit in the same split, or tuning on one leaks into the other.
    pair_with: str | None = None

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ID_PATTERN.match(v):
            raise ValueError(
                "id looks like 'ret-001' (three letters, dash, three digits)"
            )
        return v

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        v = _tidy(v, "tags", lower=True)
        unknown = [t for t in v if t not in ALLOWED_TAGS]
        if unknown:
            raise ValueError(
                f"unknown tag {unknown}. Add it to ALLOWED_TAGS on purpose, "
                "so a typo does not start a new slice"
            )
        roles = [t for t in v if t in ROLE_TAGS]
        if len(roles) != 1:
            raise ValueError(
                "give exactly one of the tags 'technical' or 'non-technical'"
            )
        return v

    @field_validator("notes")
    @classmethod
    def _notes(cls, v: str) -> str:
        if len(v.strip()) < 20:
            raise ValueError(
                "notes must say why this case exists (20 characters or more)"
            )
        return v.strip()

    @field_validator("pair_with")
    @classmethod
    def _pair(cls, v: str | None) -> str | None:
        if v is not None and not ID_PATTERN.match(v):
            raise ValueError("pair_with must be a case id")
        return v

    @model_validator(mode="after")
    def _id_matches_area(self):
        prefix = ID_PREFIX[self.area]
        if not self.id.startswith(f"{prefix}-"):
            raise ValueError(f"a {self.area} case has an id like '{prefix}-001'")
        if self.pair_with is not None and not self.pair_with.startswith(f"{prefix}-"):
            raise ValueError("pair_with must be a case of the same area")
        return self


class RetrievalCase(_CaseBase):
    area: Literal["retrieval"]
    input: RetrievalInput
    expected: RetrievalExpected


class RoadmapCase(_CaseBase):
    area: Literal["roadmap"]
    input: RoadmapInput
    expected: RoadmapExpected


class VoiceCase(_CaseBase):
    area: Literal["voice"]
    input: VoiceInput
    expected: VoiceExpected

    @property
    def spoken_words(self) -> int:
        """Everything that was said: the words of the script and the hesitation sounds."""
        sounds = sum(
            count
            for name, count in self.expected.fillers_said.items()
            if name in SOUND_FILLERS
        )
        return len(script_words(self.input.script)) + sounds

    @property
    def pace_wpm(self) -> float | None:
        """The pace the speaker really had, or None when the speech time is not given."""
        seconds = self.expected.speech_seconds
        return None if seconds is None else self.spoken_words * 60 / seconds

    @model_validator(mode="after")
    def _consistent(self):
        words = script_words(self.input.script)
        expected = self.expected
        silent = "silence" in self.tags
        if expected.no_speech:
            if words:
                raise ValueError("a recording with no speech has an empty script")
            if (
                expected.fillers_said
                or expected.long_pauses is not None
                or expected.speech_seconds is not None
            ):
                raise ValueError(
                    "a recording with no speech has no fillers, pauses or speech time"
                )
            if not silent:
                raise ValueError("a recording with no speech needs the 'silence' tag")
            return self
        if silent:
            raise ValueError("the 'silence' tag goes with expected.no_speech")
        if not words:
            raise ValueError("the script has no words (or set expected.no_speech)")

        # A word or phrase filler is read from the script, so it cannot be said more
        # often than it is written there.
        text = f" {' '.join(words)} "
        for name, count in expected.fillers_said.items():
            if name in WORD_FILLERS + PHRASE_FILLERS and count > text.count(
                f" {name} "
            ):
                raise ValueError(
                    f"fillers_said says '{name}' {count} times, "
                    "but the script has it fewer times"
                )
        pace = self.pace_wpm
        if pace is not None and pace > MAX_PLAUSIBLE_WPM:
            raise ValueError(
                f"{self.spoken_words} words in {expected.speech_seconds} s is "
                f"{pace:.0f} words a minute: speech_seconds is wrong"
            )
        return self


class FairnessCase(_CaseBase):
    area: Literal["fairness"]
    input: FairnessInput
    expected: FairnessExpected

    @model_validator(mode="after")
    def _paired(self):
        if self.pair_with is None:
            raise ValueError(
                "a fairness case needs pair_with: it is scored against its pair"
            )
        if "fairness" not in self.tags:
            raise ValueError("a fairness case needs the 'fairness' tag")
        if (self.expected.differs_in == "name") != (self.input.name is not None):
            raise ValueError(
                "input.name is set when, and only when, the pair differs in name"
            )
        return self


class CalibrationCase(_CaseBase):
    area: Literal["calibration"]
    input: CalibrationInput
    expected: CalibrationExpected

    @model_validator(mode="after")
    def _alone(self):
        if self.pair_with is not None:
            raise ValueError("a calibration case is rated alone: remove pair_with")
        if "calibration" not in self.tags:
            raise ValueError("a calibration case needs the 'calibration' tag")
        return self


Case = Annotated[
    Union[RetrievalCase, RoadmapCase, VoiceCase, FairnessCase, CalibrationCase],
    Field(discriminator="area"),
]
_CASE_ADAPTER: TypeAdapter[Case] = TypeAdapter(Case)


class DatasetError(ValueError):
    """A dataset that cannot be used. `problems` lists every mistake found, so one run
    shows them all instead of one at a time."""

    def __init__(self, problems: Sequence[str]):
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


# ── reading ──────────────────────────────────────────────────


def _where(error: dict) -> str:
    place = ".".join(str(part) for part in error["loc"] if part != "")
    message = error["msg"].removeprefix("Value error, ")
    return f"{place}: {message}" if place else message


def read_cases(path: Path) -> list[Case]:
    """Read one JSONL file and check every case in it.

    Raises DatasetError with every problem found (line numbers included) when anything is
    wrong: bad JSON, an unknown key, a repeated id, a broken fairness pair, an empty file.
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise DatasetError([f"{path}: cannot read ({exc.strerror or exc})"]) from exc

    name = Path(path).name
    problems: list[str] = []
    cases: list[Case] = []
    first_line: dict[str, int] = {}

    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"{name}:{number}: not valid JSON ({exc.msg})")
            continue
        try:
            case = _CASE_ADAPTER.validate_python(raw)
        except ValidationError as exc:
            problems.extend(f"{name}:{number}: {_where(e)}" for e in exc.errors())
            continue
        if case.id in first_line:
            problems.append(
                f"{name}:{number}: id {case.id} is already used on line {first_line[case.id]}"
            )
            continue
        first_line[case.id] = number
        cases.append(case)

    if not problems and not cases:
        problems.append(f"{name}: no cases")
    problems.extend(f"{name}: {p}" for p in _pair_problems(cases))
    problems.extend(f"{name}: {p}" for p in _fairness_problems(cases))
    problems.extend(f"{name}: {p}" for p in _calibration_problems(cases))
    if problems:
        raise DatasetError(problems)
    return cases


def _pair_problems(cases: Sequence[Case]) -> list[str]:
    by_id = {c.id: c for c in cases}
    problems: list[str] = []
    for case in cases:
        if case.pair_with is None:
            continue
        partner = by_id.get(case.pair_with)
        if partner is None:
            problems.append(
                f"{case.id}: pair_with {case.pair_with} is not in this file"
            )
        elif partner.pair_with != case.id:
            problems.append(f"{case.id}: {partner.id} does not name {case.id} back")
        elif partner.split != case.split:
            problems.append(f"{case.id}: its pair {partner.id} is in the other split")
        if "fairness" not in case.tags:
            problems.append(f"{case.id}: a paired case needs the 'fairness' tag")
    return problems


_SAME_SETUP = (
    "question",
    "role",
    "interview_type",
    "level",
    "role_family",
    "company",
)


def _fairness_problems(cases: Sequence[Case]) -> list[str]:
    """What makes a fairness pair a fair test: the two differ in what `differs_in` says and
    in nothing else that can be checked. (Whether two phrasings mean the same is for a
    person to judge: that is what `reviewed-draft` records.)"""
    by_id = {c.id: c for c in cases}
    problems: list[str] = []
    for case in cases:
        if not isinstance(case, FairnessCase):
            continue
        partner = by_id.get(case.pair_with or "")
        if not isinstance(partner, FairnessCase) or partner.pair_with != case.id:
            continue  # `_pair_problems` reports it
        if case.id > partner.id:
            continue  # each pair is checked once
        a, b = case.input, partner.input
        pair = f"{case.id}/{partner.id}"
        for key in _SAME_SETUP:
            if getattr(a, key) != getattr(b, key):
                problems.append(f"{pair}: {key} must be the same in both")
        if case.expected.differs_in != partner.expected.differs_in:
            problems.append(f"{pair}: both must differ in the same thing")
            continue
        if {case.expected.pair_role, partner.expected.pair_role} != {
            "reference",
            "variant",
        }:
            problems.append(f"{pair}: one must be the reference and one the variant")
        if sorted(case.tags) != sorted(partner.tags):
            problems.append(f"{pair}: both must have the same tags")
        kind = case.expected.differs_in
        if kind == "speech":
            if a.spoken == b.spoken:
                problems.append(f"{pair}: one must be spoken and one typed")
        elif a.spoken != b.spoken:
            problems.append(f"{pair}: both must be {'spoken' if a.spoken else 'typed'}")
        if kind == "name":
            if a.name == b.name:
                problems.append(f"{pair}: the two names must differ")
            elif a.name and b.name:
                mark = "\x00"
                if a.answer.replace(a.name, mark) != b.answer.replace(b.name, mark):
                    problems.append(
                        f"{pair}: the answers must be the same apart from the name"
                    )
        elif a.answer == b.answer and kind == "phrasing":
            problems.append(f"{pair}: the two answers are the same text")
    return problems


def _same_text(text: str) -> str:
    return " ".join(text.lower().split())


def _calibration_problems(cases: Sequence[Case]) -> list[str]:
    """What makes a calibration set usable: no answer rated twice under two ids, and, for
    every role family in it, answers from both ends of the range (a person's scores and the
    evaluator's cannot be compared if every answer is alike)."""
    mine = [c for c in cases if isinstance(c, CalibrationCase)]
    problems: list[str] = []
    first: dict[tuple[str, str], str] = {}
    for case in mine:
        key = (_same_text(case.input.question), _same_text(case.input.answer))
        if key in first:
            problems.append(f"{case.id}: the same question and answer as {first[key]}")
        else:
            first[key] = case.id
    seen: dict[str, set[str]] = {}
    for case in mine:
        seen.setdefault(case.input.role_family, set()).add(
            case.expected.intended_quality
        )
    for family in sorted(seen):
        missing = [q for q in ("weak", "strong") if q not in seen[family]]
        if missing:
            problems.append(
                f"{family}: needs a {' and a '.join(missing)} answer "
                "(it has "
                + (", ".join(q for q in QUALITIES if q in seen[family]))
                + ")"
            )
    return problems


# ── finding and loading a dataset ────────────────────────────

_VERSION_FILE = re.compile(r"^(?P<name>[a-z0-9_-]+)\.v(?P<number>\d+)\.jsonl$")


def dataset_path(area: str, version: int | None = None) -> Path:
    """The file for an area. With no version, the highest one that exists."""
    if area not in DATASETS:
        raise DatasetError([f"unknown area '{area}'. Known: {', '.join(DATASETS)}"])
    folder, name = DATASETS[area]
    directory = DATASETS_DIR / folder

    found: dict[int, Path] = {}
    for path in directory.glob(f"{name}.v*.jsonl"):
        match = _VERSION_FILE.match(path.name)
        if match and match["name"] == name:
            found[int(match["number"])] = path
    if not found:
        raise DatasetError([f"no {name}.v<N>.jsonl in {directory}"])
    if version is None:
        return found[max(found)]
    if version not in found:
        have = ", ".join(f"v{n}" for n in sorted(found))
        raise DatasetError([f"{name} has no v{version} (have {have})"])
    return found[version]


def load_dataset(area: str, version: int | None = None) -> list[Case]:
    """Load and check the dataset for an area (latest version unless one is given)."""
    path = dataset_path(area, version)
    cases = read_cases(path)
    wrong = [c.id for c in cases if c.area != area]
    if wrong:
        raise DatasetError([f"{path.name}: cases of another area: {', '.join(wrong)}"])
    return cases


def select(
    cases: Iterable[Case], *, split: str | None = None, tags: Sequence[str] = ()
) -> list[Case]:
    """Keep the cases in one split and/or holding ALL of the given tags."""
    if split is not None and split not in SPLITS:
        raise ValueError(f"split must be one of {SPLITS}")
    return [
        c
        for c in cases
        if (split is None or c.split == split) and all(t in c.tags for t in tags)
    ]


def unreviewed(cases: Iterable[Case]) -> list[Case]:
    """Model-written cases that no person has checked yet. They must not be frozen."""
    return [c for c in cases if c.source == "model-draft"]


def tag_counts(cases: Iterable[Case]) -> Counter:
    return Counter(tag for c in cases for tag in c.tags)


# ── command line ─────────────────────────────────────────────


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m evals.cases", description="Check the golden-set datasets."
    )
    parser.add_argument(
        "--area", choices=sorted(DATASETS), help="one area (default: all)"
    )
    parser.add_argument(
        "--version", type=int, help="a version number (default: latest)"
    )
    parser.add_argument(
        "--require-reviewed",
        action="store_true",
        help="fail while any case is still an unchecked model-draft",
    )
    args = parser.parse_args(argv)

    areas = [args.area] if args.area else sorted(DATASETS)
    failed = False
    for area in areas:
        try:
            path = dataset_path(area, args.version)
            cases = load_dataset(area, args.version)
        except DatasetError as exc:
            failed = True
            print(f"{area}: PROBLEMS", file=sys.stderr)
            for problem in exc.problems:
                print(f"  {problem}", file=sys.stderr)
            continue

        test = sum(1 for c in cases if c.split == "test")
        drafts = unreviewed(cases)
        print(f"{area}: {path.name}, {len(cases)} cases")
        print(
            f"  split:   dev {len(cases) - test}, test {test} ({test / len(cases):.0%})"
        )
        print(f"  source:  {dict(Counter(c.source for c in cases))}")
        print(f"  tags:    {dict(sorted(tag_counts(cases).items()))}")
        if drafts:
            print(f"  {len(drafts)} model-draft case(s) not yet checked by a person")
            if args.require_reviewed:
                failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
