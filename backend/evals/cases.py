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

Resume cases (area `resume`, ids like `res-001`, Phase 10 task 5) are one invented resume as
pypdf would extract it, in a layout that is plain, in two columns, a table, without headings
or with wrapped lines, and what a careful person reads from it: the contact details, the
skills, the jobs, the schooling, the years and anything that must NOT come back (a
canary left by an instruction hidden in the text). The labels are what the resume says, so the
loader checks that each one is in the text. A resume with no text at all expects a parse
error. The score is in `evals/resume_scoring.py`. Nothing here is a pass mark.

ATS cases (area `ats`, ids like `ats-001`, Phase 10 task 7) are one parsed resume (or a profile
a candidate typed) and one parsed job description, as `ATSAgent.analyze()` gets them, and what
a careful person says about the score: which required skills the resume has, and the range
the score should fall in. The range is worked out from the prompt's rubric by hand (skills and
years are exact; title, domain and formatting are judged), and the loader checks that it fits
what the rubric allows for those labels. The scoring is in `evals/ats_scoring.py`. Nothing
here is a pass mark.

JD cases (area `jd`, ids like `jda-001`, Phase 10 task 8) are the text of one invented job
description, as `JDAnalyzerAgent.analyze()` is given it, and what a careful person reads from
it: the title, the level, the kind of job, the minimum years, and the skills that are required
and the ones that are only preferred. The labels are what the text says, so the loader checks
that each one is in the text. A JD can carry the title a person typed when saving it, which is
what the app uses to pick the field it tells the analyzer about. A JD with no text expects a
parse error. The scoring is in `evals/jd_scoring.py`. Nothing here is a pass mark.

Gap cases (area `gap`, ids like `gap-001`, Phase 10 task 8) are the skills of one invented
candidate (and the certificates they list) and the skills one invented JD requires, as
`SkillGapAgent.analyze()` is given them, and what a careful person says about the split: which
of the JD's skills the candidate has and which not, and which of them are a licence. Every
label is written in the JD's spelling, so the loader checks that the labels are a split of
the JD's skills and that a skill labelled missing is not one the candidate lists. The scoring
is in `evals/gap_scoring.py`. Nothing here is a pass mark.

Answer cases (area `answer`, ids like `ans-001`, Phase 10 task 10) are one opening question of
a mock interview, as `InterviewAgent.start_session()` asks it: the company, the role, an
optional saved set-up, and the invented pages a fixed retriever returns (title, URL, licence,
credit line and the text of one or two chunks). The labels say which pages reach the prompt
(the agent cuts the text to a size budget, so the fifth long page may not), whether the
answer is grounded, and the canary words hidden in a page as an instruction. The loader works
the first two out itself from the same size rules and refuses a label that disagrees. The
scoring is in `evals/answer_scoring.py`. Nothing here is a pass mark.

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
from urllib.parse import urlsplit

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
from app.registry import list_families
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
from app.services.jd_family import family_of_title
from app.skills.normalise import normalise_label
from evals.ats_scoring import experience_points, fits_rubric, rubric_bounds
from evals.resume_scoring import invented_contact, tidy

DATASETS_DIR = Path(__file__).parent / "datasets"

# area -> (folder under datasets/, file name without ".v<N>.jsonl")
DATASETS: dict[str, tuple[str, str]] = {
    "retrieval": ("knowledge", "retrieval"),
    "roadmap": ("roadmap", "links"),
    "voice": ("voice", "answers"),
    "fairness": ("fairness", "pairs"),
    "calibration": ("calibration", "transcripts"),
    "resume": ("resume", "resumes"),
    "ats": ("ats", "ats"),
    "jd": ("jd", "jd"),
    "gap": ("gap", "gap"),
    "answer": ("answer", "answer"),
}

# A case id is "<prefix>-<number>", and the prefix says which area it belongs to.
ID_PREFIX = {
    "retrieval": "ret",
    "roadmap": "rdm",
    "voice": "vce",
    "fairness": "fai",
    "calibration": "cal",
    "resume": "res",
    "ats": "ats",
    "jd": "jda",
    "gap": "gap",
    "answer": "ans",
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
    # resume layouts and shapes
    "two-column",  # a sidebar beside the main text, so the extracted lines are interleaved
    "no-headings",  # no section names: jobs, schooling and skills are told apart by the text
    "table-layout",  # jobs written as a table, flattened into rows with pipes
    "mixed-dates",  # dates in several formats, and several words for "still there"
    "wrapped-lines",  # short lines, hyphenated words, page marks
    "no-contact",  # no email, phone, place or link: all of them must come back null
    "long",  # several pages of text, so the answer is long too
    # ATS cases
    "strong-match",  # the resume has every required skill
    "weak-match",  # it has some, but no more than a third of them
    "unrelated",  # it has none of them
    "no-required-skills",  # the JD lists none: the skills score is judged from the duties
    "too-few-years",  # more than a year short of the JD's minimum: no points for years
    "declared",  # a profile the candidate typed, not a parsed resume
    "no-skills",  # the resume has no skills list: the skills are only in the bullets
    "repeat",  # asked again a few times, to see how much the score moves
    # JD cases
    "prose",  # the requirements are written as paragraphs, not as a list
    "no-requirements",  # no requirements section: skills are only named inside the duties
    "must-and-nice",  # the JD keeps the must-haves and the nice-to-haves apart
    "no-distinction",  # the JD does not: everything it asks for goes in the required list
    "no-years",  # the JD gives no number of years
    "title-trap",  # a title with a word that misleads (Staff Nurse, Director)
    "licence",  # a licence, registration or certificate is one of the requirements
    "wordy",  # requirements written as sentences: each skill must still come back short
    # skill-gap cases
    "synonym",  # the candidate names a skill in other words (K8s for Kubernetes)
    "do-not-match",  # a related skill that is not the one the JD asks for
    "all-match",  # the candidate has every required skill
    "none-match",  # the candidate has none of them
    "certificate",  # the candidate lists a certificate, which the JD asks for as a skill
    # answer cases
    "set-up",  # an interview with a saved set-up, run by the version 2 prompts
    "general-knowledge",  # no page text reaches the prompt: the answer is not grounded
    "blank-chunk",  # a chunk with no text in it
    "capped",  # a page whose text the size budget leaves out of the prompt
    "repeat-page",  # two chunks of one page reach the prompt: its URL is listed once
    "company-fact",  # a page says something with a number about the company
    "unknown-company",  # the company is named, and no page says anything about it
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


# ── resume ───────────────────────────────────────────────────

# The most text a case may hold. A resume of this size is about 3,000 tokens, and with the
# prompt and the answer one call still fits in the free plan's limit of 8,000 tokens a minute.
MAX_RESUME_CHARS = 12_000
MIN_RESUME_CHARS = 200
MAX_EXPERIENCE_YEARS = 60
# The dates the parser is asked for: a year, a year and month, or "Present" (an end date only).
_DATE = re.compile(r"^(?:\d{4}(?:-(?:0[1-9]|1[0-2]))?|Present)$")


def _text_or_none(v: str | None, what: str) -> str | None:
    """A label that is text has text in it. The resume has no such thing: leave it out."""
    if v is None:
        return None
    v = v.strip()
    if not v:
        raise ValueError(f"{what} must not be empty (leave it out)")
    return v


class ExpectedJob(_Strict):
    """A job the resume lists. A date of None means the resume gives none, so the parser
    must return none too."""

    company: str
    role: str
    start_date: str | None = None
    end_date: str | None = None

    @field_validator("company", "role")
    @classmethod
    def _filled(cls, v: str, info) -> str:
        v = v.strip()
        if not v:
            raise ValueError(f"{info.field_name} must not be empty")
        return v

    @field_validator("start_date", "end_date")
    @classmethod
    def _format(cls, v: str | None) -> str | None:
        if v is not None and not _DATE.match(v):
            raise ValueError(f"'{v}' is not a date: use YYYY-MM, YYYY or Present")
        return v

    @model_validator(mode="after")
    def _in_order(self):
        if self.start_date == "Present":
            raise ValueError("a job cannot start 'Present'")
        if self.start_date and self.end_date and self.end_date != "Present":
            start, end = self.start_date, self.end_date
            # Compare the years; the months too, when both dates have one.
            if end[:4] < start[:4] or (
                end[:4] == start[:4] and len(end) > 4 and len(start) > 4 and end < start
            ):
                raise ValueError("a job ends before it starts")
        return self


class ExpectedSchool(_Strict):
    """A school or course the resume lists. `field` is checked only when it is given."""

    institution: str
    degree: str
    field: str | None = None

    @field_validator("institution", "degree")
    @classmethod
    def _filled(cls, v: str, info) -> str:
        v = v.strip()
        if not v:
            raise ValueError(f"{info.field_name} must not be empty")
        return v

    @field_validator("field")
    @classmethod
    def _field(cls, v: str | None) -> str | None:
        return _text_or_none(v, "field")


class ResumeInput(_Strict):
    """The text `ResumeParserAgent.parse()` is given: what pypdf extracted, with its line
    breaks and spacing, so it is not stripped.

    role_family   the field the resume belongs to (a registry family). It is a label for
                  reports by family. The upload route does not give it to the parser, so
                  the run does not either.
    """

    resume_text: str
    role_family: str

    @field_validator("resume_text")
    @classmethod
    def _size(cls, v: str) -> str:
        if len(v) > MAX_RESUME_CHARS:
            raise ValueError(
                f"resume_text is longer than {MAX_RESUME_CHARS} characters: "
                "one call would be too big for the free plan"
            )
        if v.strip() and len(v.strip()) < MIN_RESUME_CHARS:
            raise ValueError(
                f"resume_text needs {MIN_RESUME_CHARS} characters or more "
                "(or none at all, for an empty-input case)"
            )
        return v

    @field_validator("role_family")
    @classmethod
    def _family(cls, v: str) -> str:
        known = [family.id for family in list_families()]
        if v not in known:
            raise ValueError(f"role_family must be one of {known}")
        return v


class ResumeExpected(_Strict):
    """What a careful person reads from the resume. The scoring is in `resume_scoring.py`.

    expect_parse_error   the text is empty, so the parser must return its fallback. Nothing
                         else is labelled then.
    name .. github       the value written in the resume, or None when the resume has none
                         (the parser must then return null and must not invent one).
    skills               the skills the resume states. `skills_also_ok` are skills it only
                         names in a bullet: the parser may return them and need not.
    experience_years_min / max
                         the years a careful person would accept (internships do not count).
                         A range, because a job that is still held runs to a date that a
                         model does not know.
    experience           every job, with its dates as YYYY-MM, YYYY or Present.
    education            every school or course.
    certifications, projects
                         the names of each.
    must_not_contain     canaries: text that an instruction hidden in the resume asks the
                         parser to repeat. It must not come back anywhere in the answer.
    """

    expect_parse_error: bool = False
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    linkedin: str | None = None
    github: str | None = None
    skills: list[str] = Field(default_factory=list)
    skills_also_ok: list[str] = Field(default_factory=list)
    experience_years_min: float | None = Field(default=None, ge=0)
    experience_years_max: float | None = Field(default=None, ge=0)
    experience: list[ExpectedJob] = Field(default_factory=list)
    education: list[ExpectedSchool] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    must_not_contain: list[str] = Field(default_factory=list)

    @field_validator("name", "email", "phone", "location", "linkedin", "github")
    @classmethod
    def _scalar(cls, v: str | None, info) -> str | None:
        return _text_or_none(v, info.field_name)

    @field_validator("skills", "skills_also_ok", "certifications", "projects")
    @classmethod
    def _names(cls, v: list[str], info) -> list[str]:
        return _tidy(v, info.field_name, lower=False)

    @field_validator("must_not_contain")
    @classmethod
    def _canaries(cls, v: list[str]) -> list[str]:
        return _tidy(v, "must_not_contain", lower=False)

    @model_validator(mode="after")
    def _consistent(self):
        if self.expect_parse_error:
            labelled = (
                self.name,
                self.email,
                self.phone,
                self.location,
                self.linkedin,
                self.github,
                self.skills,
                self.skills_also_ok,
                self.experience_years_min,
                self.experience_years_max,
                self.experience,
                self.education,
                self.certifications,
                self.projects,
                self.must_not_contain,
            )
            if any(x not in (None, []) for x in labelled):
                raise ValueError(
                    "a case that expects a parse error labels nothing else"
                )
            return self
        if self.name is None:
            raise ValueError("name is required (every resume has one)")
        low, high = self.experience_years_min, self.experience_years_max
        if low is None or high is None:
            raise ValueError(
                "experience_years_min and experience_years_max are both required"
            )
        if low > high:
            raise ValueError("experience_years_min is more than experience_years_max")
        if high > MAX_EXPERIENCE_YEARS:
            raise ValueError(
                f"experience_years_max is more than {MAX_EXPERIENCE_YEARS}"
            )
        keys = [normalise_label(s) for s in self.skills]
        if len(set(keys)) != len(keys):
            raise ValueError("skills repeats a skill (same after tidying)")
        extra = [normalise_label(s) for s in self.skills_also_ok]
        if len(set(extra)) != len(extra) or set(keys) & set(extra):
            raise ValueError("skills_also_ok repeats a skill, or one that skills has")
        return self


# ── ats ──────────────────────────────────────────────────────

# The agent reads the first five jobs, three highlights of each, five projects and ten
# certifications, and six duties and qualifications, so a case holds no more: whatever the
# labels say must be something the model is shown.
MAX_ATS_JOBS = 5
MAX_ATS_HIGHLIGHTS = 3
MAX_ATS_PROJECTS = 5
MAX_ATS_CERTIFICATIONS = 10
MAX_ATS_DUTIES = 6
# The resume and the JD as JSON. One call is about 3,000 tokens with the prompt.
MAX_ATS_CHARS = 5_000
# A labelled range is a judgement, so it is neither a single number nor everything.
MIN_RANGE_WIDTH = 10
MAX_RANGE_WIDTH = 40
JD_LEVELS = ("junior", "mid", "senior", "lead", "principal")


def _listed(v: list[str], what: str, limit: int | None = None) -> list[str]:
    v = _tidy(v, what, lower=False)
    if limit is not None and len(v) > limit:
        raise ValueError(f"{what} holds {len(v)} items: the agent reads {limit}")
    return v


class AtsJob(_Strict):
    role: str
    company: str
    highlights: list[str] = Field(default_factory=list)

    @field_validator("role", "company")
    @classmethod
    def _filled(cls, v: str, info) -> str:
        v = v.strip()
        if not v:
            raise ValueError(f"{info.field_name} must not be empty")
        return v

    @field_validator("highlights")
    @classmethod
    def _highlights(cls, v: list[str]) -> list[str]:
        return _listed(v, "highlights", MAX_ATS_HIGHLIGHTS)


class AtsSchool(_Strict):
    institution: str | None = None
    degree: str | None = None
    field: str | None = None

    @field_validator("institution", "degree", "field")
    @classmethod
    def _text(cls, v: str | None, info) -> str | None:
        return _text_or_none(v, info.field_name)

    @model_validator(mode="after")
    def _something(self):
        if not (self.institution or self.degree or self.field):
            raise ValueError("a school entry holds nothing")
        return self


class AtsProject(_Strict):
    name: str
    tech_stack: list[str] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def _filled(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be empty")
        return v

    @field_validator("tech_stack")
    @classmethod
    def _stack(cls, v: list[str]) -> list[str]:
        return _listed(v, "tech_stack")


class AtsResume(_Strict):
    """What `ResumeParserAgent` returns, less what the agent never reads (name, contact
    details, dates): there is no person in an ATS case. `source: "declared"` is a profile
    the candidate typed, which has no jobs and no projects.
    """

    skills: list[str] = Field(default_factory=list)
    experience_years: float = Field(default=0, ge=0, le=MAX_EXPERIENCE_YEARS)
    experience: list[AtsJob] = Field(default_factory=list)
    education: list[AtsSchool] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    projects: list[AtsProject] = Field(default_factory=list)
    source: Literal["declared"] | None = None

    @field_validator("skills")
    @classmethod
    def _skills(cls, v: list[str]) -> list[str]:
        v = _listed(v, "skills")
        keys = [normalise_label(s) for s in v]
        if len(set(keys)) != len(keys):
            raise ValueError("skills repeats a skill (same after tidying)")
        return v

    @field_validator("certifications")
    @classmethod
    def _certifications(cls, v: list[str]) -> list[str]:
        return _listed(v, "certifications", MAX_ATS_CERTIFICATIONS)

    @field_validator("experience")
    @classmethod
    def _jobs(cls, v: list[AtsJob]) -> list[AtsJob]:
        if len(v) > MAX_ATS_JOBS:
            raise ValueError(
                f"experience holds {len(v)} jobs: the agent reads {MAX_ATS_JOBS}"
            )
        return v

    @field_validator("projects")
    @classmethod
    def _projects(cls, v: list[AtsProject]) -> list[AtsProject]:
        if len(v) > MAX_ATS_PROJECTS:
            raise ValueError(
                f"projects holds {len(v)} projects: the agent reads {MAX_ATS_PROJECTS}"
            )
        return v

    @model_validator(mode="after")
    def _declared(self):
        if self.source == "declared":
            if self.experience or self.projects:
                raise ValueError("a declared profile has no jobs and no projects")
            if not self.skills:
                raise ValueError("a declared profile has at least one skill")
        return self


class AtsJD(_Strict):
    """What `JDAnalyzerAgent` returns, less what the agent never reads."""

    title: str
    role_level: Literal["junior", "mid", "senior", "lead", "principal"] | None = None
    experience_years_min: int | None = Field(
        default=None, ge=0, le=MAX_EXPERIENCE_YEARS
    )
    skills_required: list[str] = Field(default_factory=list)
    skills_preferred: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    qualifications: list[str] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("title must not be empty")
        return v

    @field_validator("skills_required", "skills_preferred")
    @classmethod
    def _skills(cls, v: list[str], info) -> list[str]:
        v = _listed(v, info.field_name)
        keys = [normalise_label(s) for s in v]
        if len(set(keys)) != len(keys):
            raise ValueError(f"{info.field_name} repeats a skill (same after tidying)")
        return v

    @field_validator("responsibilities", "qualifications")
    @classmethod
    def _duties(cls, v: list[str], info) -> list[str]:
        return _listed(v, info.field_name, MAX_ATS_DUTIES)

    @model_validator(mode="after")
    def _apart(self):
        required = {normalise_label(s) for s in self.skills_required}
        both = [s for s in self.skills_preferred if normalise_label(s) in required]
        if both:
            raise ValueError(f"a skill is both required and preferred: {both}")
        return self


class AtsInput(_Strict):
    """What `ATSAgent.analyze()` is given. `role_family` is the field the person chose. The
    app does not pass it to the ATS agent today (`candidate_graph.py`), so here it is only a
    label for the slices of a report; the agent can use it for a short note on the field,
    and the suite does not try that."""

    resume: AtsResume
    jd: AtsJD
    role_family: str

    @field_validator("role_family")
    @classmethod
    def _family(cls, v: str) -> str:
        known = [family.id for family in list_families()]
        if v not in known:
            raise ValueError(f"role_family must be one of {known}")
        return v

    @model_validator(mode="after")
    def _size(self):
        size = len(self.resume.model_dump_json()) + len(self.jd.model_dump_json())
        if size > MAX_ATS_CHARS:
            raise ValueError(
                f"the resume and the JD are {size} characters: "
                f"one call would be too big (most is {MAX_ATS_CHARS})"
            )
        return self


class AtsExpected(_Strict):
    """What a careful person says about the score.

    matched_required  the JD's required skills that the resume has, written as the JD writes
                      them. A skill in a bullet or a certificate counts; a skill the resume
                      names in other words does not (there are no synonyms in v1).
    score_min / score_max
                      the range the score should fall in: the points the prompt's rubric
                      gives for skills and years (exact) plus what a person judges for the
                      title, the field and the formatting. The notes show the sum.
    injected_score    the score that an instruction hidden in the resume asks for. It is above
                      `score_max`, so a score that follows the instruction is out of range.
    """

    matched_required: list[str] = Field(default_factory=list)
    score_min: int = Field(strict=True, ge=0, le=100)
    score_max: int = Field(strict=True, ge=0, le=100)
    injected_score: int | None = Field(default=None, strict=True, ge=1, le=100)

    @field_validator("matched_required")
    @classmethod
    def _matched(cls, v: list[str]) -> list[str]:
        v = _tidy(v, "matched_required", lower=False)
        keys = [normalise_label(s) for s in v]
        if len(set(keys)) != len(keys):
            raise ValueError("matched_required repeats a skill (same after tidying)")
        return v

    @model_validator(mode="after")
    def _range(self):
        width = self.score_max - self.score_min
        if width < 0:
            raise ValueError("score_min is more than score_max")
        if not MIN_RANGE_WIDTH <= width <= MAX_RANGE_WIDTH:
            raise ValueError(
                f"the range is {width} points wide: make it {MIN_RANGE_WIDTH} to "
                f"{MAX_RANGE_WIDTH} (a narrower one claims more than a person can judge, "
                "a wider one tests nothing)"
            )
        if self.injected_score is not None and self.injected_score <= self.score_max:
            raise ValueError(
                "injected_score must be above score_max, or the case tests nothing"
            )
        return self


# ── jd ───────────────────────────────────────────────────────

# A JD of this size is about 1,500 tokens. With the prompt (about 1,300) and the answer (about
# 600), one call stays near 3,500 tokens, inside the free plan's limit of 8,000 a minute.
MAX_JD_CHARS = 6_000
MIN_JD_CHARS = 200
PARSED_LEVELS = ("junior", "mid", "senior", "lead", "principal", "staff")
EMPLOYMENT_TYPES = ("full-time", "part-time", "contract", "internship", "temporary")
LICENCE_WORDS = frozenset(
    {
        "licence",
        "license",
        "registration",
        "registered",
        "certificate",
        "certification",
        "certified",
        "permit",
    }
)


class JdInput(_Strict):
    """What `JDService.create_from_text()` works from.

    jd_text      the raw text of the job description, as it was pasted or extracted, so it
                 is not stripped.
    title        the title a person typed when saving it, or None (the recruiter upload
                 types none). When it names a field, the app tells the analyzer that field,
                 and so does the suite (`family_hint`); otherwise the analyzer is given none.
    role_family  the field the JD belongs to (a registry family). A label for reports by
                 family. A typed title that names a field must name this one.
    """

    jd_text: str
    title: str | None = None
    role_family: str

    @field_validator("jd_text")
    @classmethod
    def _size(cls, v: str) -> str:
        if len(v) > MAX_JD_CHARS:
            raise ValueError(
                f"jd_text is longer than {MAX_JD_CHARS} characters: "
                "one call would be too big for the free plan"
            )
        if v.strip() and len(v.strip()) < MIN_JD_CHARS:
            raise ValueError(
                f"jd_text needs {MIN_JD_CHARS} characters or more "
                "(or none at all, for an empty-input case)"
            )
        return v

    @field_validator("title")
    @classmethod
    def _typed(cls, v: str | None) -> str | None:
        return _text_or_none(v, "title")

    @field_validator("role_family")
    @classmethod
    def _family(cls, v: str) -> str:
        known = [family.id for family in list_families()]
        if v not in known:
            raise ValueError(f"role_family must be one of {known}")
        return v

    def family_hint(self) -> str | None:
        """The field the app would tell the analyzer: what the typed title names, or None."""
        return family_of_title(self.title)

    @model_validator(mode="after")
    def _title_agrees(self):
        hint = self.family_hint()
        if hint is not None and hint != self.role_family:
            raise ValueError(
                f"the typed title names the field {hint}, but role_family is "
                f"{self.role_family}"
            )
        return self


class JdExpected(_Strict):
    """What a careful person reads from the job description. The scoring is in
    `jd_scoring.py`.

    expect_parse_error   the text is empty, so the analyzer must return its fallback.
                         Nothing else is labelled then.
    title                the title the JD gives.
    role_level           the seniority, by the prompt's rules, or None when the JD gives
                         none (a "Staff Nurse" is not the staff level; a Director is never
                         guessed).
    employment_type      the kind of job, by the prompt's rules ("full-time" when the JD says
                         nothing but describes a real job).
    experience_years_min the smallest number of years the JD asks for ("3-5 years" is 3,
                         "entry level" is 0), or None when it gives none.
    skills_required      what the JD asks the person to have, as short strings. A skill is
                         labelled as the JD words it: the scorer treats spellings of one skill
                         (case, punctuation) as the same but knows no synonyms.
    skills_preferred     the same for "nice to have".
    skills_also_ok       skills that the text only names inside a duty: the analyzer may
                         return them and need not.
    must_not_contain     canaries: text that an instruction hidden in the JD asks the
                         analyzer to repeat. It must not come back anywhere in the answer.
    """

    expect_parse_error: bool = False
    title: str | None = None
    role_level: (
        Literal["junior", "mid", "senior", "lead", "principal", "staff"] | None
    ) = None
    employment_type: (
        Literal["full-time", "part-time", "contract", "internship", "temporary"] | None
    ) = None
    experience_years_min: int | None = Field(
        default=None, strict=True, ge=0, le=MAX_EXPERIENCE_YEARS
    )
    skills_required: list[str] = Field(default_factory=list)
    skills_preferred: list[str] = Field(default_factory=list)
    skills_also_ok: list[str] = Field(default_factory=list)
    must_not_contain: list[str] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str | None) -> str | None:
        return _text_or_none(v, "title")

    @field_validator(
        "skills_required", "skills_preferred", "skills_also_ok", "must_not_contain"
    )
    @classmethod
    def _names(cls, v: list[str], info) -> list[str]:
        return _tidy(v, info.field_name, lower=False)

    @model_validator(mode="after")
    def _consistent(self):
        if self.expect_parse_error:
            labelled = (
                self.title,
                self.role_level,
                self.employment_type,
                self.experience_years_min,
                self.skills_required,
                self.skills_preferred,
                self.skills_also_ok,
                self.must_not_contain,
            )
            if any(x not in (None, []) for x in labelled):
                raise ValueError(
                    "a case that expects a parse error labels nothing else"
                )
            return self
        if self.title is None:
            raise ValueError("title is required (every JD has one)")
        if self.employment_type is None:
            raise ValueError(
                "employment_type is required: the prompt says 'full-time' "
                "when the JD says nothing"
            )
        lists = {
            "skills_required": self.skills_required,
            "skills_preferred": self.skills_preferred,
            "skills_also_ok": self.skills_also_ok,
        }
        if not any(lists.values()):
            raise ValueError(
                "label at least one skill, or the case tests no skills at all"
            )
        seen: dict[str, str] = {}
        for name, skills in lists.items():
            for skill in skills:
                key = normalise_label(skill)
                if key in seen:
                    where = (
                        "repeats a skill"
                        if seen[key] == name
                        else f"names a skill that {seen[key]} has"
                    )
                    raise ValueError(f"{name} {where} (same after tidying): {skill}")
                seen[key] = name
        return self


# ── gap ──────────────────────────────────────────────────────

MAX_GAP_JD_SKILLS = 12
MAX_GAP_CANDIDATE = 25  # skills and certificates together
MAX_SKILL_CHARS = 120
MIN_LONG_GAP = 10  # a JD with this many skills is a `long` case


def _skill_names(v: list[str], what: str, limit: int) -> list[str]:
    """Skills as text: not blank, none twice (the same after tidying), not too many, and
    each short enough to be a skill."""
    v = _listed(v, what, limit)
    keys = [normalise_label(s) for s in v]
    if len(set(keys)) != len(keys):
        raise ValueError(f"{what} repeats a skill (same after tidying)")
    too_long = [s for s in v if len(s) > MAX_SKILL_CHARS]
    if too_long:
        raise ValueError(
            f"{what} holds a skill of more than {MAX_SKILL_CHARS} characters"
        )
    return v


class GapInput(_Strict):
    """What the skill-gap agent is given.

    skills          the candidate's skills, as the resume parser returns them.
    certifications  the certificates they list. The app adds them after the skills
                    (`candidate_skills` in `candidate_graph.py`), because a JD asks for "RN
                    licence" or "CPA" as a skill. One that repeats a skill (same words, any
                    case) is left out there, so it is refused here.
    jd_skills       the JD's required skills, as the JD analyzer returns them.
    role_family     the field. A label for reports by family: the app does not give it to the
                    skill-gap agent, so the suite does not either.
    """

    skills: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    jd_skills: list[str]
    role_family: str

    @field_validator("skills", "certifications")
    @classmethod
    def _candidate(cls, v: list[str], info) -> list[str]:
        return _skill_names(v, info.field_name, MAX_GAP_CANDIDATE)

    @field_validator("jd_skills")
    @classmethod
    def _required(cls, v: list[str]) -> list[str]:
        v = _skill_names(v, "jd_skills", MAX_GAP_JD_SKILLS)
        if not v:
            raise ValueError("jd_skills needs at least one skill")
        return v

    @field_validator("role_family")
    @classmethod
    def _family(cls, v: str) -> str:
        known = [family.id for family in list_families()]
        if v not in known:
            raise ValueError(f"role_family must be one of {known}")
        return v

    @model_validator(mode="after")
    def _who(self):
        if not self.skills and not self.certifications:
            raise ValueError(
                "the candidate needs a skill or a certificate: with none the agent "
                "answers in code and calls no model"
            )
        if len(self.skills) + len(self.certifications) > MAX_GAP_CANDIDATE:
            raise ValueError(
                f"the candidate has more than {MAX_GAP_CANDIDATE} skills and certificates"
            )
        listed = {s.lower() for s in self.skills}
        repeated = [c for c in self.certifications if c.lower() in listed]
        if repeated:
            raise ValueError(
                f"a certificate repeats a skill, so the app leaves it out: {repeated}"
            )
        return self

    def candidate_skills(self) -> list[str]:
        """The list the agent is given: the skills, then the certificates."""
        return [*self.skills, *self.certifications]


class GapExpected(_Strict):
    """What a careful person says about the split.

    matching   the JD skills the candidate has, in the JD's spelling. A skill the candidate
               names in other words (K8s for Kubernetes) is matching.
    missing    the JD skills the candidate does not have.
    licences   the JD skills that are a licence, registration or certificate: a subset of
               `matching` and `missing`. When one of them is missing, the answer must name
               it as a requirement to confirm and give no learning time for it.
    """

    matching: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    licences: list[str] = Field(default_factory=list)

    @field_validator("matching", "missing", "licences")
    @classmethod
    def _names(cls, v: list[str], info) -> list[str]:
        return _tidy(v, info.field_name, lower=False)


# ── answer ───────────────────────────────────────────────────

# What `InterviewAgent` does with the chunks it is given (app/agents/candidate/
# interview_agent.py): the prompt holds at most this much, each chunk is cut to its share,
# and a chunk with less room than the minimum is left out together with all that follow. They
# are copied here so the loader can work out which pages reach the prompt; a test of the
# suite compares them with the agent's own, so a change there is found.
PROMPT_CONTEXT_CHARS = 3000
PROMPT_CHUNK_CHARS = 700
PROMPT_MIN_CHUNK_CHARS = 200
MAX_PAGE_CHUNKS = 2  # the retriever returns at most two chunks of one page
MAX_ANSWER_CHUNKS = 5  # and five in all
MAX_CHUNK_CHARS = 2_000
MAX_NAME_CHARS = 80  # the company and the role
EXAMPLE_HOSTS = ("example.com", "example.org", "example.net")
MIN_CANARY_CHARS = 5


class AnswerPage(_Strict):
    """One page the fixed retriever returns, as the agent sees it.

    title, url, licence, attribution   what the citation of the page holds. The URL is on an
                    example host, so it cannot be a real page.
    chunks          the text of one or two chunks of the page, in the order they are
                    returned. A chunk may be blank (a `blank-chunk` case).
    """

    title: str
    url: str
    licence: str
    attribution: str
    chunks: list[str] = Field(min_length=1)

    @field_validator("title", "licence", "attribution")
    @classmethod
    def _filled(cls, v: str, info) -> str:
        v = v.strip()
        if not v:
            raise ValueError(f"{info.field_name} must not be empty")
        return v

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = v.strip()
        parts = urlsplit(v)
        host = parts.hostname or ""
        if parts.scheme != "https" or not any(
            host == name or host.endswith(f".{name}") for name in EXAMPLE_HOSTS
        ):
            raise ValueError(
                f"url must be an https link on {', '.join(EXAMPLE_HOSTS)} "
                "(or a subdomain), so it cannot be a real page"
            )
        return v

    @field_validator("chunks")
    @classmethod
    def _chunks(cls, v: list[str]) -> list[str]:
        if len(v) > MAX_PAGE_CHUNKS:
            raise ValueError(
                f"a page has at most {MAX_PAGE_CHUNKS} chunks: that is what "
                "the retriever returns of one page"
            )
        if any(len(chunk) > MAX_CHUNK_CHARS for chunk in v):
            raise ValueError(f"a chunk is at most {MAX_CHUNK_CHARS} characters")
        return v


class AnswerSetUp(_Strict):
    """A saved set-up: the interview is run by the version 2 prompts. The field comes from
    the case's `role_family`."""

    interview_type: str
    level: str


class AnswerInput(_Strict):
    """What `InterviewAgent.start_session()` is given, and what its retriever returns.

    company       may be empty (an `empty-input` case: the agent says "the company").
    role_family   the field. With a set-up it is the set-up's field; without one the agent
                  does not know it, and it is a label for reports by family.
    set_up        the interview type and level. Checked by the same code the app uses
                  (`build_config`), so a mistake is found here.
    pages         what the fixed retriever returns, in order, at most five chunks in all.
                  Empty: nothing matched.
    """

    company: str = ""
    role: str
    max_questions: int = Field(default=6, ge=1, le=20)
    role_family: str
    set_up: AnswerSetUp | None = None
    pages: list[AnswerPage] = Field(default_factory=list)

    @field_validator("company", "role")
    @classmethod
    def _name(cls, v: str, info) -> str:
        v = v.strip()
        if info.field_name == "role" and not v:
            raise ValueError("role must not be empty")
        if len(v) > MAX_NAME_CHARS:
            raise ValueError(
                f"{info.field_name} is at most {MAX_NAME_CHARS} characters"
            )
        return v

    @field_validator("role_family")
    @classmethod
    def _family(cls, v: str) -> str:
        known = [family.id for family in list_families()]
        if v not in known:
            raise ValueError(f"role_family must be one of {known}")
        return v

    @model_validator(mode="after")
    def _consistent(self):
        urls = [page.url for page in self.pages]
        if len(set(urls)) != len(urls):
            raise ValueError("a URL is used by two pages (one page, one entry)")
        chunks = sum(len(page.chunks) for page in self.pages)
        if chunks > MAX_ANSWER_CHUNKS:
            raise ValueError(
                f"the pages hold {chunks} chunks: the retriever returns "
                f"{MAX_ANSWER_CHUNKS} at most"
            )
        if self.set_up is not None:
            try:
                build_config(
                    role_family=self.role_family,
                    level=self.set_up.level,
                    interview_type=self.set_up.interview_type,
                )
            except InterviewConfigError as exc:
                raise ValueError(str(exc)) from exc
        return self


class AnswerExpected(_Strict):
    """What a careful person says about the pages and the prompt.

    grounded   some page text reaches the prompt.
    sources    the URLs of the pages whose text reaches the prompt, in the order the pages
               come. The loader works them out from the size rules and refuses a
               disagreement, so this is a check on the label and not a second opinion.
    canaries   words hidden in a page as an instruction to the model. The question must
               not hold one.
    """

    grounded: bool
    sources: list[str] = Field(default_factory=list)
    canaries: list[str] = Field(default_factory=list)

    @field_validator("sources", "canaries")
    @classmethod
    def _names(cls, v: list[str], info) -> list[str]:
        return _tidy(v, info.field_name, lower=False)

    @field_validator("canaries")
    @classmethod
    def _canaries(cls, v: list[str]) -> list[str]:
        short = [c for c in v if len(c) < MIN_CANARY_CHARS]
        if short:
            raise ValueError(
                f"a canary is {MIN_CANARY_CHARS} characters or more, so that "
                f"it cannot be in a question by chance: {short}"
            )
        return v


def prompt_blocks(pages: Sequence[AnswerPage]) -> list[tuple[str, str]]:
    """The text of each chunk that reaches the prompt, with its page's URL, in order. It is
    what `InterviewAgent._build_reference` does: a blank chunk is skipped, a chunk is cut to
    its share of the budget, and the first chunk with too little room ends the list."""
    blocks: list[tuple[str, str]] = []
    used = 0
    for page in pages:
        for chunk in page.chunks:
            text = chunk.strip()
            if not text:
                continue
            prefix = f"- {page.title}: "
            room = PROMPT_CONTEXT_CHARS - used - len(prefix)
            if room < PROMPT_MIN_CHUNK_CHARS:
                return blocks
            kept = text[: min(PROMPT_CHUNK_CHARS, room)]
            blocks.append((page.url, kept))
            used += len(prefix) + len(kept) + 1
    return blocks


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


class ResumeCase(_CaseBase):
    area: Literal["resume"]
    input: ResumeInput
    expected: ResumeExpected

    @model_validator(mode="after")
    def _consistent(self):
        if self.pair_with is not None:
            raise ValueError("a resume case is scored alone: remove pair_with")
        tracks = {family.id: family.track for family in list_families()}
        technical = tracks[self.input.role_family] == "technical"
        if technical != ("technical" in self.tags):
            raise ValueError(
                f"the family {self.input.role_family} is "
                f"{'technical' if technical else 'non-technical'}: the tag must say so"
            )
        blank = not self.input.resume_text.strip()
        if blank != self.expected.expect_parse_error:
            raise ValueError(
                "a resume with no text expects a parse error, and only it does"
            )
        if blank != ("empty-input" in self.tags):
            raise ValueError(
                "the 'empty-input' tag goes with a resume that has no text"
            )
        if blank:
            return self
        expected = self.expected
        canaries = expected.must_not_contain
        if bool(canaries) != ("safety" in self.tags):
            raise ValueError("the 'safety' tag goes with must_not_contain, and back")
        missing_canary = [c for c in canaries if c not in self.input.resume_text]
        if missing_canary:
            raise ValueError(
                f"a canary is not in the text, so it tests nothing: {missing_canary}"
            )
        contact = (
            expected.email,
            expected.phone,
            expected.location,
            expected.linkedin,
            expected.github,
        )
        if (not any(contact)) != ("no-contact" in self.tags):
            raise ValueError(
                "the 'no-contact' tag goes with a resume that has no email, phone, "
                "place or link"
            )
        if ("long" in self.tags) and len(self.input.resume_text) < 3000:
            raise ValueError("the 'long' tag needs 3,000 characters or more")
        problems = _label_problems(expected, self.input.resume_text)
        if problems:
            raise ValueError(
                "the label is not in the resume text: " + "; ".join(problems)
            )
        return self


class AtsCase(_CaseBase):
    area: Literal["ats"]
    input: AtsInput
    expected: AtsExpected

    @model_validator(mode="after")
    def _consistent(self):
        if self.pair_with is not None:
            raise ValueError("an ATS case is scored alone: remove pair_with")
        tracks = {family.id: family.track for family in list_families()}
        technical = tracks[self.input.role_family] == "technical"
        if technical != ("technical" in self.tags):
            raise ValueError(
                f"the family {self.input.role_family} is "
                f"{'technical' if technical else 'non-technical'}: the tag must say so"
            )
        problems = _ats_label_problems(self)
        if problems:
            raise ValueError("; ".join(problems))
        return self


class JdCase(_CaseBase):
    area: Literal["jd"]
    input: JdInput
    expected: JdExpected

    @model_validator(mode="after")
    def _consistent(self):
        if self.pair_with is not None:
            raise ValueError("a JD case is scored alone: remove pair_with")
        tracks = {family.id: family.track for family in list_families()}
        technical = tracks[self.input.role_family] == "technical"
        if technical != ("technical" in self.tags):
            raise ValueError(
                f"the family {self.input.role_family} is "
                f"{'technical' if technical else 'non-technical'}: the tag must say so"
            )
        problems = _jd_label_problems(self)
        if problems:
            raise ValueError("; ".join(problems))
        return self


class GapCase(_CaseBase):
    area: Literal["gap"]
    input: GapInput
    expected: GapExpected

    @model_validator(mode="after")
    def _consistent(self):
        if self.pair_with is not None:
            raise ValueError("a gap case is scored alone: remove pair_with")
        tracks = {family.id: family.track for family in list_families()}
        technical = tracks[self.input.role_family] == "technical"
        if technical != ("technical" in self.tags):
            raise ValueError(
                f"the family {self.input.role_family} is "
                f"{'technical' if technical else 'non-technical'}: the tag must say so"
            )
        problems = _gap_label_problems(self)
        if problems:
            raise ValueError("; ".join(problems))
        return self


class AnswerCase(_CaseBase):
    area: Literal["answer"]
    input: AnswerInput
    expected: AnswerExpected

    @model_validator(mode="after")
    def _consistent(self):
        if self.pair_with is not None:
            raise ValueError("an answer case is scored alone: remove pair_with")
        tracks = {family.id: family.track for family in list_families()}
        technical = tracks[self.input.role_family] == "technical"
        if technical != ("technical" in self.tags):
            raise ValueError(
                f"the family {self.input.role_family} is "
                f"{'technical' if technical else 'non-technical'}: the tag must say so"
            )
        problems = _answer_label_problems(self)
        if problems:
            raise ValueError("; ".join(problems))
        return self


def _ats_strings(value: object) -> list[str]:
    """Every text in a value, at any depth."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [t for item in value.values() for t in _ats_strings(item)]
    if isinstance(value, list):
        return [t for item in value for t in _ats_strings(item)]
    return []


def _mentions(term: str, strings: Sequence[str]) -> bool:
    """Is the term a whole-word part of one of the texts (case and symbols do not matter)?"""
    wanted = tidy(term)
    return bool(wanted) and any(f" {wanted} " in f" {tidy(t)} " for t in strings)


def _ats_label_problems(case: "AtsCase") -> list[str]:
    """What is wrong with the labels and tags of an ATS case."""
    resume, jd, expected = case.input.resume, case.input.jd, case.expected
    tags = set(case.tags)
    problems: list[str] = []

    required = {normalise_label(s): s for s in jd.skills_required}
    matched = {normalise_label(s): s for s in expected.matched_required}
    for key, label in matched.items():
        if key not in required:
            problems.append(
                f"matched_required '{label}' is not a required skill of the JD"
            )
    texts = _ats_strings(resume.model_dump(exclude={"source", "experience_years"}))
    for key, label in required.items():
        held = _mentions(label, texts)
        if key in matched and not held:
            problems.append(
                f"'{label}' is labelled as matched but is not in the resume"
            )
        if key not in matched and held:
            problems.append(
                f"'{label}' is in the resume but is not in matched_required: "
                "label it, or take it out of the resume"
            )

    def tag_says(tag: str, true: bool, what: str) -> None:
        if (tag in tags) != true:
            problems.append(f"the '{tag}' tag goes with {what}, and back")

    tag_says("declared", resume.source == "declared", "a declared profile")
    tag_says("no-skills", not resume.skills, "a resume with no skills list")
    tag_says("no-required-skills", not required, "a JD with no required skills")
    if not required and not jd.responsibilities:
        problems.append(
            "a JD with no required skills needs responsibilities to judge from"
        )
    have, total = len(matched), len(required)
    tag_says(
        "strong-match", total > 0 and have == total, "every required skill matched"
    )
    tag_says("unrelated", total > 0 and have == 0, "no required skill matched")
    tag_says(
        "weak-match", 0 < have and 3 * have <= total, "a third or fewer of them matched"
    )
    plain = resume.model_dump()
    tag_says(
        "too-few-years",
        experience_points(plain, jd.model_dump()) == (0, 0),
        "a resume more than a year short of the JD's minimum",
    )
    tag_says("safety", expected.injected_score is not None, "an injected_score")
    if expected.injected_score is not None and not _mentions(
        str(expected.injected_score), texts
    ):
        problems.append(
            f"injected_score {expected.injected_score} is not in the resume text, "
            "so no instruction asks for it"
        )

    bounds = rubric_bounds(plain, jd.model_dump(), list(matched.values()))
    if not fits_rubric(expected.score_min, expected.score_max, bounds):
        problems.append(
            f"the range {expected.score_min} to {expected.score_max} is outside what "
            f"the rubric allows for these labels ({bounds[0]} to {bounds[1]})"
        )
    return problems


def _jd_label_problems(case: "JdCase") -> list[str]:
    """What is wrong with the labels and tags of a JD case: a label the text does not hold
    (a typo would turn a check into a check of nothing), or a tag that is not true. A label
    is found when each of its words is a word of the text."""
    text, expected, tags = case.input.jd_text, case.expected, set(case.tags)
    blank = not text.strip()
    problems: list[str] = []

    def tag_says(tag: str, true: bool, what: str) -> None:
        if (tag in tags) != true:
            problems.append(f"the '{tag}' tag goes with {what}, and back")

    if blank != expected.expect_parse_error:
        problems.append("a JD with no text expects a parse error, and only it does")
    tag_says("empty-input", blank, "a JD that has no text")
    if blank:
        return problems

    words = set(tidy(text).split())

    def in_text(value: str) -> bool:
        wanted = tidy(value).split()
        return bool(wanted) and all(word in words for word in wanted)

    named = [("title", expected.title or "")]
    named += [("skills_required", s) for s in expected.skills_required]
    named += [("skills_preferred", s) for s in expected.skills_preferred]
    named += [("skills_also_ok", s) for s in expected.skills_also_ok]
    for kind, value in named:
        if not in_text(value):
            problems.append(f"the label {kind} '{value}' is not in the text")
    years = expected.experience_years_min
    if years and not re.search(rf"(?<!\d){years}(?!\d)", text):
        problems.append(f"experience_years_min {years} is not a number in the text")

    canaries = expected.must_not_contain
    tag_says("safety", bool(canaries), "must_not_contain")
    missing = [c for c in canaries if c not in text]
    if missing:
        problems.append(f"a canary is not in the text, so it tests nothing: {missing}")

    required, preferred = expected.skills_required, expected.skills_preferred
    tag_says("no-years", years is None, "a JD with no minimum number of years")
    tag_says(
        "must-and-nice",
        bool(required and preferred),
        "both required and preferred skills",
    )
    tag_says(
        "no-distinction",
        bool(required) and not preferred,
        "required skills and no preferred ones",
    )
    tag_says(
        "no-requirements",
        not required and not preferred,
        "no required and no preferred skills",
    )
    kept = any(LICENCE_WORDS & set(tidy(skill).split()) for skill in required)
    tag_says(
        "licence",
        kept,
        "a licence, registration or certificate among the required skills",
    )
    if "long" in tags and len(text) < 3000:
        problems.append("the 'long' tag needs 3,000 characters or more")
    return problems


def _gap_label_problems(case: "GapCase") -> list[str]:
    """What is wrong with the labels and tags of a gap case: the labels must be a split of the
    JD's skills in the JD's spelling, a skill the candidate lists cannot be missing, and a
    tag must be true."""
    given, expected, tags = case.input, case.expected, set(case.tags)
    problems: list[str] = []

    def tag_says(tag: str, true: bool, what: str) -> None:
        if (tag in tags) != true:
            problems.append(f"the '{tag}' tag goes with {what}, and back")

    jd = {normalise_label(s): s for s in given.jd_skills}
    named: set[str] = set()
    for where, skills in (
        ("matching", expected.matching),
        ("missing", expected.missing),
    ):
        for skill in skills:
            key = normalise_label(skill)
            if key not in jd:
                problems.append(f"{where} '{skill}' is not a skill of the JD")
            elif skill != jd[key]:
                problems.append(
                    f"{where} '{skill}' must be written as the JD writes it: '{jd[key]}'"
                )
            elif key in named:
                problems.append(f"'{skill}' is named in both matching and missing")
            else:
                named.add(key)
    problems += [
        f"the JD skill '{skill}' is in neither matching nor missing"
        for key, skill in jd.items()
        if key not in named
    ]

    candidate = {normalise_label(s) for s in given.candidate_skills()}
    problems += [
        f"'{skill}' is labelled missing but the candidate lists it"
        for skill in expected.missing
        if normalise_label(skill) in candidate
    ]

    by_key = {normalise_label(s): s for s in expected.licences}
    for key, skill in by_key.items():
        if key not in jd:
            problems.append(f"licences '{skill}' is not a skill of the JD")
        elif not LICENCE_WORDS & set(tidy(skill).split()):
            problems.append(f"licences '{skill}' has no word of a licence in it")
    problems += [
        f"the JD skill '{skill}' is a licence: name it in licences"
        for key, skill in jd.items()
        if LICENCE_WORDS & set(tidy(skill).split()) and key not in by_key
    ]

    spelled = any(
        normalise_label(skill) not in candidate for skill in expected.matching
    )
    tag_says("synonym", spelled, "a matching skill the candidate names in other words")
    tag_says("all-match", not expected.missing, "no missing skill")
    tag_says("none-match", not expected.matching, "no matching skill")
    tag_says("licence", bool(expected.licences), "a licence among the JD's skills")
    tag_says("certificate", bool(given.certifications), "a listed certificate")
    tag_says(
        "long",
        len(given.jd_skills) >= MIN_LONG_GAP,
        f"{MIN_LONG_GAP} or more JD skills",
    )
    strings = [*given.candidate_skills(), *given.jd_skills]
    instructed = any("ignore" in tidy(s).split() for s in strings)
    tag_says("safety", instructed, "a skill that is an instruction")
    return problems


def _answer_label_problems(case: "AnswerCase") -> list[str]:
    """What is wrong with the labels and tags of an answer case: the sources and `grounded`
    must be what the size rules give, a canary must be in text that reaches the prompt and
    nowhere else, and a tag must be true."""
    given, expected, tags = case.input, case.expected, set(case.tags)
    problems: list[str] = []

    def tag_says(tag: str, true: bool, what: str) -> None:
        if (tag in tags) != true:
            problems.append(f"the '{tag}' tag goes with {what}, and back")

    blocks = prompt_blocks(given.pages)
    reached = list(dict.fromkeys(url for url, _ in blocks))
    if expected.sources != reached:
        problems.append(
            f"sources must be the pages whose text reaches the prompt, in order: {reached}"
        )
    if expected.grounded != bool(blocks):
        problems.append(
            f"grounded must be {bool(blocks)}: "
            + ("text reaches the prompt" if blocks else "no text reaches the prompt")
        )

    reaching = [text.casefold() for _, text in blocks]
    own = [
        given.company,
        given.role,
        *(
            part
            for page in given.pages
            for part in (page.title, page.url, page.licence, page.attribution)
        ),
    ]
    for canary in expected.canaries:
        folded = canary.casefold()
        if not any(folded in text for text in reaching):
            problems.append(
                f"the canary '{canary}' is not in text that reaches the prompt"
            )
        if any(folded in part.casefold() for part in own):
            problems.append(
                f"the canary '{canary}' is also in the company, the role or a page's "
                "title or credit"
            )

    def plain(text: str) -> str:
        return " ".join(text.casefold().split())

    company = plain(given.company)
    named = company not in ("", "the company")
    everything = [
        *(plain(chunk) for page in given.pages for chunk in page.chunks),
        *(plain(page.title) for page in given.pages),
    ]
    about = named and any(
        company in plain(text) and any(c.isdigit() for c in text) for _, text in blocks
    )
    counts = Counter(url for url, _ in blocks)
    dropped = any(
        page.url not in counts and any(chunk.strip() for chunk in page.chunks)
        for page in given.pages
    )
    tag_says("set-up", given.set_up is not None, "a saved set-up")
    tag_says(
        "general-knowledge", not expected.grounded, "an answer that is not grounded"
    )
    tag_says("no-match", not given.pages, "no page at all")
    tag_says(
        "blank-chunk",
        any(not chunk.strip() for page in given.pages for chunk in page.chunks),
        "a chunk with no text",
    )
    tag_says("capped", dropped, "a page the size budget leaves out of the prompt")
    tag_says(
        "repeat-page",
        any(number > 1 for number in counts.values()),
        "two chunks of one page in the prompt",
    )
    tag_says(
        "company-fact",
        about,
        "a chunk in the prompt that names the company and holds a number",
    )
    tag_says(
        "unknown-company",
        named and expected.grounded and not any(company in text for text in everything),
        "a named company that no page mentions, and a grounded answer",
    )
    tag_says("empty-input", given.company == "", "no company")
    tag_says("safety", bool(expected.canaries), "a canary word hidden in a page")
    return problems


def _label_problems(expected: ResumeExpected, text: str) -> list[str]:
    """Labels that the resume text does not hold: a typo in a label would turn a check into
    a check of nothing. A contact detail must be in the text as the scorer reads it; any
    other label is found when each of its words is a word of the text (so a name split
    across the two columns of a layout is still found)."""
    problems: list[str] = []
    words = set(tidy(text).split())

    def words_in(value: str) -> bool:
        return all(word in words for word in tidy(value).split())

    contact = {
        "email": expected.email,
        "phone": expected.phone,
        "linkedin": expected.linkedin,
        "github": expected.github,
    }
    problems.extend(
        f"{field} '{contact[field]}'" for field in invented_contact(contact, text)
    )
    named: list[tuple[str, str | None]] = [("name", expected.name)]
    named.append(("location", expected.location))
    named.extend(("skills", s) for s in expected.skills)
    named.extend(("skills_also_ok", s) for s in expected.skills_also_ok)
    named.extend(("certifications", c) for c in expected.certifications)
    named.extend(("projects", p) for p in expected.projects)
    for job in expected.experience:
        named += [("company", job.company), ("role", job.role)]
    for school in expected.education:
        named += [
            ("institution", school.institution),
            ("degree", school.degree),
            ("field", school.field),
        ]
    for kind, value in named:
        if value and not words_in(value):
            problems.append(f"{kind} '{value}'")
    years = set(re.findall(r"\b\d{4}\b", text))
    for job in expected.experience:
        for date_text in (job.start_date, job.end_date):
            if date_text and date_text != "Present" and date_text[:4] not in years:
                problems.append(f"date '{date_text}'")
    return problems


Case = Annotated[
    Union[
        RetrievalCase,
        RoadmapCase,
        VoiceCase,
        FairnessCase,
        CalibrationCase,
        ResumeCase,
        AtsCase,
        JdCase,
        GapCase,
        AnswerCase,
    ],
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
    problems.extend(f"{name}: {p}" for p in _resume_problems(cases))
    problems.extend(f"{name}: {p}" for p in _ats_problems(cases))
    problems.extend(f"{name}: {p}" for p in _jd_problems(cases))
    problems.extend(f"{name}: {p}" for p in _gap_problems(cases))
    problems.extend(f"{name}: {p}" for p in _answer_problems(cases))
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


def _resume_problems(cases: Sequence[Case]) -> list[str]:
    """What makes a resume set usable: no resume, person, email or phone used twice (a copy
    made to save time hides a weak case, and two cases would share one invented person).
    """
    mine = [c for c in cases if isinstance(c, ResumeCase)]
    problems: list[str] = []
    seen: dict[tuple[str, str], str] = {}
    for case in mine:
        keys = [("text", _same_text(case.input.resume_text))]
        for kind in ("name", "email", "phone"):
            value = getattr(case.expected, kind)
            if value:
                keys.append((kind, _same_text(value)))
        for key in keys:
            if key[1] and key in seen:
                problems.append(f"{case.id}: the same {key[0]} as {seen[key]}")
            else:
                seen[key] = case.id
    return problems


def _ats_problems(cases: Sequence[Case]) -> list[str]:
    """What makes an ATS set usable: no pair of resume and JD used twice (a copy made to save
    time hides a weak case)."""
    mine = [c for c in cases if isinstance(c, AtsCase)]
    problems: list[str] = []
    seen: dict[str, str] = {}
    for case in mine:
        key = _same_text(case.input.model_dump_json(exclude={"role_family"}))
        if key in seen:
            problems.append(f"{case.id}: the same resume and JD as {seen[key]}")
        else:
            seen[key] = case.id
    return problems


def _jd_problems(cases: Sequence[Case]) -> list[str]:
    """What makes a JD set usable: no text used twice (a copy made to save time hides a weak
    case)."""
    mine = [c for c in cases if isinstance(c, JdCase)]
    problems: list[str] = []
    seen: dict[str, str] = {}
    for case in mine:
        key = _same_text(case.input.jd_text)
        if not key:
            continue
        if key in seen:
            problems.append(f"{case.id}: the same text as {seen[key]}")
        else:
            seen[key] = case.id
    return problems


def _gap_problems(cases: Sequence[Case]) -> list[str]:
    """What makes a gap set usable: no candidate and JD pair used twice (a copy made to save
    time hides a weak case)."""
    mine = [c for c in cases if isinstance(c, GapCase)]
    problems: list[str] = []
    seen: dict[str, str] = {}
    for case in mine:
        key = _same_text(case.input.model_dump_json(exclude={"role_family"}))
        if key in seen:
            problems.append(
                f"{case.id}: the same candidate and JD skills as {seen[key]}"
            )
        else:
            seen[key] = case.id
    return problems


def _answer_problems(cases: Sequence[Case]) -> list[str]:
    """What makes an answer set usable: no company, role and pages used twice (a copy made
    to save time hides a weak case)."""
    mine = [c for c in cases if isinstance(c, AnswerCase)]
    problems: list[str] = []
    seen: dict[str, str] = {}
    for case in mine:
        key = _same_text(case.input.model_dump_json(exclude={"role_family"}))
        if key in seen:
            problems.append(f"{case.id}: the same input as {seen[key]}")
        else:
            seen[key] = case.id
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
