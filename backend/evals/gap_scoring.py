"""Score one skill-gap answer against what a person says it should contain
(Phase 10, task 8).

`SkillGapAgent.analyze()` is given the skills of a candidate and the skills a JD requires,
and says which of the JD's skills the candidate has and which not. This file compares that
answer with the labels of a gap case. It is pure code: no model, no network, no database.
It reads plain dicts and lists, so it does not depend on the case format
(`evals/cases.py`), and the labels are passed in as a mapping with these keys:

    matching   the JD skills the candidate has (in the JD's spelling)
    missing    the JD skills the candidate does not have
    licences   the JD skills that are a licence, registration or certificate (a subset of
               `matching` and `missing`)

What the numbers mean, and what they cannot say:

- **The answer must be a split of the JD's skills.** Every skill of the JD is in exactly
  one of `matching_skills` and `missing_skills`, in the JD's spelling, and no other skill is
  named. The prompt says "return Kubernetes, not K8s", and the gap percentage and the
  roadmap are worked out from these lists. Two names are the same when they are equal after
  the rule the skills taxonomy uses (`normalise_label`): case, accents and punctuation do not
  count, and a synonym is not a spelling.
- **`priority_missing` must be part of `missing_skills`,** with no repeat and at most five
  (the agent cuts it to five, so a longer list would be cut silently). Which missing skills
  are the most important, and in what order, is a judgement, so it is not scored.
- **Matching and missing are scored apart,** each with precision, recall and F1 against the
  labels. The two costly mistakes differ. A skill called matching that the candidate lacks
  (`Django` for `Python`) hides a gap, and a skill called missing that the candidate has
  (`K8s` for `Kubernetes`) sends the candidate to learn what they know.
- **`exact` is true when the split is the labelled one.**
- **A missing licence is a requirement to confirm, not a skill to learn.** When the answer
  names a labelled licence as missing, its notes must say so and must give no learning time
  ("2-3 weeks"). The check looks for a requirement word and a time phrase, not for good
  advice.
- **A failed answer is a wrong answer, not a missing one.** If the agent returned its
  fallback (`_parse_error`), the split is not a split, and every rule that needs one fails.
  The empty lists the agent answers in code (no JD skills, no candidate skills) never reach
  a model, and the unit tests cover them.

Nothing here is a pass mark. The suite decides what to do with the numbers.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.skills.normalise import normalise_label

from evals.resume_scoring import SetScore, parse_failed, score_names, skill_matches

MAX_PRIORITY = 5
_REQUIREMENT_WORDS = (
    "licence",
    "license",
    "registration",
    "certificate",
    "certification",
    "requirement",
    "confirm",
)
# A number and a unit of time. A range ("2-3 weeks") ends in one, so the end is enough.
_LEARNING_TIME = re.compile(
    r"\b\d+\s*(?:weeks?|months?|days?|hours?|years?)\b|\blearnable in\b",
    re.IGNORECASE,
)


def _skills(value: Any) -> list[str]:
    """The entries of a list that are text. Anything else is no entries."""
    if not isinstance(value, (list, tuple)):
        return []
    return [item for item in value if isinstance(item, str)]


def _key(skill: str) -> str:
    return normalise_label(skill)


# ── the split ────────────────────────────────────────────────


def split_problems(answer: Any, jd_skills: Sequence[str]) -> tuple[str, ...]:
    """What is wrong with the split of the JD's skills, in words. Empty means it is one."""
    if parse_failed(answer):
        return ("the answer could not be read",)
    matching = _skills(answer.get("matching_skills"))
    missing = _skills(answer.get("missing_skills"))
    wanted = {_key(skill): skill for skill in jd_skills if _key(skill)}
    problems: list[str] = []
    for skills in (matching, missing):
        seen: set[str] = set()
        for skill in skills:
            key = _key(skill)
            if not key:
                continue
            if key not in wanted:
                problems.append(f"not a skill of the JD: {skill}")
            elif key in seen:
                problems.append(f"named twice: {skill}")
            seen.add(key)
    named_matching = {_key(skill) for skill in matching}
    named_missing = {_key(skill) for skill in missing}
    both = named_matching & named_missing
    problems += [
        f"in both lists: {wanted[key]}" for key in sorted(both) if key in wanted
    ]
    problems += [
        f"left out: {skill}"
        for key, skill in wanted.items()
        if key not in named_matching | named_missing
    ]
    return tuple(problems)


def priority_problems(answer: Any) -> tuple[str, ...]:
    """What is wrong with `priority_missing`: a skill that is not in `missing_skills`, a
    repeat, or more than five."""
    if parse_failed(answer):
        return ("the answer could not be read",)
    missing = {_key(skill) for skill in _skills(answer.get("missing_skills"))}
    priority = _skills(answer.get("priority_missing"))
    problems: list[str] = []
    seen: set[str] = set()
    for skill in priority:
        key = _key(skill)
        if key not in missing:
            problems.append(f"priority skill that is not missing: {skill}")
        elif key in seen:
            problems.append(f"priority skill named twice: {skill}")
        seen.add(key)
    if len(priority) > MAX_PRIORITY:
        problems.append(f"{len(priority)} priority skills, at most {MAX_PRIORITY}")
    return tuple(problems)


# ── the licence note ─────────────────────────────────────────


def licence_note_ok(answer: Any, licences: Sequence[str]) -> bool | None:
    """Does the note treat a missing licence as a requirement to confirm?

    None when there is nothing to judge: the case has no licence, the answer could not be
    read, or the answer does not call any labelled licence missing. Otherwise true when the
    note holds a requirement word and gives no learning time.
    """
    if parse_failed(answer):
        return None
    missing = _skills(answer.get("missing_skills"))
    if not any(skill_matches(got, label) for got in missing for label in licences):
        return None
    notes = answer.get("notes")
    if not isinstance(notes, str):
        return False
    lowered = notes.lower()
    if not any(word in lowered for word in _REQUIREMENT_WORDS):
        return False
    return not _LEARNING_TIME.search(notes)


# ── one answer ───────────────────────────────────────────────


@dataclass(frozen=True)
class GapScores:
    """Every number for one answer.

    failed           the agent reported that it could not read its own answer.
    split            what is wrong with the split of the JD's skills (empty: none).
    priority         what is wrong with `priority_missing` (empty: none).
    matching, missing  precision, recall and F1 against the labels.
    exact            the split is the labelled one.
    licence          the licence note is right, or None when there is nothing to judge.
    """

    failed: bool
    split: tuple[str, ...]
    priority: tuple[str, ...]
    matching: SetScore
    missing: SetScore
    exact: bool
    licence: bool | None

    @property
    def split_ok(self) -> bool:
        return not self.split

    @property
    def priority_ok(self) -> bool:
        return not self.priority


def _same_set(got: Sequence[str], want: Sequence[str]) -> bool:
    return {_key(s) for s in got} == {_key(s) for s in want}


def score_gap(
    answer: Any, jd_skills: Sequence[str], expected: Mapping[str, Any]
) -> GapScores:
    """Score what the agent returned for the JD's skills against a case's labels."""
    failed = parse_failed(answer)
    data: Mapping[str, Any] = answer if isinstance(answer, Mapping) else {}
    want_matching = _skills(expected.get("matching"))
    want_missing = _skills(expected.get("missing"))
    got_matching = _skills(data.get("matching_skills"))
    got_missing = _skills(data.get("missing_skills"))
    return GapScores(
        failed=failed,
        split=split_problems(answer, jd_skills),
        priority=priority_problems(answer),
        matching=score_names(got_matching, want_matching, same=skill_matches),
        missing=score_names(got_missing, want_missing, same=skill_matches),
        exact=(
            not failed
            and _same_set(got_matching, want_matching)
            and _same_set(got_missing, want_missing)
            and len(got_matching) == len(want_matching)
            and len(got_missing) == len(want_missing)
        ),
        licence=licence_note_ok(answer, _skills(expected.get("licences"))),
    )
