"""A profile a candidate declares when they have no resume yet (Phase 9, task 10).

A fresher or a career changer may have nothing to upload. They type what they know: their
skills, the years of work that count, their education and any certificates. This module
turns that into the same `parsed_data` shape a parsed resume has, so the ATS check, the
skill gap and the learning plan read it without knowing the difference. The one mark of
the difference is `source`: "declared" here, and no key (read as "resume") on a parsed
resume.

Everything the candidate types is cleaned here, because it goes into prompts later. Text
is kept as plain text: control characters are replaced by spaces, runs of white space are
folded, and every field has a length and a count limit. Nothing is guessed, renamed or
added: the profile holds what the candidate typed and nothing else.
"""

import math
import unicodedata
from typing import Any

# What `source` says. A parsed resume has no `source` key and counts as RESUME.
DECLARED = "declared"
RESUME = "resume"

MAX_SKILLS = 40
MAX_SKILL_CHARS = 60
MAX_CERTIFICATIONS = 20
MAX_CERTIFICATION_CHARS = 100
MAX_EDUCATION = 5
MAX_TEXT_CHARS = 100  # a name, an institution, a degree, a field of study
MAX_EXPERIENCE_YEARS = 60

# What the list shows for a declared profile that has no name
DEFAULT_NAME = "Profile without a resume"

EDUCATION_KEYS = ("institution", "degree", "field")


class DeclaredProfileError(ValueError):
    """The profile cannot be built; `field` names the part the candidate must fix."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field
        self.message = message


def clean_text(value: Any, limit: int) -> str | None:
    """One line of plain text, at most `limit` characters; None when nothing is left."""
    if not isinstance(value, str):
        return None
    # Control and format characters (new lines, tabs, zero-width marks, bidi controls)
    # become spaces; the folding below then turns every run of them into one space.
    plain = "".join(
        " " if unicodedata.category(char).startswith("C") else char for char in value
    )
    folded = " ".join(plain.split())
    return folded[:limit].strip() or None


def clean_list(value: Any, *, item_chars: int, max_items: int) -> list[str]:
    """Clean strings, drop the empty ones and repeats (any case), keep the first few."""
    if not isinstance(value, (list, tuple)):
        return []
    kept: list[str] = []
    seen: set[str] = set()
    for item in value:
        text = clean_text(item, item_chars)
        if text is None or text.casefold() in seen:
            continue
        seen.add(text.casefold())
        kept.append(text)
        if len(kept) >= max_items:
            break
    return kept


def clean_years(value: Any) -> float:
    """Years of experience as a number from 0 to 60, with one decimal. Else 0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    if math.isnan(value) or math.isinf(value):
        return 0.0
    years = round(min(max(float(value), 0.0), float(MAX_EXPERIENCE_YEARS)), 1)
    return years + 0.0  # turns -0.0 into 0.0


def clean_education(value: Any) -> list[dict[str, Any]]:
    """Education entries in the shape the resume parser produces; empty entries dropped."""
    if not isinstance(value, (list, tuple)):
        return []
    entries: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        entry: dict[str, Any] = {
            key: clean_text(item.get(key), MAX_TEXT_CHARS) for key in EDUCATION_KEYS
        }
        if not any(entry.values()):
            continue
        entries.append({**entry, "start_date": None, "end_date": None, "gpa": None})
        if len(entries) >= MAX_EDUCATION:
            break
    return entries


def source_of(parsed_data: Any) -> str:
    """DECLARED for a declared profile, RESUME for anything else."""
    if isinstance(parsed_data, dict) and parsed_data.get("source") == DECLARED:
        return DECLARED
    return RESUME


def build_parsed_data(
    *,
    skills: Any,
    name: Any = None,
    experience_years: Any = 0,
    education: Any = None,
    certifications: Any = None,
) -> dict[str, Any]:
    """The `parsed_data` of a declared profile, with the same keys as a parsed resume.

    Raises DeclaredProfileError when no skill is left after cleaning, because the skill
    gap has nothing to compare without at least one.
    """
    clean_skills = clean_list(skills, item_chars=MAX_SKILL_CHARS, max_items=MAX_SKILLS)
    if not clean_skills:
        raise DeclaredProfileError("skills", "Add at least one skill.")
    return {
        "name": clean_text(name, MAX_TEXT_CHARS),
        "email": None,
        "phone": None,
        "location": None,
        "linkedin": None,
        "github": None,
        "summary": None,
        "skills": clean_skills,
        "experience_years": clean_years(experience_years),
        "experience": [],
        "education": clean_education(education),
        "projects": [],
        "certifications": clean_list(
            certifications,
            item_chars=MAX_CERTIFICATION_CHARS,
            max_items=MAX_CERTIFICATIONS,
        ),
        "source": DECLARED,
    }
