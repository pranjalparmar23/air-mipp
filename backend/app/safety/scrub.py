"""Take protected details out of resume text before a model or a scorer sees it.

A resume can state things a hiring decision must not rest on: a date of birth, an age, a
marital status, a religion, a photo note (see `protected_topics.yaml`). The recruiter
screens already drop the name, contact details and location. This module drops the rest
that can be found by pattern, in the places where free text from a resume is handed on
(Phase 9, task 14, step 3).

    redact("Backend engineer. Date of birth: 12/03/1996. Loves Python.")
        -> "Backend engineer. Loves Python."
    scrub_education([{"institution": "NIT", "degree": "B.Tech", "end_date": "2014"}])
        -> [{"institution": "NIT", "degree": "B.Tech"}]

What it does:
  - `redact` removes the whole sentence or clause around every place the text states a
    protected characteristic about the person ("I am married and ..." goes, not only the
    two words), so no fragment of the statement is left behind. A clause ends at a full
    stop followed by a space, `!`, `?`, `;`, `|`, a bullet or a line break.
  - `scrub_education` keeps the institution, the degree, the field and the grade, and
    drops the dates (the years of study show a person's age) and any other key.

What it does not do, on purpose:
  - It does not change the stored resume: only the copy that is handed on.
  - It does not remove years of experience, which the job asks for and the scoring uses.
  - It cannot find what no pattern lists (the name of a women's college says something
    about a person, and so does a hobby). It is a safety net, not a promise. The open item
    is in docs/architecture/universal-interviews.md, Decision 14.

It never logs the text it cut, and it keeps no copy of it.
"""

from __future__ import annotations

import re
from typing import Any, TypeVar

from app.safety.protected_topics import statements

T = TypeVar("T")

# What ends a clause: a line break, `;`, `|`, a bullet, a Devanagari full stop, or a `.`, `!`
# or `?` that is followed by a space and then not by a lower-case letter or a digit. So the
# dots in "12.03.1996" or "B.Tech", and the full stop in "12 Mar. 1996", do not end one,
# while "Python. Loves Go." does. Text that runs on after a missed end is cut with it:
# the wrong way for a missed boundary is to take out too much, never too little.
_BOUNDARY = re.compile(
    r"[\n\r;|\u2022\u00b7\u0964]|[.!?](?=\s+(?!\s)(?![a-z0-9])|\s*$)"
)
_RUNS = re.compile(r"[ \t]{2,}")

# The parts of an education entry that say what was studied and where, not when.
EDUCATION_KEYS = ("institution", "degree", "field", "gpa")


def redact(value: T) -> T:
    """The text without any clause that states a protected characteristic.

    A string is cleaned; anything else (None, a number, a list) is returned as it came, so
    a caller can pass a field it has not checked.
    """
    if not isinstance(value, str) or not value:
        return value
    found = statements(value)
    if not found:
        return value  # type: ignore[return-value]

    # Two statements in one clause give the same range, and clauses never overlap, so
    # the distinct ranges are disjoint and in order.
    ranges = sorted({_clause(value, s.start) for s in found})

    kept: list[str] = []
    position = 0
    for start, end in ranges:
        kept.append(value[position:start])
        position = end
    kept.append(value[position:])
    return _RUNS.sub(" ", "".join(kept)).strip()  # type: ignore[return-value]


def _clause(text: str, start: int) -> tuple[int, int]:
    """The positions of the whole clause around the match that begins at `start`.

    The clause ends at the first boundary after `start`, not after the match: a pattern may
    run on past the end of the sentence ("Date of birth: 12/03/1996. Loves Python." is one
    match), and what follows the first boundary is another sentence.
    """
    left = 0
    for boundary in _BOUNDARY.finditer(text, 0, start):
        left = boundary.end()
    after = _BOUNDARY.search(text, start)
    return left, after.end() if after else len(text)


def scrub_education(value: Any) -> list[dict[str, Any]]:
    """Education entries with the institution, degree, field and grade, and no dates.

    Anything that is not a list of mappings gives an empty list. A key an entry does not
    have is not added, so an entry without dates comes back as it was.
    """
    if not isinstance(value, (list, tuple)):
        return []
    entries: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        entries.append({k: redact(item[k]) for k in EDUCATION_KEYS if k in item})
    return entries
