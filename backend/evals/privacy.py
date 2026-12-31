"""Find personal data in a golden set, so a real person never ends up in one.

The rule of every golden set is "synthetic data only": invented people, invented
companies, text we wrote. Until now that was a sentence. This file turns the part of it
that a pattern can find into a check:

    - an email address (unless it is on a reserved example domain),
    - a phone number (unless it is in a reserved fictional range),
    - an ID number: a PAN, a US social security number, a 12-digit Aadhaar number,
    - a link to a person's profile (LinkedIn, GitHub, X, Instagram, Facebook),
    - a secret: an API key, a bearer token, a password or token in a link.

What it cannot find is a real NAME, or a story that is true of a real person. For those
the rules in `docs/architecture/evaluation.md` (Decision 6) and the manual check apply.

Reserved values are allowed, because a resume parser has to be tested on resumes that have
an email and a phone number. They are the values that cannot belong to a real person:

    emails    example.com, example.org, example.net (and their subdomains), and the
              names ending in .example, .invalid, .test or .localhost (RFC 2606)
    phones    US 555-0100 to 555-0199, UK 07700 900000 to 07700 900999 (the ranges set
              aside for fiction); another country's range is added to RESERVED_PHONES
              on purpose, like a tag to ALLOWED_TAGS
    profiles  a link whose name starts with "example", such as linkedin.com/in/example-jane

Every string value of every case is looked at, whatever the case format is (the skills set
has its own). Keys are not. A number that is written as a JSON number is looked at as text.

A finding names the file, the line, the field and the kind, and shows only the first two
characters of what was found: the report goes to a screen or a CI log, and must not repeat
the data it is about.

Run from backend/:

    python -m evals.privacy                     # every golden set
    python -m evals.privacy --file my_draft.jsonl   # one file, wherever it is

Exit 0: nothing found. 1: something was found, or a file cannot be read. 2: bad arguments.
Nothing here uses the network, a key or a model.
"""

import argparse
import json
import re
import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from evals.freeze import DATASETS_DIR, dataset_files, key_of

# Names that cannot belong to a real person (RFC 2606). A domain matches when it is the
# name itself or ends with "." and the name, so "mail.example.org" does, "notexample.org"
# does not.
RESERVED_DOMAINS = (
    "example.com",
    "example.org",
    "example.net",
    "example",
    "invalid",
    "test",
    "localhost",
)

# Phone numbers written for fiction, as a pattern for the digits only (no spaces, no "+").
# A number matches when its digits do, with or without the country code.
RESERVED_PHONES = (
    re.compile(r"^1?\d{3}55501\d{2}$"),  # US: any area code, 555-0100 to 555-0199
    re.compile(r"^(?:44|0)?7700900\d{3}$"),  # UK: 07700 900000 to 07700 900999
)

# A profile name starting with this is a made-up one.
RESERVED_PROFILE_PREFIX = "example"

# The first part of a social link that is a page of the site, not a person.
_NOT_A_PROFILE = {
    "share",
    "sharer",
    "intent",
    "home",
    "i",
    "hashtag",
    "search",
    "login",
    "explore",
    "pages",
    "groups",
    "events",
    "about",
}

_SECRETS = (
    re.compile(
        r"\b(?:sk|gsk|ls|ghp|gho|xox[abp])[-_][A-Za-z0-9_\-]{16,}|\bAKIA[0-9A-Z]{16}\b"
    ),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{16,}"),
    re.compile(
        r"(?i)[?&](?:token|access_token|api_key|apikey|key|secret|password|sig"
        r"|signature)=[^&\s#]+"
    ),
    re.compile(r"\bhttps?://[^\s/@:]+:[^\s/@]+@"),
)
_EMAIL = re.compile(
    r"[A-Za-z0-9._%+\-]+@([A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,})"
)
_LINKEDIN = re.compile(
    r"(?i)\b(?:[a-z0-9\-]+\.)?linkedin\.com/(?:in|pub)/([A-Za-z0-9_%.\-]+)"
)
_SOCIAL = re.compile(
    r"(?i)\b(?:www\.)?(github\.com|twitter\.com|x\.com|instagram\.com|facebook\.com)"
    r"/([A-Za-z0-9_.\-]+)(/[^\s]*)?"
)
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_AADHAAR = re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b")
_PHONE = re.compile(r"(?<!\w)\+?\d[\d\s().\-]{7,}\d(?!\w)")
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_YEAR = re.compile(r"^(?:19|20)\d{2}$")
_MIN_PHONE_DIGITS = 9


@dataclass(frozen=True)
class Finding:
    """One thing that looks like personal data."""

    kind: str  # "email", "phone", "id-number", "profile-link" or "secret"
    shown: str  # the first two characters, then stars


@dataclass
class Report:
    """What a scan looked at and what it found. Each problem is one printable line."""

    files: int
    cases: int
    problems: list[str]


def mask(text: str) -> str:
    """The first two characters of `text` and stars for the rest (at most six)."""
    if len(text) <= 2:
        return "**"
    return text[:2] + "*" * min(len(text) - 2, 6)


def _reserved_domain(domain: str) -> bool:
    domain = domain.lower()
    return any(domain == d or domain.endswith("." + d) for d in RESERVED_DOMAINS)


def _reserved_phone(text: str) -> bool:
    digits = re.sub(r"\D", "", text)
    return any(p.match(digits) for p in RESERVED_PHONES)


def _only_years(text: str) -> bool:
    """True for text such as '2018 - 2020 - 2022': every group of digits is a year."""
    return all(_YEAR.match(g) for g in re.findall(r"\d+", text))


def _overlaps(span: tuple[int, int], taken: list[tuple[int, int]]) -> bool:
    return any(span[0] < end and start < span[1] for start, end in taken)


def scan_text(text: str) -> list[Finding]:
    """Everything in one string that looks like personal data. Reserved values pass."""
    findings: list[Finding] = []
    taken: list[tuple[int, int]] = []

    def note(kind: str, match: re.Match[str], *, report: bool = True) -> None:
        taken.append(match.span())
        if report:
            findings.append(Finding(kind, mask(match.group(0))))

    for pattern in _SECRETS:
        for m in pattern.finditer(text):
            note("secret", m)
    for m in _EMAIL.finditer(text):
        if _overlaps(m.span(), taken):  # the "user:pass@host" part of a link
            continue
        note("email", m, report=not _reserved_domain(m.group(1)))
    for m in _LINKEDIN.finditer(text):
        name = m.group(1).lower()
        note("profile-link", m, report=not name.startswith(RESERVED_PROFILE_PREFIX))
    for m in _SOCIAL.finditer(text):
        host, name, rest = m.group(1).lower(), m.group(2).lower(), m.group(3) or ""
        has_repo = host == "github.com" and rest.strip("/") != ""
        fine = (
            name.startswith(RESERVED_PROFILE_PREFIX)
            or name in _NOT_A_PROFILE
            or has_repo
        )
        note("profile-link", m, report=not fine)
    for pattern in (_PAN, _SSN, _AADHAAR):
        for m in pattern.finditer(text):
            if not _overlaps(m.span(), taken):
                note("id-number", m)

    # Dates such as 2026-12-20 look like numbers with dashes. Hide them from the phone scan,
    # with a character that is not part of a number, so a date never joins two groups of digits.
    dateless = _ISO_DATE.sub(lambda m: "#" * len(m.group(0)), text)
    for m in _PHONE.finditer(dateless):
        digits = sum(ch.isdigit() for ch in m.group(0))
        if digits < _MIN_PHONE_DIGITS or _overlaps(m.span(), taken):
            continue
        if _only_years(m.group(0)):
            continue
        note("phone", m, report=not _reserved_phone(m.group(0)))
    return findings


def _strings(value: Any, where: str = "") -> Iterator[tuple[str, str]]:
    """Every piece of text in a JSON value, with the path to it (`input.resume[0].email`)."""
    if isinstance(value, str):
        yield where, value
    elif isinstance(value, bool) or value is None:
        return
    elif isinstance(value, int):
        yield where, str(value)
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _strings(item, f"{where}.{key}" if where else str(key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _strings(item, f"{where}[{index}]")


def scan_value(value: Any) -> list[tuple[str, Finding]]:
    """The findings in a JSON value, each with the path of the field it was found in."""
    found: list[tuple[str, Finding]] = []
    for where, text in _strings(value):
        found.extend((where or "(line)", f) for f in scan_text(text))
    return found


def scan_file(path: Path, label: str | None = None) -> Report:
    """Scan one JSONL file. A line that is not JSON is scanned as plain text."""
    label = label or path.name
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return Report(0, 0, [f"{label}: cannot read ({exc.strerror or exc})"])

    cases = 0
    problems: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        cases += 1
        try:
            parsed: Any = json.loads(line)
        except json.JSONDecodeError:
            parsed = line
        for where, finding in scan_value(parsed):
            problems.append(
                f"{label}:{number}: {where}: {finding.kind} ({finding.shown})"
            )
    return Report(1, cases, problems)


def scan_directory(directory: Path = DATASETS_DIR) -> Report:
    """Scan every dataset file under the datasets folder."""
    total = Report(0, 0, [])
    for path in dataset_files(directory):
        report = scan_file(path, key_of(path, directory))
        total.files += report.files
        total.cases += report.cases
        total.problems.extend(report.problems)
    return total


def refusal_lines(label: str, problems: Sequence[str], *, shown: int = 5) -> list[str]:
    """The lines of a refusal (freezing or uploading a set): one sentence and the first
    findings. Empty when there are none."""
    if not problems:
        return []
    lines = [
        f"{label} holds {len(problems)} thing(s) that look like personal data. A golden "
        "set holds invented data only: replace each with an invented value or a "
        "reserved one. `python -m evals.privacy` lists them all."
    ]
    lines.extend(problems[:shown])
    if len(problems) > shown:
        lines.append(f"... and {len(problems) - shown} more")
    return lines


def describe(report: Report) -> str:
    """The text printed for a report."""
    if not report.problems:
        return (
            f"No personal data found in {report.files} file(s), "
            f"{report.cases} case(s)."
        )
    lines = [f"{len(report.problems)} thing(s) that look like personal data:"]
    lines.extend(f"  {p}" for p in report.problems)
    lines.append(
        "A golden set holds invented data only. Replace each with an invented value, "
        "or a reserved one (see the top of evals/privacy.py)."
    )
    return "\n".join(lines)


def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.privacy",
        description="Look for personal data in the golden sets.",
    )
    parser.add_argument(
        "--file", type=Path, help="scan this one file instead of every golden set"
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    directory: Path = DATASETS_DIR,
    printer: Callable[[str], None] = print,
) -> int:
    """Exit 0: nothing found. 1: something found or a file unreadable. 2: bad arguments."""
    args = _make_parser().parse_args(argv)
    report = scan_file(args.file) if args.file else scan_directory(directory)
    printer(describe(report))
    return 1 if report.problems else 0


if __name__ == "__main__":
    sys.exit(main())
