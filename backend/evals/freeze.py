"""Freeze a golden-set version, and check that a frozen version was never edited.

The rule of every golden set is: a published version is never edited. A change becomes
`v2`, with a line in the set's README. Until now that was only a habit. This file makes it
something a test can check.

Freezing records a fingerprint (a SHA-256 of the file) in `datasets/manifest.json`. The
check then fails when:

    - a frozen file no longer matches its fingerprint (somebody edited it),
    - a frozen file is gone,
    - a newer version of a set exists while an older one is not frozen (the older one was
      published, so it should have been frozen), or
    - the manifest itself is malformed.

A set is frozen only after a person has read its cases, so freezing refuses while any case
is still a `model-draft` (written by a model, not yet checked), and while any case holds
something that looks like personal data (`evals/privacy.py`). Nothing is frozen today: every
set is still an unchecked draft, so the manifest is empty.

How it works on a file:

    - The fingerprint is taken after line endings are made `\\n`, so a Windows checkout
      gives the same value as a Mac or Linux one.
    - It covers every `<folder>/<name>.v<N>.jsonl` under `datasets/`, whatever the case
      format is (the skills set has its own, so this file reads each line only as JSON).
    - Other files in a folder (READMEs, baselines, the ratings sheet) are not fingerprinted.

Run from backend/:

    python -m evals.freeze --check                       # is every frozen set unchanged?
    python -m evals.freeze --list                        # every set and whether it is frozen
    python -m evals.freeze --area retrieval              # freeze the latest retrieval set
    python -m evals.freeze --area retrieval --version 1
    python -m evals.freeze --file skills/mapping.v1.jsonl   # a set that is not an area

`--area` also checks the cases with the same rules as `python -m evals.cases`. The manifest
is written by this command only; do not edit it by hand. Nothing here uses the network, a
key or a model.
"""

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

DATASETS_DIR = Path(__file__).parent / "datasets"
MANIFEST_NAME = "manifest.json"
MANIFEST_NOTE = (
    "Fingerprints of frozen golden-set versions. Written by `python -m evals.freeze` and "
    "checked by tests/unit/evals/test_freeze.py. Do not edit by hand: a frozen version is "
    "never edited, a change becomes the next version."
)

_VERSION_FILE = re.compile(r"^(?P<name>[a-z0-9_-]+)\.v(?P<number>\d+)\.jsonl$")
_KEY = re.compile(r"^[a-z0-9_-]+/[a-z0-9_-]+\.v\d+\.jsonl$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ENTRY_KEYS = {"sha256", "cases", "frozen_on"}
_MANIFEST_KEYS = {"note", "frozen"}


class FreezeError(Exception):
    """A freeze was refused, or the manifest cannot be read. `problems` lists the reasons."""

    def __init__(self, problems: Sequence[str]):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


# ── fingerprints ─────────────────────────────────────────────────────────────────────


def fingerprint(path: Path) -> str:
    """The SHA-256 of the file's bytes, with Windows line endings read as `\\n`."""
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def key_of(path: Path, directory: Path = DATASETS_DIR) -> str:
    """The manifest key of a dataset file: its path under `datasets/`, with `/`."""
    try:
        return path.resolve().relative_to(directory.resolve()).as_posix()
    except ValueError as exc:
        raise FreezeError([f"{path} is not under {directory}"]) from exc


def dataset_files(directory: Path = DATASETS_DIR) -> list[Path]:
    """Every `<folder>/<name>.v<N>.jsonl` under the datasets folder, in a stable order."""
    found = [
        path
        for path in directory.glob("*/*.jsonl")
        if _VERSION_FILE.match(path.name) and path.is_file()
    ]
    return sorted(found, key=lambda p: (p.parent.name, _name(p), _number(p)))


def _name(path: Path) -> str:
    return _VERSION_FILE.match(path.name)["name"]  # type: ignore[index]


def _number(path: Path) -> int:
    return int(_VERSION_FILE.match(path.name)["number"])  # type: ignore[index]


def _case_lines(path: Path) -> list[dict[str, Any]]:
    """The cases of a file as plain dicts. Raises FreezeError for a line that is not one."""
    problems = []
    cases: list[dict[str, Any]] = []
    text = path.read_text(encoding="utf-8")
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"{path.name} line {number}: not JSON ({exc.msg})")
            continue
        if not isinstance(value, dict) or not isinstance(value.get("id"), str):
            problems.append(f"{path.name} line {number}: not an object with an id")
            continue
        cases.append(value)
    if problems:
        raise FreezeError(problems)
    if not cases:
        raise FreezeError([f"{path.name} has no cases"])
    return cases


# ── the manifest ─────────────────────────────────────────────────────────────────────


def manifest_path(directory: Path = DATASETS_DIR) -> Path:
    return directory / MANIFEST_NAME


def empty_manifest() -> dict[str, Any]:
    return {"note": MANIFEST_NOTE, "frozen": {}}


def load_manifest(directory: Path = DATASETS_DIR) -> dict[str, Any]:
    """The manifest, checked. A missing file is an empty manifest (nothing frozen)."""
    path = manifest_path(directory)
    if not path.exists():
        return empty_manifest()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise FreezeError([f"{MANIFEST_NAME} is not JSON ({exc.msg})"]) from exc

    problems = []
    if not isinstance(data, dict):
        raise FreezeError([f"{MANIFEST_NAME} must hold one object"])
    for key in sorted(set(data) - _MANIFEST_KEYS):
        problems.append(f"{MANIFEST_NAME}: unknown key '{key}'")
    frozen = data.get("frozen")
    if not isinstance(frozen, dict):
        raise FreezeError(problems + [f"{MANIFEST_NAME}: 'frozen' must be an object"])
    for key, entry in frozen.items():
        problems.extend(_entry_problems(key, entry))
    if problems:
        raise FreezeError(problems)
    return {"note": data.get("note", MANIFEST_NOTE), "frozen": frozen}


def _entry_problems(key: str, entry: Any) -> list[str]:
    where = f"{MANIFEST_NAME}: '{key}'"
    if not _KEY.match(key):
        return [f"{where} is not a dataset path such as 'knowledge/retrieval.v1.jsonl'"]
    if not isinstance(entry, dict):
        return [f"{where} must be an object"]
    problems = [f"{where}: unknown key '{k}'" for k in sorted(set(entry) - _ENTRY_KEYS)]
    problems += [f"{where}: '{k}' is missing" for k in sorted(_ENTRY_KEYS - set(entry))]
    if problems:
        return problems
    if not isinstance(entry["sha256"], str) or not _SHA256.match(entry["sha256"]):
        problems.append(f"{where}: 'sha256' must be 64 lowercase hex characters")
    cases = entry["cases"]
    if isinstance(cases, bool) or not isinstance(cases, int) or cases < 1:
        problems.append(f"{where}: 'cases' must be a whole number, 1 or more")
    if not _is_iso_date(entry["frozen_on"]):
        problems.append(f"{where}: 'frozen_on' must be a date such as 2026-12-31")
    return problems


def _is_iso_date(value: Any) -> bool:
    """True for text such as 2026-12-31. Python 3.11+ also reads 20261231; we do not."""
    if not isinstance(value, str) or not _DATE.match(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def write_manifest(manifest: dict[str, Any], directory: Path = DATASETS_DIR) -> None:
    """Write the manifest the same way every time, so a diff shows only what changed."""
    body = {
        "note": manifest.get("note", MANIFEST_NOTE),
        "frozen": dict(sorted(manifest["frozen"].items())),
    }
    manifest_path(directory).write_text(
        json.dumps(body, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


# ── the check ────────────────────────────────────────────────────────────────────────


def check(directory: Path = DATASETS_DIR) -> list[str]:
    """What is wrong with the frozen sets. An empty list means all is as it was frozen."""
    try:
        manifest = load_manifest(directory)
    except FreezeError as exc:
        return exc.problems
    frozen: dict[str, Any] = manifest["frozen"]
    problems: list[str] = []

    for key, entry in sorted(frozen.items()):
        path = directory / key
        if not path.is_file():
            problems.append(
                f"{key} is frozen but the file is gone. A frozen version is never "
                "deleted."
            )
        elif fingerprint(path) != entry["sha256"]:
            problems.append(
                f"{key} was edited after it was frozen. A frozen version is never "
                "edited: undo the change, and put it in the next version."
            )

    newest: dict[tuple[str, str], int] = {}
    for path in dataset_files(directory):
        group = (path.parent.name, _name(path))
        newest[group] = max(newest.get(group, 0), _number(path))
    for path in dataset_files(directory):
        group = (path.parent.name, _name(path))
        if _number(path) < newest[group] and key_of(path, directory) not in frozen:
            problems.append(
                f"{key_of(path, directory)} is not frozen, but "
                f"{group[1]}.v{newest[group]}.jsonl exists. An older version was "
                "published, so freeze it: python -m evals.freeze --file "
                f"{key_of(path, directory)}"
            )
    return problems


# ── freezing ─────────────────────────────────────────────────────────────────────────


def freeze(
    path: Path, directory: Path = DATASETS_DIR, *, today: date | None = None
) -> dict[str, Any]:
    """Record the fingerprint of one dataset file. Returns the entry that was written.

    Refuses (FreezeError) when the file is not a dataset file, has a case that is not valid
    JSON with an id, has a case still marked `model-draft`, holds anything that looks like
    personal data (see `evals/privacy.py`), or is already frozen with a different
    fingerprint. Freezing the same unchanged file again does nothing.
    """
    key = key_of(path, directory)
    if not _KEY.match(key):
        raise FreezeError(
            [
                f"{key} is not a dataset file (<folder>/<name>.v<N>.jsonl under datasets/)"
            ]
        )
    cases = _case_lines(path)

    problems: list[str] = []
    drafts = [c["id"] for c in cases if c.get("source") == "model-draft"]
    if drafts:
        shown = ", ".join(drafts[:5]) + (" ..." if len(drafts) > 5 else "")
        problems.append(
            f"{key} still has {len(drafts)} model-draft case(s) that no person has "
            f"checked ({shown}). Check each case, mark it reviewed-draft or "
            "hand-written in the next version, and freeze that."
        )
    # Imported here: evals/privacy.py imports this module.
    from evals.privacy import refusal_lines, scan_file

    problems.extend(refusal_lines(key, scan_file(path, key).problems))
    if problems:
        raise FreezeError(problems)

    manifest = load_manifest(directory)
    entry = {
        "sha256": fingerprint(path),
        "cases": len(cases),
        "frozen_on": (today or date.today()).isoformat(),
    }
    existing = manifest["frozen"].get(key)
    if existing is not None:
        if existing["sha256"] != entry["sha256"]:
            raise FreezeError(
                [
                    f"{key} is already frozen and the file has changed since. A frozen "
                    "version is never edited: undo the change."
                ]
            )
        return existing  # the same file again: nothing to do

    manifest["frozen"][key] = entry
    write_manifest(manifest, directory)
    return entry


# ── command line ─────────────────────────────────────────────────────────────────────


def listing(directory: Path = DATASETS_DIR) -> list[str]:
    """One line for each dataset file: its path, how many cases, and whether it is frozen."""
    frozen = load_manifest(directory)["frozen"]
    lines = []
    for path in dataset_files(directory):
        key = key_of(path, directory)
        cases = sum(1 for line in path.read_text("utf-8").splitlines() if line.strip())
        state = f"frozen {frozen[key]['frozen_on']}" if key in frozen else "not frozen"
        lines.append(f"{key}: {cases} cases, {state}")
    return lines


def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.freeze",
        description="Freeze a golden-set version, or check that frozen ones are unchanged.",
    )
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true", help="check every frozen set")
    what.add_argument("--list", action="store_true", help="list every set")
    what.add_argument("--area", help="freeze the set of this area (see evals.cases)")
    what.add_argument(
        "--file",
        help="freeze a file by its path under datasets/, e.g. skills/mapping.v1.jsonl",
    )
    parser.add_argument(
        "--version", type=int, help="with --area: a version number (default: latest)"
    )
    return parser


def _area_path(area: str, version: int | None) -> Path:
    """The file of an area, after checking its cases with the same rules as evals.cases."""
    from evals.cases import DatasetError, dataset_path, load_dataset  # heavy; only here

    try:
        path = dataset_path(area, version)
        load_dataset(area, version)
    except DatasetError as exc:
        raise FreezeError(exc.problems) from exc
    return path


def main(argv: Sequence[str] | None = None, *, directory: Path = DATASETS_DIR) -> int:
    """Exit 0: done, or all as frozen. 1: a problem or a refusal. 2: bad arguments."""
    args = _make_parser().parse_args(argv)
    try:
        if args.check:
            problems = check(directory)
            if problems:
                print("Frozen sets have PROBLEMS:", file=sys.stderr)
                for problem in problems:
                    print(f"  {problem}", file=sys.stderr)
                return 1
            frozen = load_manifest(directory)["frozen"]
            print(f"All {len(frozen)} frozen set(s) are as they were frozen.")
            return 0
        if args.list:
            for line in listing(directory):
                print(line)
            return 0

        if args.version is not None and not args.area:
            print("--version needs --area", file=sys.stderr)
            return 2
        path = (
            _area_path(args.area, args.version) if args.area else directory / args.file
        )
        if not path.is_file():
            print(f"No such file: {path}", file=sys.stderr)
            return 1
        entry = freeze(path, directory)
        print(
            f"Frozen {key_of(path, directory)}: {entry['cases']} cases, "
            f"sha256 {entry['sha256'][:12]}"
        )
        return 0
    except FreezeError as exc:
        print("PROBLEMS:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  {problem}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
