"""Reading the coverage matrix from the stored knowledge and printing it (Phase 9, task 15).

`app.rag.coverage` works out the matrix from chunk metadata and touches no database. This
module is the other half: it reads that metadata out of ChromaDB, builds the matrix, and
prints it. Run it from `backend/` with ChromaDB up (the same setup as the ingest command):

    python -m app.rag.coverage_report              # the grid and the 15 most urgent gaps
    python -m app.rag.coverage_report --top 0      # every gap
    python -m app.rag.coverage_report --minimum 5  # judge cells against 5 documents
    python -m app.rag.coverage_report --json       # everything, for another program

It only reads. It never writes to or deletes from ChromaDB, and it never changes the exit
status because of a gap: a gap is a finding, not an error. The exit status is 1 only when
ChromaDB cannot be reached or the knowledge collection does not exist yet.

What is read: only chunks that retrieval could find (the current schema version) from the
interview collection, only for the interview content types some selectable type uses, one
call per family plus `general`, and metadata only (no text, no vectors). Expired chunks
are read and then left out of the count by `count_docs`.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any

from app.ingest.schema import INTERVIEW_COLLECTION, SCHEMA_VERSION
from app.rag.coverage import (
    GAP,
    MIN_DOCS_PER_CELL,
    NOT_NEEDED,
    OK,
    THIN,
    CoverageMatrix,
    build_matrix,
)
from app.registry.interview_types import get_interview_types
from app.registry.roles import FALLBACK_FAMILY, get_registry

DEFAULT_TOP = 15


class KnowledgeStoreError(RuntimeError):
    """The knowledge collection cannot be read (it does not exist yet)."""


def read_chunk_metadata(
    store: Any,
    domains: Sequence[str],
    content_types: Sequence[str],
    collection: str = INTERVIEW_COLLECTION,
) -> list[dict[str, Any]]:
    """The metadata of every retrievable chunk in these domains with these content types.

    One `get_by_where` call per domain, so no single call returns the whole collection.
    Only chunks of the current schema version are read: older ones are never retrieved.
    """
    wanted = sorted(set(content_types))
    if not wanted:
        return []
    rows: list[dict[str, Any]] = []
    for domain in dict.fromkeys(domains):
        where = {
            "$and": [
                {"schema_version": SCHEMA_VERSION},
                {"domain": domain},
                {"content_type": {"$in": wanted}},
            ]
        }
        for item in store.get_by_where(collection, where):
            rows.append(dict(item.get("metadata") or {}))
    return rows


def collect_matrix(
    store: Any, now_ts: float, minimum: int = MIN_DOCS_PER_CELL
) -> CoverageMatrix:
    """Read the stored metadata and build the matrix. Raises KnowledgeStoreError."""
    if INTERVIEW_COLLECTION not in set(store.list_collections()):
        raise KnowledgeStoreError(
            f"the collection {INTERVIEW_COLLECTION!r} does not exist yet. "
            "Run the ingest command first: python -m app.ingest.run --source all"
        )
    families = tuple(f.id for f in get_registry().list_families(selectable_only=True))
    types = tuple(get_interview_types().list_types(selectable_only=True))
    content_types = {ct for item in types for ct in item.content_types}
    rows = read_chunk_metadata(
        store, [*families, FALLBACK_FAMILY], sorted(content_types)
    )
    return build_matrix(rows, now_ts, minimum=minimum, families=families, types=types)


def matrix_to_dict(matrix: CoverageMatrix) -> dict[str, Any]:
    """The matrix as plain data (lists, strings, numbers) for JSON."""
    return {
        "summary": matrix.summary(),
        "families": list(matrix.families),
        "types": list(matrix.types),
        "cells": [
            {
                "family": c.family_id,
                "type": c.type_id,
                "content_types": list(c.content_types),
                "recommended": c.recommended,
                "docs": c.docs,
                "fallback_docs": c.fallback_docs,
                "status": c.status,
                "shares_with": list(c.shares_with),
            }
            for c in matrix.cells
        ],
        "gaps": [
            {
                "family": g.family_id,
                "types": list(g.type_ids),
                "content_types": list(g.content_types),
                "docs": g.docs,
                "fallback_docs": g.fallback_docs,
                "status": g.status,
            }
            for g in matrix.gap_groups()
        ],
    }


def format_report(matrix: CoverageMatrix, top: int = DEFAULT_TOP) -> str:
    """The matrix as text: a summary, the grid, and the most urgent gaps.

    `top` is how many gaps to list; 0 lists all of them.
    """
    summary = matrix.summary()
    lines = [
        f"Content coverage: at least {matrix.minimum} documents per cell",
        (
            f"Counted {summary['counted_docs']} documents. Left out: "
            f"{summary['expired_docs']} expired, {summary['ignored_rows']} rows "
            "with no source or an unreadable field."
        ),
        (
            f"Cells a type is usually asked for: {summary['recommended_cells']} "
            f"(of {summary['total_cells']}). ok {summary[OK]}, "
            f"thin {summary[THIN]}, gap {summary[GAP]}."
        ),
        "",
        "Documents per family (rows) and interview type (columns)",
        "  n ok   n~ thin (fewer than the minimum)   n! gap (none)",
        "  (n) not usually asked for this family, not judged   - needs no content",
        "",
    ]

    name_width = max([len("family"), *(len(f) for f in matrix.families)])
    widths = [max(len(t), 5) + 2 for t in matrix.types]
    lines.append(
        "  "
        + "family".ljust(name_width)
        + "".join(t.rjust(w) for t, w in zip(matrix.types, widths))
    )
    for family in matrix.families:
        parts = [
            _cell_text(matrix.cell(family, t)).rjust(w)
            for t, w in zip(matrix.types, widths)
        ]
        lines.append("  " + family.ljust(name_width) + "".join(parts))

    groups = matrix.gap_groups()
    shown = groups if top == 0 else groups[:top]
    lines += ["", _gap_heading(len(shown), len(groups))]
    if not groups:
        lines.append("  None: every cell a type is usually asked for has enough.")
    for g in shown:
        lines.append(
            f"  {g.status:<4} {g.family_id:<{name_width}} {g.docs} docs "
            f"(general: {g.fallback_docs}) for {', '.join(g.type_ids)}"
            f" <- {', '.join(g.content_types)}"
        )
    if len(shown) < len(groups):
        lines.append(f"  ... and {len(groups) - len(shown)} more (use --top 0)")
    if groups:
        lines.append(
            "Types that use the same content types are listed together: "
            "documents for one fill the others."
        )
    return "\n".join(lines)


def _gap_heading(shown: int, total: int) -> str:
    if total == 0:
        return "What to ingest"
    return f"What to ingest, most urgent first ({shown} of {total})"


def _cell_text(cell: Any) -> str:
    if cell.status == NOT_NEEDED:
        return "-"
    if not cell.recommended:
        return f"({cell.docs})"
    if cell.status == GAP:
        return f"{cell.docs}!"
    if cell.status == THIN:
        return f"{cell.docs}~"
    return str(cell.docs)


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from None
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def _count(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from None
    if value < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.rag.coverage_report",
        description="Show how many sourced documents each role family and interview "
        "type has in the knowledge layer. Reads only.",
    )
    parser.add_argument(
        "--minimum",
        type=_positive_int,
        default=MIN_DOCS_PER_CELL,
        help=f"documents a cell should hold (default {MIN_DOCS_PER_CELL})",
    )
    parser.add_argument(
        "--top",
        type=_count,
        default=DEFAULT_TOP,
        help=f"how many gaps to list (default {DEFAULT_TOP}; 0 lists all)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print every cell and gap as JSON instead of the table",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    store: Any = None,
    now_ts: float | None = None,
) -> int:
    """Run the command. `store` and `now_ts` are for tests; by default ChromaDB and now."""
    args = build_parser().parse_args(argv)
    if store is None:
        from app.rag.vector_store import VectorStore

        store = VectorStore

    try:
        store.heartbeat()
    except Exception as err:
        print(f"Cannot reach ChromaDB: {err}")
        print("Check CHROMA_HOST and CHROMA_PORT in backend/.env, and that the")
        print("container is running:  docker compose ps chromadb")
        return 1

    now = int(datetime.now(timezone.utc).timestamp()) if now_ts is None else now_ts
    try:
        matrix = collect_matrix(store, now, args.minimum)
    except KnowledgeStoreError as err:
        print(f"Error: {err}")
        return 1
    except Exception as err:
        print(f"Could not read the knowledge from ChromaDB: {err}")
        return 1

    if args.json:
        print(json.dumps(matrix_to_dict(matrix), indent=2))
    else:
        print(format_report(matrix, args.top))
    return 0


def _silence_chroma_telemetry() -> None:
    try:
        import posthog

        posthog.capture = lambda *args, **kwargs: None
        posthog.Posthog.capture = lambda *args, **kwargs: None
    except ImportError:
        pass


if __name__ == "__main__":
    # Must come before chromadb is imported (it is imported inside main()).
    _silence_chroma_telemetry()
    from dotenv import load_dotenv

    load_dotenv()
    sys.exit(main())
