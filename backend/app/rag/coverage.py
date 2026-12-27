"""Content coverage matrix (Phase 9, task 15).

Answers one question for the content team: for each role family and each interview type
the app can run, how many sourced documents does the knowledge layer hold? Cells with too
few are gaps, and the gaps say what to ingest next.

A cell is one role family (the knowledge `domain`) and one interview type. The knowledge
layer has no interview-type tag on a chunk, so a type finds its material through its
content types (`InterviewType.content_types`, Decision 4 of
docs/architecture/universal-interviews.md, open item P9-17). The count for a cell is the
number of distinct documents whose `domain` is the family and whose `content_type` is one
of the type's content types. Chunks are not counted: one long page must not look like many
sources.

Types that use the same content types cannot be told apart by what is stored, so their
cells always have the same count. Each cell lists them in `shares_with`, and
`gap_groups()` reports one need for them, not several.

A cell is only judged when the type is usually asked for that family
(`InterviewType.recommended_families`). The other cells are still counted, because they
work (a recommendation is advice, never a block), but they are not gaps.

Documents in the `general` domain are counted apart, as `fallback_docs`: retrieval falls
back to them when a family has nothing (`app.rag.fallback`), so they help, but they are
not content for the family and do not count towards its status.

This module is pure Python. It takes chunk metadata (the flat dicts stored with each chunk,
see `app.ingest.schema.chunk_metadata`) and does no network, model or database work.
Reading the metadata out of ChromaDB is a separate step.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.registry.interview_types import InterviewType, get_interview_types
from app.registry.roles import FALLBACK_FAMILY, get_registry

# The fewest documents a cell should hold. A starting value, not a measured one: change it
# here (or pass `minimum`) once a first real run shows what the stored content looks like.
MIN_DOCS_PER_CELL = 3

OK = "ok"  # at least the minimum
THIN = "thin"  # some, but fewer than the minimum
GAP = "gap"  # none
NOT_NEEDED = "not_needed"  # the type takes no knowledge (its content types are empty)

_STATUS_RANK = {GAP: 0, THIN: 1}


@dataclass(frozen=True)
class DocCounts:
    """What was found in the chunk metadata, before any cell is worked out."""

    # Distinct document ids per (domain, content_type), both lowercased.
    docs: Mapping[tuple[str, str], frozenset[str]]
    expired_docs: int  # distinct documents whose every chunk had expired
    ignored_rows: int  # rows with a missing or malformed field


@dataclass(frozen=True)
class Cell:
    family_id: str
    type_id: str
    content_types: tuple[str, ...]  # the type's content types
    recommended: bool  # the type is usually asked for this family
    docs: int  # distinct documents in this family with those content types
    fallback_docs: int  # the same, in the `general` domain
    status: str  # OK, THIN, GAP or NOT_NEEDED
    shares_with: tuple[
        str, ...
    ]  # other types in the matrix with the same content types


@dataclass(frozen=True)
class GapGroup:
    """One thing to ingest: a family and a set of content types that are short."""

    family_id: str
    content_types: tuple[str, ...]
    type_ids: tuple[str, ...]  # the types this would help (more than one when shared)
    docs: int
    fallback_docs: int
    status: str  # GAP or THIN


@dataclass(frozen=True)
class CoverageMatrix:
    minimum: int
    families: tuple[str, ...]  # row order
    types: tuple[str, ...]  # column order
    cells: tuple[Cell, ...]  # row by row
    counted_docs: int  # distinct documents that were counted
    expired_docs: int
    ignored_rows: int

    def cell(self, family_id: str, type_id: str) -> Cell:
        for item in self.cells:
            if item.family_id == family_id and item.type_id == type_id:
                return item
        raise KeyError(f"no cell for family {family_id!r} and type {type_id!r}")

    def recommended_cells(self) -> tuple[Cell, ...]:
        return tuple(c for c in self.cells if c.recommended)

    def summary(self) -> dict[str, int]:
        """Counts over the recommended cells, plus what was counted or set aside."""
        recommended = self.recommended_cells()
        return {
            "minimum": self.minimum,
            "total_cells": len(self.cells),
            "recommended_cells": len(recommended),
            OK: sum(1 for c in recommended if c.status == OK),
            THIN: sum(1 for c in recommended if c.status == THIN),
            GAP: sum(1 for c in recommended if c.status == GAP),
            NOT_NEEDED: sum(1 for c in recommended if c.status == NOT_NEEDED),
            "counted_docs": self.counted_docs,
            "expired_docs": self.expired_docs,
            "ignored_rows": self.ignored_rows,
        }

    def gap_groups(self) -> tuple[GapGroup, ...]:
        """What to ingest, most urgent first.

        Only recommended cells that are a gap or thin. Types that share content types
        are one entry, because ingesting for one fills the other. Order: gaps before thin
        cells, then the entry that helps more types, then the one with fewer documents; equal
        entries stay in registry order (families, then types).
        """
        grouped: dict[tuple[str, frozenset[str]], list[Cell]] = {}
        for item in self.cells:
            if item.recommended and item.status in _STATUS_RANK:
                key = (item.family_id, frozenset(item.content_types))
                grouped.setdefault(key, []).append(item)

        groups = []
        for members in grouped.values():
            first = members[0]
            groups.append(
                GapGroup(
                    family_id=first.family_id,
                    content_types=first.content_types,
                    type_ids=tuple(m.type_id for m in members),
                    docs=first.docs,
                    fallback_docs=first.fallback_docs,
                    status=first.status,
                )
            )

        # sort() is stable and the groups were made in registry order (family by family,
        # type by type), so equal entries keep that order.
        groups.sort(key=lambda g: (_STATUS_RANK[g.status], -len(g.type_ids), g.docs))
        return tuple(groups)


def count_docs(rows: Iterable[Mapping[str, Any]], now_ts: float) -> DocCounts:
    """Count distinct documents per (domain, content_type) from chunk metadata.

    A row is set aside as `ignored` when `domain`, `content_type`, `doc_id`, `source_id`
    or `url` is missing, empty or not text, or when `expires_at_ts` is present and not a
    number: a document with no source cannot be called sourced. A row whose
    `expires_at_ts` is at or before `now_ts` is expired; a document counts as expired only
    when none of its chunks is still valid.
    """
    found: dict[tuple[str, str], set[str]] = {}
    expired: set[str] = set()
    ignored = 0
    for row in rows:
        domain = _text(row.get("domain")).lower()
        content_type = _text(row.get("content_type")).lower()
        doc_id = _text(row.get("doc_id"))
        source_id = _text(row.get("source_id"))
        url = _text(row.get("url"))
        if not (domain and content_type and doc_id and source_id and url):
            ignored += 1
            continue
        expires = row.get("expires_at_ts")
        if expires is not None:
            if isinstance(expires, bool) or not isinstance(expires, int | float):
                ignored += 1
                continue
            if expires <= now_ts:
                expired.add(doc_id)
                continue
        found.setdefault((domain, content_type), set()).add(doc_id)

    live = {doc_id for ids in found.values() for doc_id in ids}
    return DocCounts(
        docs={key: frozenset(ids) for key, ids in found.items()},
        expired_docs=len(expired - live),
        ignored_rows=ignored,
    )


def build_matrix(
    rows: Iterable[Mapping[str, Any]],
    now_ts: float,
    minimum: int = MIN_DOCS_PER_CELL,
    families: Sequence[str] | None = None,
    types: Sequence[InterviewType] | None = None,
) -> CoverageMatrix:
    """Build the family-by-type matrix from chunk metadata.

    `families` and `types` default to the selectable ones in the registries: the families
    a person can choose (not `general`) and the types the app can run. `now_ts` is passed
    in, not read from the clock, so a result can be repeated. Raises ValueError for a
    `minimum` below 1 or not a whole number, or a repeated family or type, and TypeError
    for a `now_ts` that is not a number.
    """
    if isinstance(minimum, bool) or not isinstance(minimum, int) or minimum < 1:
        raise ValueError(
            f"minimum must be a whole number of at least 1, got {minimum!r}"
        )
    if isinstance(now_ts, bool) or not isinstance(now_ts, int | float):
        raise TypeError(f"now_ts must be a number, got {now_ts!r}")

    family_ids = _family_ids(families)
    type_list = _type_list(types)
    counts = count_docs(rows, now_ts)

    sets = {t.id: frozenset(t.content_types) for t in type_list}
    cells = []
    for family_id in family_ids:
        for item in type_list:
            wanted = sets[item.id]
            docs = _docs_in(counts, family_id, wanted)
            cells.append(
                Cell(
                    family_id=family_id,
                    type_id=item.id,
                    content_types=item.content_types,
                    recommended=family_id in item.recommended_families,
                    docs=docs,
                    fallback_docs=_docs_in(counts, FALLBACK_FAMILY, wanted),
                    status=_status(docs, minimum, bool(wanted)),
                    shares_with=tuple(
                        other.id
                        for other in type_list
                        if other.id != item.id and wanted and sets[other.id] == wanted
                    ),
                )
            )

    counted = {doc_id for ids in counts.docs.values() for doc_id in ids}
    return CoverageMatrix(
        minimum=minimum,
        families=family_ids,
        types=tuple(t.id for t in type_list),
        cells=tuple(cells),
        counted_docs=len(counted),
        expired_docs=counts.expired_docs,
        ignored_rows=counts.ignored_rows,
    )


def _docs_in(counts: DocCounts, domain: str, content_types: frozenset[str]) -> int:
    ids: set[str] = set()
    for content_type in content_types:
        ids |= counts.docs.get((domain, content_type), frozenset())
    return len(ids)


def _status(docs: int, minimum: int, needs_content: bool) -> str:
    if not needs_content:
        return NOT_NEEDED
    if docs >= minimum:
        return OK
    if docs > 0:
        return THIN
    return GAP


def _family_ids(families: Sequence[str] | None) -> tuple[str, ...]:
    if families is None:
        found = tuple(f.id for f in get_registry().list_families(selectable_only=True))
    else:
        found = tuple(families)
    if len(set(found)) != len(found):
        raise ValueError("a family is listed twice")
    return found


def _type_list(types: Sequence[InterviewType] | None) -> tuple[InterviewType, ...]:
    if types is None:
        found = tuple(get_interview_types().list_types(selectable_only=True))
    else:
        found = tuple(types)
    if len({t.id for t in found}) != len(found):
        raise ValueError("an interview type is listed twice")
    return found


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
