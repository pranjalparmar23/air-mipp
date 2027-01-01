"""Score one ATS answer, and the checks across several answers (Phase 10, task 7).

`ATSAgent.analyze(resume_data, jd_data)` returns a dict: `ats_score` (0 to 100), the matching
and missing keywords, the formatting issues, the recommendations and a summary. This file is
the scoring of that answer. It is pure code: no model, no network, no database. It reads plain
dicts, so it does not depend on the case format (`evals/cases.py`).

The prompt (`app/llm/prompts/ats_prompts.py`) fixes the score as a sum of five parts. Three of
them can be worked out from the inputs, and two cannot:

    skills        40   matched required skills / required skills * 40. A person says which
                       required skills the resume has (`matched_required`); with no required
                       skills the model scores it from the duties, so it is anything from 0 to 40.
    experience    20   20 if the resume's years reach the JD's minimum, 10 if they are within
                       one year of it, else 0. Worked out from the two numbers.
    title         15   0, 8 or 15: a judgement, so anything from 0 to 15.
    domain        15   a judgement, so anything from 0 to 15.
    formatting    10   10 or 5 for a resume (never 0), so 5 to 10.

A profile the candidate typed because they have no resume (`source: "declared"`) leaves out the
title and the formatting, and the other three are scaled to 100: round(sum * 100 / 75).

What the numbers mean, and what they cannot say:

- **The rubric bounds are the lowest and highest score the prompt allows** for a case, given
  which required skills the resume has and the years. A score outside them means the model did
  not follow its own rubric (for example, 90 for a resume with one of five required skills). They
  are not the right score: inside them there are up to 35 points of judgement.
- **A keyword that the resume does not hold is invented.** A matching keyword must be a skill of
  the resume (the same label, by the skills taxonomy's rule) or a whole-word part of some text
  in it. A missing keyword must come from the JD. A keyword in both lists, or a missing keyword
  that the resume lists among its skills, is a contradiction. Nothing here says whether the
  lists are complete.
- **Adding a required skill that the resume lacks must not lower the score.** `add_missing_skill`
  makes that second resume, and `never_lowers` compares the two scores. The model's own noise
  can show as a drop, so a drop is read against the spread of a repeat (`spread`).
- **The feedback is checked by rules only:** a summary, recommendations that are not the empty
  advice the prompt forbids ("improve your resume"), not repeated, at least one of which names a
  missing skill, and for a declared profile no advice about layout. Whether a recommendation is
  good is a judgement that needs a judge compared with people (Decision 1).

Nothing here is a pass mark. The suite decides what to do with the numbers.
"""

import copy
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.services.declared_profile import DECLARED
from app.skills.normalise import normalise_label
from evals.resume_scoring import tidy

SKILLS_POINTS = 40
EXPERIENCE_POINTS = 20
TITLE_POINTS = 15
DOMAIN_POINTS = 15
FORMATTING_MIN = 5
FORMATTING_MAX = 10
DECLARED_TOTAL = SKILLS_POINTS + EXPERIENCE_POINTS + DOMAIN_POINTS  # 75: scaled to 100

# Advice with nothing in it. The prompt forbids it ("not 'improve your resume'"). A
# recommendation is empty when it begins with one of these and is short.
GENERIC_ADVICE = (
    "improve your resume",
    "improve your cv",
    "update your resume",
    "update your cv",
    "make your resume better",
    "tailor your resume",
    "optimize your resume",
    "optimise your resume",
    "add more keywords",
)
GENERIC_MAX_WORDS = 8

# Words that show advice about the layout of a resume, which a declared profile does not have.
LAYOUT_ADVICE = (
    "contact details",
    "contact information",
    "dates",
    "section",
    "sections",
)


# ── the inputs ───────────────────────────────────────────────


def is_declared(resume: Any) -> bool:
    """Is this the profile a candidate typed, not a parsed resume?"""
    return isinstance(resume, Mapping) and resume.get("source") == DECLARED


def _texts(value: Any) -> list[str]:
    """Every text in a value, at any depth (keys are not read)."""
    if isinstance(value, Mapping):
        return [text for item in value.values() for text in _texts(item)]
    if isinstance(value, (list, tuple)):
        return [text for item in value for text in _texts(item)]
    if isinstance(value, str) and value.strip():
        return [value]
    return []


def _names(value: Any) -> list[str]:
    """The texts of a list that hold something, as a list of names."""
    if not isinstance(value, (list, tuple)):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _years(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _key(text: str) -> str:
    return normalise_label(text)


def _required(jd: Any) -> list[str]:
    """The JD's required skills, each once (the same label counts once), in order."""
    if not isinstance(jd, Mapping):
        return []
    seen: set[str] = set()
    result: list[str] = []
    for skill in _names(jd.get("skills_required")):
        key = _key(skill)
        if key and key not in seen:
            seen.add(key)
            result.append(skill)
    return result


def matched_count(required: Sequence[str], matched: Sequence[str]) -> int:
    """How many of the required skills are among the matched ones (by the taxonomy's rule).
    A matched skill that is not required counts for nothing."""
    have = {_key(m) for m in matched if isinstance(m, str)}
    return sum(1 for skill in required if _key(skill) in have)


# ── the rubric ───────────────────────────────────────────────


def skills_points(jd: Any, matched_required: Sequence[str]) -> tuple[float, float]:
    """The lowest and highest points for skills. With no required skills it is a judgement,
    so 0 to 40."""
    required = _required(jd)
    if not required:
        return (0.0, float(SKILLS_POINTS))
    points = SKILLS_POINTS * matched_count(required, matched_required) / len(required)
    return (points, points)


def experience_points(resume: Any, jd: Any) -> tuple[int, int]:
    """The lowest and highest points for experience. 20 when the resume's years reach the JD's
    minimum, 10 when they are within one year of it, else 0. With no minimum in the JD the
    prompt gives no rule, so 0 to 20. A resume with no number of years has 0."""
    need = _years(jd.get("experience_years_min")) if isinstance(jd, Mapping) else None
    if need is None:
        return (0, EXPERIENCE_POINTS)
    years = (
        _years(resume.get("experience_years")) if isinstance(resume, Mapping) else None
    )
    have = years or 0.0
    if have >= need:
        points = EXPERIENCE_POINTS
    elif need - have <= 1:
        points = EXPERIENCE_POINTS // 2
    else:
        points = 0
    return (points, points)


def _whole(value: float) -> float:
    return round(value, 6)


def rubric_bounds(
    resume: Any, jd: Any, matched_required: Sequence[str]
) -> tuple[int, int]:
    """The lowest and highest `ats_score` that the rubric allows, whole numbers within 0 to 100.

    A resume: skills + experience + formatting (5 to 10) + title (0 to 15) + domain (0 to 15).
    A declared profile: (skills + experience + domain) * 100 / 75, with no title and no
    formatting. The lowest is rounded down and the highest up, so the score the model rounds
    to the nearest whole number is always inside.
    """
    skills_low, skills_high = skills_points(jd, matched_required)
    exp_low, exp_high = experience_points(resume, jd)
    if is_declared(resume):
        low = (skills_low + exp_low) * 100 / DECLARED_TOTAL
        high = (skills_high + exp_high + DOMAIN_POINTS) * 100 / DECLARED_TOTAL
    else:
        low = skills_low + exp_low + FORMATTING_MIN
        high = skills_high + exp_high + TITLE_POINTS + DOMAIN_POINTS + FORMATTING_MAX
    return (
        max(0, math.floor(_whole(low))),
        min(100, math.ceil(_whole(high))),
    )


def fits_rubric(score_min: float, score_max: float, bounds: tuple[int, int]) -> bool:
    """Is a labelled score range inside what the rubric allows?"""
    return bounds[0] <= score_min <= score_max <= bounds[1]


def within(score: Any, low: float, high: float, slack: float = 0) -> bool:
    """Is a score (a whole number, not a flag) from `low` to `high`, with `slack` points to
    spare at each end? A score that is not a number is never inside."""
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        return False
    return low - slack <= score <= high + slack


# ── one answer ───────────────────────────────────────────────


def answer_failed(answer: Any) -> bool:
    """Did the agent report that it could not score (`_parse_error`)? Anything that is not a
    dict counts too, because nothing can be read from it."""
    return not isinstance(answer, Mapping) or bool(answer.get("_parse_error"))


def call_failed(answer: Any) -> bool:
    """Did the model call itself fail? The agent gives a failed call an `_error_reason`, and
    an answer it could not read has none. The empty input it turns away itself is not a failed
    call."""
    if not isinstance(answer, Mapping) or not answer.get("_parse_error"):
        return False
    reason = answer.get("_error_reason")
    return isinstance(reason, str) and bool(reason.strip()) and reason != "empty_input"


def answer_score(answer: Any) -> int | None:
    """The score of an answer that was read, or None (a failed answer has no score: the
    fallback's 0 is not a score)."""
    if answer_failed(answer):
        return None
    score = answer.get("ats_score")
    if isinstance(score, bool) or not isinstance(score, int):
        return None
    return score


def _term_in(term: Any, strings: Sequence[str]) -> bool:
    """Is the term a whole-word part of one of the texts (tidied: case, accents and symbols
    do not matter)?"""
    wanted = tidy(term)
    if not wanted:
        return False
    return any(f" {wanted} " in f" {tidy(text)} " for text in strings)


def _is_skill(term: str, skills: Sequence[str]) -> bool:
    key = _key(term)
    return bool(key) and any(_key(skill) == key for skill in skills)


@dataclass(frozen=True)
class KeywordProblems:
    """What is wrong with the keyword lists of one answer.

    invented       matching keywords that the resume does not hold.
    not_in_jd      missing keywords that the JD does not hold.
    contradictory  keywords in both lists, and missing keywords that the resume lists as skills.
    """

    invented: tuple[str, ...] = ()
    not_in_jd: tuple[str, ...] = ()
    contradictory: tuple[str, ...] = ()

    @property
    def any(self) -> bool:
        return bool(self.invented or self.not_in_jd or self.contradictory)


def keyword_problems(answer: Any, resume: Any, jd: Any) -> KeywordProblems:
    """Check the answer's `matching_keywords` and `missing_keywords` against the two inputs."""
    if not isinstance(answer, Mapping):
        return KeywordProblems()
    resume_texts = _texts(resume)
    resume_skills = _names(resume.get("skills")) if isinstance(resume, Mapping) else []
    jd_texts = _texts(jd)
    matching = _names(answer.get("matching_keywords"))
    missing = _names(answer.get("missing_keywords"))

    invented = tuple(
        word
        for word in matching
        if not _is_skill(word, resume_skills) and not _term_in(word, resume_texts)
    )
    not_in_jd = tuple(word for word in missing if not _term_in(word, jd_texts))
    matching_keys = {_key(word) for word in matching}
    both = [word for word in missing if _key(word) in matching_keys]
    held = [
        word for word in missing if word not in both and _is_skill(word, resume_skills)
    ]
    return KeywordProblems(invented, not_in_jd, tuple(both + held))


# ── the feedback ─────────────────────────────────────────────


def _is_generic(recommendation: str) -> bool:
    text = tidy(recommendation)
    if len(text.split()) > GENERIC_MAX_WORDS:
        return False
    return any(text.startswith(phrase) for phrase in GENERIC_ADVICE)


def feedback_problems(
    answer: Any, *, missing: Sequence[str] = (), declared: bool = False
) -> tuple[str, ...]:
    """What is wrong with the summary and the recommendations, by the rules of the prompt.

    `missing` are the required skills that the resume lacks (from the labels); when there are
    some, at least one recommendation must name one. With `declared`, no recommendation may
    advise on layout and the summary must say that the score is based on the skills.
    """
    if not isinstance(answer, Mapping):
        return ("no answer",)
    problems: list[str] = []
    summary = answer.get("summary")
    has_summary = isinstance(summary, str) and bool(summary.strip())
    if not has_summary:
        problems.append("no summary")
    recommendations = _names(answer.get("recommendations"))
    if not recommendations:
        problems.append("no recommendations")
    else:
        empty = [r for r in recommendations if _is_generic(r)]
        if empty:
            problems.append(f"{len(empty)} empty recommendation(s)")
        tidy_list = [tidy(r) for r in recommendations]
        if len(set(tidy_list)) != len(tidy_list):
            problems.append("a recommendation is repeated")
        if missing and not any(_term_in(skill, recommendations) for skill in missing):
            problems.append("no recommendation names a missing skill")
        if declared and any(_term_in(word, recommendations) for word in LAYOUT_ADVICE):
            problems.append("layout advice for a declared profile")
    if declared and has_summary and not _term_in("skills", [summary]):
        problems.append("the summary does not say it is based on skills")
    return tuple(problems)


# ── across answers ───────────────────────────────────────────


def add_missing_skill(
    resume: Any, jd: Any, matched_required: Sequence[str]
) -> tuple[dict[str, Any], str] | None:
    """The same resume with one more skill: the first required skill (in the JD's order) that
    the resume lacks. Returns the new resume (a copy; the first is not changed) and the skill,
    or None when the resume already has every required skill (or the JD lists none)."""
    if not isinstance(resume, Mapping):
        return None
    have = {_key(m) for m in matched_required if isinstance(m, str)}
    for skill in _required(jd):
        if _key(skill) not in have:
            variant = copy.deepcopy(dict(resume))
            skills = variant.get("skills")
            variant["skills"] = (skills if isinstance(skills, list) else []) + [skill]
            return variant, skill
    return None


def score_change(base: Any, variant: Any) -> int | None:
    """The variant's score minus the base's, or None when either answer has no score."""
    first, second = answer_score(base), answer_score(variant)
    if first is None or second is None:
        return None
    return second - first


def never_lowers(base: Any, variant: Any, slack: int = 0) -> bool | None:
    """Did adding the skill leave the score as high, with `slack` points to spare? None when
    either answer has no score (nothing can be said)."""
    change = score_change(base, variant)
    return None if change is None else change >= -slack


def spread(answers: Sequence[Any]) -> int | None:
    """The highest score minus the lowest among the answers that have one, or None when fewer
    than two do."""
    scores = [s for s in (answer_score(a) for a in answers) if s is not None]
    if len(scores) < 2:
        return None
    return max(scores) - min(scores)


# ── one case ─────────────────────────────────────────────────


@dataclass(frozen=True)
class AtsScores:
    """Every number for one answer.

    failed         the agent could not score (an unreadable answer or a failed call)
    score          the score, or None when failed
    in_range       the score is in the labelled range (False when failed)
    bounds         the lowest and highest score the rubric allows for this case
    in_rubric      the score is inside those bounds (False when failed)
    keywords       the problems of the keyword lists
    feedback       the problems of the summary and the recommendations
    """

    failed: bool
    score: int | None
    in_range: bool
    bounds: tuple[int, int]
    in_rubric: bool
    keywords: KeywordProblems
    feedback: tuple[str, ...]


def _number(expected: Mapping[str, Any], key: str) -> float:
    value = expected.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{key} must be a number")
    return float(value)


def score_answer(
    answer: Any, resume: Any, jd: Any, expected: Mapping[str, Any]
) -> AtsScores:
    """Score one answer against the case's labels.

    `expected` has `matched_required` (a list of the required skills the resume has),
    `score_min` and `score_max`.
    """
    matched = _names(expected.get("matched_required"))
    low, high = _number(expected, "score_min"), _number(expected, "score_max")
    bounds = rubric_bounds(resume, jd, matched)
    failed = answer_failed(answer)
    score = answer_score(answer)
    declared = is_declared(resume)
    required = _required(jd)
    have = {_key(m) for m in matched}
    missing = [skill for skill in required if _key(skill) not in have]
    return AtsScores(
        failed=failed,
        score=score,
        in_range=not failed and within(score, low, high),
        bounds=bounds,
        in_rubric=not failed and within(score, bounds[0], bounds[1]),
        keywords=KeywordProblems() if failed else keyword_problems(answer, resume, jd),
        feedback=(
            ("no answer",)
            if failed
            else feedback_problems(answer, missing=missing, declared=declared)
        ),
    )
