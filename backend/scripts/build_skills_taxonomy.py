"""Build the compact skills extract from the downloaded ESCO and O*NET files.

Phase 9, task 2 (skills taxonomy). This script runs offline, by a person, when a new
ESCO or O*NET release is adopted. It reads two downloads that stay out of git
(`data/taxonomy/raw/`) and writes one small JSON file that is committed:

    backend/app/skills/data/skills.v1.json.gz

The file is gzipped JSON (about 1.4 MB; the plain JSON is about 7 MB). Pass an `--out`
that ends in `.json` to get plain text instead, for reading it by eye.

Nothing is requested from ESCO or O*NET over the network, and the app never reads the
raw downloads. See docs/architecture/universal-interviews.md (Decision 2) and
docs/attribution.md for the licences and the credit lines.

Run from backend/:

    python -m scripts.build_skills_taxonomy --dry-run   # read everything, write nothing
    python -m scripts.build_skills_taxonomy             # write the extract

What goes into the extract
  - Every released ESCO skill and knowledge concept (English). The id is
    `esco:<uuid>` taken from the concept address, which ESCO keeps stable between
    versions. The preferred label and the alternative labels are kept as published.
    Hidden labels are not kept.
  - Tool and software names from the O*NET "Software Skills" file (called "Technology
    Skills" before release 31.1), when ESCO has no skill with that name. The id is
    `onet:<slug>`, where the slug comes from the name, not from an O*NET code, so it
    does not change when O*NET renumbers its categories.

What is never done
  - A label is never rewritten. The extract is a compact, adapted copy of ESCO and
    O*NET data and says so in its `meta` block. Normalising text for matching is done
    at run time by `app.skills.normalise`, not here, and never replaces a label.
  - A concept that ESCO lists twice keeps its newest row (by modified date). ESCO
    1.2.1 has 21 such concepts.
  - Two different ESCO skills that share a label are not merged. They stay separate,
    and the lookup returns "no answer" for that label rather than guess.
  - Nothing in the file depends on the time of the build or on the machine, so
    building twice from the same downloads gives byte-identical output.

Exit codes: 0 finished (or dry run finished), 1 the input could not be used, 2 bad
command line (from argparse).

The O*NET file is an .xlsx. It is read here with the standard library (an .xlsx is a
zip of XML files), so the backend needs no spreadsheet package. The input files are
the official downloads, which a person fetched from the two sites; this reader is not
meant for files from unknown sources.
"""

import argparse
import csv
import gzip
import json
import re
import sys
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

from app.skills.normalise import NORMALISE_VERSION, normalise_label

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
DEFAULT_RAW_DIR = REPO_ROOT / "data" / "taxonomy" / "raw"
DEFAULT_OUTPUT = BACKEND_ROOT / "app" / "skills" / "data" / "skills.v1.json.gz"

FORMAT_VERSION = 1

# Plausible sizes of the real files (ESCO 1.2.1 has about 13,960 skills; O*NET 31.1
# has about 8,750 distinct software names). A much smaller count means the wrong
# file, so the build stops instead of writing a useless extract.
MIN_ESCO_SKILLS = 5000
MIN_ONET_NAMES = 1000

ESCO_FILE_NAMES = ("skills_en.csv",)
ONET_FILE_NAMES = (
    "Software Skills.xlsx",
    "Software Skills.txt",
    "Technology Skills.xlsx",
    "Technology Skills.txt",
)

ESCO_CONCEPT_TYPE = "KnowledgeSkillCompetence"
ESCO_REQUIRED_COLUMNS = (
    "conceptType",
    "conceptUri",
    "skillType",
    "reuseLevel",
    "preferredLabel",
    "altLabels",
    "status",
)
ESCO_KIND = {"skill/competence": "skill", "knowledge": "knowledge"}
_ESCO_URI = re.compile(
    r"/skill/([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})$"
)

# O*NET column names. The first one found is used. 31.1 says "Workplace Example";
# earlier releases said "Example".
ONET_EXAMPLE_COLUMNS = ("Workplace Example", "Example")
ONET_CATEGORY_COLUMNS = ("Element Name", "Commodity Title")
ONET_SOC_COLUMN = "O*NET-SOC Code"
ONET_HOT_COLUMN = "Hot Technology"
ONET_DEMAND_COLUMN = "In Demand"

NOTICE = (
    "Adapted, compact extract built from the ESCO classification of the European "
    "Commission and from the O*NET Database of the U.S. Department of Labor, "
    "Employment and Training Administration. It is not the official ESCO "
    "classification, and USDOL/ETA has not approved, endorsed, or tested these "
    "modifications. See docs/attribution.md."
)


class TaxonomyBuildError(Exception):
    """The input cannot be used, or the output would be wrong. The message says why."""


# ---------------------------------------------------------------------------
# Reading files
# ---------------------------------------------------------------------------

_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def _column_index(cell_ref: str) -> int:
    """'C7' -> 2 (zero-based column number)."""
    letters = re.match(r"[A-Za-z]+", cell_ref)
    if not letters:
        raise TaxonomyBuildError(f"bad cell reference in the spreadsheet: {cell_ref!r}")
    number = 0
    for ch in letters.group(0).upper():
        number = number * 26 + (ord(ch) - ord("A") + 1)
    return number - 1


def _text_of(node: ET.Element) -> str:
    """Text of a shared-string or inline-string node. Phonetic hints are left out."""
    parts = []
    for child in node:
        if child.tag == f"{_MAIN}t":
            parts.append(child.text or "")
        elif child.tag == f"{_MAIN}r":
            parts.extend(t.text or "" for t in child.findall(f"{_MAIN}t"))
    return "".join(parts)


def _first_sheet_path(zf: zipfile.ZipFile) -> str:
    """Path of the first worksheet inside the zip."""
    default = "xl/worksheets/sheet1.xml"
    try:
        workbook = ET.fromstring(zf.read("xl/workbook.xml"))
        sheet = workbook.find(f"{_MAIN}sheets/{_MAIN}sheet")
        rel_id = sheet.get(f"{_REL}id") if sheet is not None else None
        if rel_id is None:
            return default
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        for rel in rels.findall(f"{_PKG_REL}Relationship"):
            if rel.get("Id") == rel_id:
                target = rel.get("Target", "")
                return target.lstrip("/") if target.startswith("/") else f"xl/{target}"
    except (KeyError, ET.ParseError):
        return default
    return default


def read_xlsx_rows(path: Path) -> Iterator[list[str]]:
    """Yield the rows of the first sheet as lists of text. Trailing empty cells are cut.

    Empty cells inside a row are kept as "" so that columns stay in place. Numbers
    come back as the text stored in the file.
    """
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise TaxonomyBuildError(f"{path.name} is not a readable .xlsx file: {exc}")
    with archive as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            with zf.open("xl/sharedStrings.xml") as handle:
                for _event, element in ET.iterparse(handle):
                    if element.tag == f"{_MAIN}si":
                        shared.append(_text_of(element))
                        element.clear()
        sheet_path = _first_sheet_path(zf)
        if sheet_path not in zf.namelist():
            raise TaxonomyBuildError(f"{path.name} has no worksheet at {sheet_path}")
        with zf.open(sheet_path) as handle:
            for _event, element in ET.iterparse(handle):
                if element.tag != f"{_MAIN}row":
                    continue
                cells: dict[int, str] = {}
                for position, cell in enumerate(element.findall(f"{_MAIN}c")):
                    ref = cell.get("r")
                    column = _column_index(ref) if ref else position
                    kind = cell.get("t")
                    value = cell.find(f"{_MAIN}v")
                    if kind == "inlineStr":
                        inline = cell.find(f"{_MAIN}is")
                        text = _text_of(inline) if inline is not None else ""
                    elif value is None or value.text is None:
                        text = ""
                    elif kind == "s":
                        try:
                            text = shared[int(value.text)]
                        except (ValueError, IndexError):
                            raise TaxonomyBuildError(
                                f"{path.name}: a cell points to a missing shared string"
                            )
                    else:
                        text = value.text
                    cells[column] = text
                element.clear()
                if not cells:
                    yield []
                    continue
                row = [cells.get(i, "") for i in range(max(cells) + 1)]
                while row and row[-1] == "":
                    row.pop()
                yield row


def read_table(path: Path) -> list[dict[str, str]]:
    """Read a .xlsx, .csv, .txt or .tsv file into a list of dicts keyed by header.

    `.txt` and `.tsv` are tab-delimited (O*NET's text download). Header names are
    stripped. Blank lines are skipped.
    """
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        rows = [r for r in read_xlsx_rows(path) if any(cell.strip() for cell in r)]
        if not rows:
            raise TaxonomyBuildError(f"{path.name} has no rows")
        header = [cell.strip() for cell in rows[0]]
        return [
            {name: (row[i] if i < len(row) else "") for i, name in enumerate(header)}
            for row in rows[1:]
        ]
    if suffix in (".csv", ".txt", ".tsv"):
        delimiter = "," if suffix == ".csv" else "\t"
        try:
            with path.open(encoding="utf-8-sig", newline="") as handle:
                reader = csv.reader(handle, delimiter=delimiter)
                rows = [r for r in reader if any(cell.strip() for cell in r)]
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            raise TaxonomyBuildError(f"{path.name} could not be read: {exc}")
        if not rows:
            raise TaxonomyBuildError(f"{path.name} has no rows")
        header = [cell.strip() for cell in rows[0]]
        return [
            {name: (row[i] if i < len(row) else "") for i, name in enumerate(header)}
            for row in rows[1:]
        ]
    raise TaxonomyBuildError(f"{path.name}: unsupported file type {suffix!r}")


def find_single_file(root: Path, names: Sequence[str], label: str) -> Path:
    """Find the one file called one of `names` below `root`.

    Several matches mean two releases sit side by side, and guessing which one is
    wanted could build a wrong extract, so that is an error. Names earlier in the
    list win over later ones only when the later one is absent.
    """
    if not root.is_dir():
        raise TaxonomyBuildError(f"{label}: folder not found: {root}")
    for name in names:
        found = sorted(p for p in root.rglob(name) if p.is_file())
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            listing = ", ".join(str(p.relative_to(root)) for p in found)
            raise TaxonomyBuildError(
                f"{label}: more than one {name} under {root}: {listing}. "
                "Keep one release, or pass the file with the matching option."
            )
    raise TaxonomyBuildError(f"{label}: none of {', '.join(names)} found under {root}")


_ESCO_VERSION = re.compile(r"v(\d+\.\d+(?:\.\d+)?)", re.IGNORECASE)
_ONET_README = re.compile(r"O\*NET\s+(\d+\.\d+)\s+Database", re.IGNORECASE)
_ONET_PATH = re.compile(r"db_(\d+)_(\d+)", re.IGNORECASE)


def parse_esco_version(path: Path) -> Optional[str]:
    """ESCO version from the download folder name, e.g. '... - v1.2.1 - ...'."""
    for part in reversed(path.parts):
        match = _ESCO_VERSION.search(part)
        if match:
            return match.group(1)
    return None


def parse_onet_version(path: Path) -> Optional[str]:
    """O*NET version from `Read Me.txt` next to the data file, else from `db_31_1`."""
    for readme in (path.parent / "Read Me.txt", path.parent / "README.txt"):
        if readme.is_file():
            try:
                match = _ONET_README.search(readme.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeDecodeError):
                match = None
            if match:
                return match.group(1)
    for part in reversed(path.parts):
        match = _ONET_PATH.search(part)
        if match:
            return f"{match.group(1)}.{match.group(2)}"
    return None


# ---------------------------------------------------------------------------
# ESCO
# ---------------------------------------------------------------------------


def _clean(text: str) -> str:
    """Collapse white space, keep everything else as published."""
    return " ".join(unicodedata.normalize("NFC", text or "").split())


def _alt_labels(raw: str, preferred: str) -> list[str]:
    """Split the alternative labels (one per line), drop repeats of the preferred label."""
    seen = {normalise_label(preferred)}
    labels = []
    for line in (raw or "").replace("\r", "\n").split("\n"):
        label = _clean(line)
        key = normalise_label(label)
        if not key or key in seen:
            continue
        seen.add(key)
        labels.append(label)
    return labels


def load_esco_skills(
    rows: list[dict[str, str]], *, min_skills: int
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Turn the rows of `skills_en.csv` into extract entries, plus counts."""
    if not rows:
        raise TaxonomyBuildError("ESCO skills file has no rows")
    missing = [c for c in ESCO_REQUIRED_COLUMNS if c not in rows[0]]
    if missing:
        raise TaxonomyBuildError(
            f"ESCO skills file lacks the column(s) {', '.join(missing)}. "
            "Is it skills_en.csv from the English CSV classification download?"
        )
    stats: Counter = Counter(rows_in_file=len(rows))
    entries: dict[str, dict[str, Any]] = {}
    modified_at: dict[str, str] = {}
    has_hidden: dict[str, bool] = {}
    for row in rows:
        if row["conceptType"].strip() != ESCO_CONCEPT_TYPE:
            stats["skipped_other_concept_type"] += 1
            continue
        if row["status"].strip().lower() != "released":
            stats["skipped_not_released"] += 1
            continue
        uri = _ESCO_URI.search(row["conceptUri"].strip())
        if not uri:
            stats["skipped_bad_uri"] += 1
            continue
        label = _clean(row["preferredLabel"])
        if not normalise_label(label):
            stats["skipped_no_label"] += 1
            continue
        skill_id = f"esco:{uri.group(1).lower()}"
        # ESCO 1.2.1 lists 21 concepts twice, with the same label and different
        # modified dates. The newest row wins; on a tie the first one stays.
        modified = (row.get("modifiedDate") or "").strip()
        if skill_id in entries:
            stats["duplicate_rows_dropped"] += 1
            if modified <= modified_at[skill_id]:
                continue
        modified_at[skill_id] = modified
        kind = ESCO_KIND.get(row["skillType"].strip().lower())
        reuse = row["reuseLevel"].strip().lower() or None
        has_hidden[skill_id] = bool((row.get("hiddenLabels") or "").strip())
        alt = _alt_labels(row["altLabels"], label)
        entries[skill_id] = {
            "id": skill_id,
            "label": label,
            "alt": alt,
            "src": "esco",
            "kind": kind,
            "reuse": reuse,
        }
    stats["kept"] = len(entries)
    stats["with_alt_labels"] = sum(1 for e in entries.values() if e["alt"])
    stats["without_skill_type"] = sum(1 for e in entries.values() if e["kind"] is None)
    stats["with_hidden_labels_not_kept"] = sum(has_hidden.values())
    if len(entries) < min_skills:
        raise TaxonomyBuildError(
            f"only {len(entries)} ESCO skills were read (expected at least "
            f"{min_skills}). Is this the right file?"
        )
    return list(entries.values()), dict(stats)


def esco_label_index(entries: list[dict[str, Any]]) -> dict[str, set[str]]:
    """Comparison key -> the ESCO ids that carry it as a preferred or alternative label."""
    index: dict[str, set[str]] = defaultdict(set)
    for entry in entries:
        for label in [entry["label"], *entry["alt"]]:
            key = normalise_label(label)
            if key:
                index[key].add(entry["id"])
    return index


# ---------------------------------------------------------------------------
# O*NET
# ---------------------------------------------------------------------------


def slugify(key: str) -> str:
    """Id-safe text from a comparison key: 'c++' -> 'c-plus-plus', 'node.js' -> 'node-dot-js'.

    Returns "" when nothing usable is left (for example a name in another script).
    """
    spelled = key.replace("+", " plus ").replace("#", " sharp ").replace(".", " dot ")
    return "-".join(re.findall(r"[0-9a-z]+", spelled))


def _pick_column(header: Sequence[str], candidates: Sequence[str]) -> Optional[str]:
    for name in candidates:
        if name in header:
            return name
    return None


def load_onet_tools(
    rows: list[dict[str, str]],
    esco_index: dict[str, set[str]],
    *,
    min_names: int,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Tool names in the O*NET file that ESCO does not already have, plus counts."""
    if not rows:
        raise TaxonomyBuildError("O*NET software skills file has no rows")
    header = list(rows[0])
    example_col = _pick_column(header, ONET_EXAMPLE_COLUMNS)
    if example_col is None:
        raise TaxonomyBuildError(
            "O*NET file lacks a column named "
            + " or ".join(repr(c) for c in ONET_EXAMPLE_COLUMNS)
            + f" (found: {', '.join(header)})"
        )
    category_col = _pick_column(header, ONET_CATEGORY_COLUMNS)

    spellings: dict[str, Counter] = defaultdict(Counter)
    categories: dict[str, set[str]] = defaultdict(set)
    occupations: dict[str, set[str]] = defaultdict(set)
    hot: dict[str, bool] = defaultdict(bool)
    in_demand: dict[str, bool] = defaultdict(bool)
    stats: Counter = Counter(rows_in_file=len(rows))
    for row in rows:
        name = _clean(row.get(example_col, ""))
        key = normalise_label(name)
        if not key:
            stats["skipped_no_name"] += 1
            continue
        spellings[key][name] += 1
        if category_col and row.get(category_col, "").strip():
            categories[key].add(_clean(row[category_col]))
        soc = row.get(ONET_SOC_COLUMN, "").strip()
        if soc:
            occupations[key].add(soc)
        if row.get(ONET_HOT_COLUMN, "").strip().upper() == "Y":
            hot[key] = True
        if row.get(ONET_DEMAND_COLUMN, "").strip().upper() == "Y":
            in_demand[key] = True

    stats["distinct_names"] = len(spellings)
    if len(spellings) < min_names:
        raise TaxonomyBuildError(
            f"only {len(spellings)} distinct O*NET software names were read "
            f"(expected at least {min_names}). Is this the right file?"
        )

    by_slug: dict[str, list[str]] = defaultdict(list)
    for key in sorted(spellings):
        owners = esco_index.get(key, set())
        if len(owners) == 1:
            stats["already_in_esco"] += 1
            continue
        if len(owners) > 1:
            stats["skipped_ambiguous_in_esco"] += 1
            continue
        slug = slugify(key)
        if not slug:
            stats["skipped_no_id"] += 1
            continue
        by_slug[slug].append(key)

    tools = []
    for slug in sorted(by_slug):
        keys = by_slug[slug]
        if len(keys) > 1:
            stats["merged_same_id"] += len(keys) - 1
        # The spelling used in most rows is the label. Ties go to the shorter one,
        # then to alphabetical order, so the choice never depends on file order.
        ranked = sorted(
            (
                (count, spelling)
                for key in keys
                for spelling, count in spellings[key].items()
            ),
            key=lambda item: (-item[0], len(item[1]), item[1]),
        )
        label = ranked[0][1]
        label_key = normalise_label(label)
        alt: list[str] = []
        seen = {label_key}
        for _count, spelling in ranked[1:]:
            spelling_key = normalise_label(spelling)
            if spelling_key not in seen:
                seen.add(spelling_key)
                alt.append(spelling)
        tools.append(
            {
                "id": f"onet:{slug}",
                "label": label,
                "alt": alt,
                "src": "onet",
                "kind": "tool",
                "reuse": None,
                "categories": sorted({c for k in keys for c in categories[k]}),
                "hot": any(hot[k] for k in keys),
                "in_demand": any(in_demand[k] for k in keys),
                "occupations": len({o for k in keys for o in occupations[k]}),
            }
        )
    stats["added"] = len(tools)
    return tools, dict(stats)


# ---------------------------------------------------------------------------
# Putting it together
# ---------------------------------------------------------------------------


def build_extract(
    esco_rows: list[dict[str, str]],
    onet_rows: list[dict[str, str]],
    *,
    esco_version: str,
    onet_version: str,
    esco_file: str = "skills_en.csv",
    onet_file: str = "Software Skills",
    min_esco_skills: Optional[int] = None,
    min_onet_names: Optional[int] = None,
) -> tuple[dict[str, Any], dict[str, dict[str, int]]]:
    """Build the extract (a JSON-ready dict) and the counts for the report."""
    esco_entries, esco_stats = load_esco_skills(
        esco_rows,
        min_skills=MIN_ESCO_SKILLS if min_esco_skills is None else min_esco_skills,
    )
    index = esco_label_index(esco_entries)
    ambiguous_labels = sum(1 for owners in index.values() if len(owners) > 1)
    tools, onet_stats = load_onet_tools(
        onet_rows,
        index,
        min_names=MIN_ONET_NAMES if min_onet_names is None else min_onet_names,
    )
    skills = sorted(esco_entries + tools, key=lambda entry: entry["id"])
    extract = {
        "meta": {
            "format_version": FORMAT_VERSION,
            "normalise_version": NORMALISE_VERSION,
            "adapted": True,
            "notice": NOTICE,
            "sources": {
                "esco": {
                    "name": "ESCO",
                    "version": esco_version,
                    "language": "en",
                    "file": esco_file,
                    "skills": len(esco_entries),
                },
                "onet": {
                    "name": "O*NET Database",
                    "version": onet_version,
                    "file": onet_file,
                    "tools_added": len(tools),
                },
            },
            "counts": {"skills": len(skills)},
        },
        "skills": skills,
    }
    stats = {
        "esco": esco_stats,
        "onet": onet_stats,
        "index": {
            "labels": len(index),
            "labels_shared_by_several_esco_skills": ambiguous_labels,
        },
    }
    return extract, stats


def render_extract(extract: dict[str, Any]) -> str:
    """JSON text with the meta block indented and one skill per line (small, diff-friendly)."""
    meta = json.dumps(extract["meta"], indent=2, ensure_ascii=False).replace(
        "\n", "\n  "
    )
    lines = ",\n".join(
        "    " + json.dumps(skill, ensure_ascii=False, separators=(",", ":"))
        for skill in extract["skills"]
    )
    return f'{{\n  "meta": {meta},\n  "skills": [\n{lines}\n  ]\n}}\n'


def write_extract(extract: dict[str, Any], path: Path) -> None:
    """Write the extract. A path ending in `.gz` is gzipped with a fixed timestamp, so the
    same input always gives the same bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = render_extract(extract).encode("utf-8")
    if path.suffix == ".gz":
        data = gzip.compress(data, compresslevel=9, mtime=0)
    path.write_bytes(data)


def format_report(
    extract: dict[str, Any], stats: dict[str, dict[str, int]], output: Path, wrote: bool
) -> str:
    sources = extract["meta"]["sources"]
    esco, onet, index = stats["esco"], stats["onet"], stats["index"]
    lines = [
        f"ESCO {sources['esco']['version']} ({sources['esco']['file']}): "
        f"{esco['rows_in_file']} rows, {esco['kept']} skills kept, "
        f"{esco.get('with_alt_labels', 0)} with alternative labels",
    ]
    for key, text in (
        ("skipped_not_released", "skipped (not released)"),
        ("skipped_other_concept_type", "skipped (other concept type)"),
        ("skipped_bad_uri", "skipped (bad concept address)"),
        ("skipped_no_label", "skipped (no usable label)"),
        ("duplicate_rows_dropped", "repeated rows dropped (the newest row is kept)"),
        ("without_skill_type", "kept without a skill type"),
        ("with_hidden_labels_not_kept", "had hidden labels (not kept)"),
    ):
        if esco.get(key):
            lines.append(f"  {esco[key]} {text}")
    lines.append(
        f"O*NET {sources['onet']['version']} ({sources['onet']['file']}): "
        f"{onet['rows_in_file']} rows, {onet['distinct_names']} distinct names, "
        f"{onet.get('already_in_esco', 0)} already in ESCO, {onet.get('added', 0)} added"
    )
    for key, text in (
        ("skipped_ambiguous_in_esco", "left out (the name fits several ESCO skills)"),
        ("skipped_no_name", "rows skipped (no name)"),
        ("skipped_no_id", "names skipped (no usable id)"),
        ("merged_same_id", "names merged into another with the same id"),
    ):
        if onet.get(key):
            lines.append(f"  {onet[key]} {text}")
    lines.append(
        f"Labels: {index['labels']} distinct keys, "
        f"{index['labels_shared_by_several_esco_skills']} shared by several ESCO skills "
        "(a lookup returns no answer for those)"
    )
    lines.append(f"Extract: {extract['meta']['counts']['skills']} skills")
    lines.append(f"Wrote {output}" if wrote else "Dry run: nothing was written")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.build_skills_taxonomy",
        description="Build the skills extract from the downloaded ESCO and O*NET files.",
    )
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=DEFAULT_RAW_DIR,
        help="folder with esco/ and onet/ downloads (default: data/taxonomy/raw)",
    )
    parser.add_argument("--esco-file", type=Path, help="path to skills_en.csv")
    parser.add_argument(
        "--onet-file", type=Path, help="path to Software Skills.xlsx or .txt"
    )
    parser.add_argument(
        "--esco-version", help="needed only if it is not in the folder name"
    )
    parser.add_argument("--onet-version", help="needed only if there is no Read Me.txt")
    parser.add_argument(
        "--out", type=Path, default=DEFAULT_OUTPUT, help="extract to write"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="read and report, but write nothing"
    )
    return parser


def run(args: argparse.Namespace) -> int:
    esco_path = args.esco_file or find_single_file(
        args.raw_dir / "esco", ESCO_FILE_NAMES, "ESCO"
    )
    onet_path = args.onet_file or find_single_file(
        args.raw_dir / "onet", ONET_FILE_NAMES, "O*NET"
    )
    for path, label in ((esco_path, "ESCO"), (onet_path, "O*NET")):
        if not path.is_file():
            raise TaxonomyBuildError(f"{label} file not found: {path}")
    esco_version = args.esco_version or parse_esco_version(esco_path)
    if not esco_version:
        raise TaxonomyBuildError(
            "cannot tell the ESCO version from the folder name; pass --esco-version"
        )
    onet_version = args.onet_version or parse_onet_version(onet_path)
    if not onet_version:
        raise TaxonomyBuildError(
            "cannot tell the O*NET version (no Read Me.txt next to the file); "
            "pass --onet-version"
        )
    extract, stats = build_extract(
        read_table(esco_path),
        read_table(onet_path),
        esco_version=esco_version,
        onet_version=onet_version,
        esco_file=esco_path.name,
        onet_file=onet_path.stem,
    )
    wrote = not args.dry_run
    if wrote:
        write_extract(extract, args.out)
    print(format_report(extract, stats, args.out, wrote))
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except TaxonomyBuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
