"""Tests for reading and printing the coverage matrix (app.rag.coverage_report).

ChromaDB is replaced by `FakeStore`, which answers `get_by_where` by really applying the
filter it is given, so a wrong filter shows up as wrong rows, not as a passing test.
"""

import json

import pytest

from app.ingest.schema import INTERVIEW_COLLECTION, SCHEMA_VERSION
from app.rag import coverage_report
from app.rag.coverage import GAP, OK, THIN, build_matrix
from app.rag.coverage_report import (
    KnowledgeStoreError,
    collect_matrix,
    format_report,
    main,
    matrix_to_dict,
    read_chunk_metadata,
)

NOW = 1_800_000_000


def chunk(doc, domain, content_type, **extra):
    meta = {
        "doc_id": doc,
        "domain": domain,
        "content_type": content_type,
        "source_id": "src",
        "url": f"https://example.org/{doc}",
        "schema_version": SCHEMA_VERSION,
        "expires_at_ts": NOW + 1000,
    }
    meta.update(extra)
    return meta


def _matches(meta, condition):
    ((key, wanted),) = condition.items()
    if isinstance(wanted, dict):
        ((op, values),) = wanted.items()
        assert op == "$in", f"the fake store does not know {op}"
        return meta.get(key) in values
    return meta.get(key) == wanted


class FakeStore:
    def __init__(self, rows, collections=(INTERVIEW_COLLECTION, "learning_knowledge")):
        self.rows = rows
        self.collections = list(collections)
        self.calls = []
        self.beats = 0

    def heartbeat(self):
        self.beats += 1
        return 1

    def list_collections(self):
        return self.collections

    def get_by_where(self, collection_name, where):
        self.calls.append((collection_name, where))
        assert list(where) == ["$and"], "more than one condition needs $and"
        return [
            {"id": f"{m['doc_id']}:{i}", "metadata": m}
            for i, m in enumerate(self.rows)
            if all(_matches(m, c) for c in where["$and"])
        ]


class DownStore(FakeStore):
    def heartbeat(self):
        raise ConnectionError("refused")


class BrokenStore(FakeStore):
    def get_by_where(self, collection_name, where):
        raise RuntimeError("boom")


def docs(domain, content_type, n, prefix=None):
    return [
        chunk(f"{prefix or domain}-{content_type}-{i}", domain, content_type)
        for i in range(n)
    ]


class TestReadChunkMetadata:
    def test_one_call_per_domain_on_the_interview_collection(self):
        store = FakeStore([])
        read_chunk_metadata(store, ["marketing", "sales"], ["experience"])
        assert [c for c, _ in store.calls] == [INTERVIEW_COLLECTION] * 2

    def test_filter_has_schema_version_domain_and_content_types(self):
        store = FakeStore([])
        read_chunk_metadata(store, ["marketing"], ["experience", "concept_note"])
        ((_, where),) = store.calls
        assert where == {
            "$and": [
                {"schema_version": SCHEMA_VERSION},
                {"domain": "marketing"},
                {"content_type": {"$in": ["concept_note", "experience"]}},
            ]
        }

    def test_returns_only_matching_metadata(self):
        rows = [
            chunk("a", "marketing", "experience"),
            chunk("b", "marketing", "course"),
            chunk("c", "sales", "experience"),
            chunk("d", "marketing", "experience", schema_version=SCHEMA_VERSION - 1),
        ]
        found = read_chunk_metadata(FakeStore(rows), ["marketing"], ["experience"])
        assert [m["doc_id"] for m in found] == ["a"]

    def test_a_repeated_domain_is_read_once(self):
        store = FakeStore([])
        read_chunk_metadata(store, ["sales", "sales"], ["experience"])
        assert len(store.calls) == 1

    def test_no_content_types_reads_nothing(self):
        store = FakeStore([])
        assert read_chunk_metadata(store, ["sales"], []) == []
        assert store.calls == []

    def test_a_row_with_no_metadata_is_an_empty_dict(self):
        class Bare(FakeStore):
            def get_by_where(self, collection_name, where):
                return [{"id": "x", "metadata": None}]

        assert read_chunk_metadata(Bare([]), ["sales"], ["experience"]) == [{}]

    def test_copies_the_metadata(self):
        rows = [chunk("a", "sales", "experience")]
        found = read_chunk_metadata(FakeStore(rows), ["sales"], ["experience"])
        found[0]["doc_id"] = "changed"
        assert rows[0]["doc_id"] == "a"


class TestCollectMatrix:
    def test_builds_the_matrix_from_stored_chunks(self):
        rows = (
            docs("healthcare", "behavioral_question", 2)
            + docs("healthcare", "experience", 1)
            + docs("general", "experience", 4)
        )
        m = collect_matrix(FakeStore(rows), NOW)
        cell = m.cell("healthcare", "behavioral")
        assert (cell.docs, cell.fallback_docs, cell.status) == (3, 4, OK)
        assert m.cell("healthcare", "technical").status == GAP

    def test_reads_every_family_and_general_once(self):
        store = FakeStore([])
        collect_matrix(store, NOW)
        domains = [c["$and"][1]["domain"] for _, c in store.calls]
        assert len(domains) == 13
        assert domains[-1] == "general"
        assert "software-engineering" in domains and "healthcare" in domains

    def test_asks_for_the_content_types_of_the_selectable_types(self):
        store = FakeStore([])
        collect_matrix(store, NOW)
        wanted = {tuple(c["$and"][2]["content_type"]["$in"]) for _, c in store.calls}
        assert wanted == {
            (
                "behavioral_question",
                "company_pattern",
                "concept_note",
                "experience",
                "interview_question",
            )
        }

    def test_content_from_other_domains_and_types_is_not_counted(self):
        rows = docs("healthcare", "course", 5) + docs("not-a-family", "experience", 5)
        m = collect_matrix(FakeStore(rows), NOW)
        assert m.summary()["counted_docs"] == 0

    def test_expired_chunks_are_read_but_not_counted(self):
        rows = [chunk("old", "healthcare", "experience", expires_at_ts=NOW - 1)]
        m = collect_matrix(FakeStore(rows), NOW)
        assert m.cell("healthcare", "behavioral").docs == 0
        assert m.summary()["expired_docs"] == 1

    def test_stale_schema_chunks_are_not_read(self):
        rows = [chunk("a", "healthcare", "experience", schema_version=1)]
        m = collect_matrix(FakeStore(rows), NOW)
        assert m.summary()["counted_docs"] == 0

    def test_minimum_is_passed_on(self):
        rows = docs("healthcare", "experience", 2)
        assert (
            collect_matrix(FakeStore(rows), NOW, 2)
            .cell("healthcare", "behavioral")
            .status
            == OK
        )
        assert (
            collect_matrix(FakeStore(rows), NOW, 3)
            .cell("healthcare", "behavioral")
            .status
            == THIN
        )

    def test_a_missing_collection_is_an_error(self):
        with pytest.raises(KnowledgeStoreError, match="ingest"):
            collect_matrix(FakeStore([], collections=["learning_knowledge"]), NOW)

    def test_matches_building_the_matrix_directly(self):
        rows = docs("hr", "interview_question", 3) + docs("general", "experience", 1)
        direct = build_matrix(rows, NOW)
        assert collect_matrix(FakeStore(rows), NOW) == direct


class TestMatrixToDict:
    def matrix(self):
        rows = docs("hr", "interview_question", 3) + docs("hr", "experience", 1)
        return collect_matrix(FakeStore(rows), NOW)

    def test_can_be_written_as_json(self):
        data = matrix_to_dict(self.matrix())
        assert json.loads(json.dumps(data)) == data

    def test_shape(self):
        m = self.matrix()
        data = matrix_to_dict(m)
        assert set(data) == {"summary", "families", "types", "cells", "gaps"}
        assert len(data["cells"]) == len(m.cells) == 96
        assert data["summary"] == m.summary()
        assert data["types"] == list(m.types)

    def test_a_cell(self):
        data = matrix_to_dict(self.matrix())
        cell = next(
            c for c in data["cells"] if (c["family"], c["type"]) == ("hr", "technical")
        )
        assert cell == {
            "family": "hr",
            "type": "technical",
            "content_types": ["interview_question", "concept_note"],
            "recommended": True,
            "docs": 3,
            "fallback_docs": 0,
            "status": OK,
            "shares_with": ["case"],
        }

    def test_a_cell_that_is_not_recommended(self):
        data = matrix_to_dict(self.matrix())
        cell = next(
            c for c in data["cells"] if (c["family"], c["type"]) == ("hr", "case")
        )
        assert cell["recommended"] is False

    def test_gap_carries_the_general_count(self):
        rows = docs("general", "experience", 2)
        data = matrix_to_dict(collect_matrix(FakeStore(rows), NOW))
        gap = next(
            g
            for g in data["gaps"]
            if g["family"] == "hr" and "behavioral" in g["types"]
        )
        assert gap["fallback_docs"] == 2

    def test_gaps_follow_the_matrix(self):
        m = self.matrix()
        data = matrix_to_dict(m)
        groups = m.gap_groups()
        assert len(data["gaps"]) == len(groups)
        assert data["gaps"][0] == {
            "family": groups[0].family_id,
            "types": list(groups[0].type_ids),
            "content_types": list(groups[0].content_types),
            "docs": groups[0].docs,
            "fallback_docs": groups[0].fallback_docs,
            "status": groups[0].status,
        }


class TestFormatReport:
    def rows(self):
        return (
            docs("marketing", "interview_question", 4)  # technical ok (4)
            + docs("marketing", "experience", 1)  # behavioral thin (1)
            + docs("general", "experience", 2)
            + docs("sales", "interview_question", 1)
        )

    def text(self, top=15):
        return format_report(collect_matrix(FakeStore(self.rows()), NOW), top)

    def row_of(self, text, family):
        return next(
            line.split()
            for line in text.splitlines()
            if line.startswith(f"  {family} ")
        )

    def test_header_and_summary(self):
        text = self.text()
        assert "at least 3 documents per cell" in text
        assert "Counted 8 documents." in text
        assert "Cells a type is usually asked for: 76 (of 96)." in text

    def test_grid_markers(self):
        text = self.text()
        columns = ["technical", "behavioral", "situational", "case"]
        header = next(
            line.split() for line in text.splitlines() if line.startswith("  family")
        )
        assert header[1:5] == columns
        marketing = dict(zip(header[1:], self.row_of(text, "marketing")[1:]))
        assert marketing["technical"] == "4"  # ok: bare number
        assert marketing["behavioral"] == "1~"  # thin
        assert marketing["board"] == "(5)"  # not usually asked: in brackets
        finance = dict(zip(header[1:], self.row_of(text, "finance")[1:]))
        assert finance["technical"] == "0!"  # gap

    def test_not_needed_shows_a_dash(self):
        quiet = type("C", (), {"status": "not_needed", "recommended": True, "docs": 0})
        assert coverage_report._cell_text(quiet) == "-"

    def test_gap_list_is_cut_at_top(self):
        text = self.text(top=2)
        assert "(2 of " in text
        assert "... and " in text and "(use --top 0)" in text
        assert len([x for x in text.splitlines() if x.startswith("  gap")]) == 2

    def test_top_zero_lists_everything(self):
        matrix = collect_matrix(FakeStore(self.rows()), NOW)
        text = format_report(matrix, 0)
        listed = [x for x in text.splitlines() if x.startswith(("  gap", "  thin"))]
        assert len(listed) == len(matrix.gap_groups())
        assert "... and" not in text

    def test_a_gap_line_names_types_content_and_fallback(self):
        text = self.text(top=0)
        line = next(
            x
            for x in text.splitlines()
            if x.startswith("  gap") and "healthcare" in x and "behavioral" in x
        )
        assert "for behavioral, phone-screen" in line
        assert "<- behavioral_question, experience" in line
        assert "(general: 2)" in line

    def test_thin_lines_are_labelled_thin(self):
        assert any(x.startswith("  thin") for x in self.text(top=0).splitlines())

    def test_nothing_to_ingest_when_everything_is_covered(self):
        rows = []
        matrix = collect_matrix(FakeStore([]), NOW)
        for family in matrix.families:
            for ct in (
                "interview_question",
                "concept_note",
                "behavioral_question",
                "experience",
                "company_pattern",
            ):
                rows += docs(family, ct, 3)
        text = format_report(collect_matrix(FakeStore(rows), NOW))
        assert "None: every cell" in text
        assert "most urgent first" not in text
        assert "What to ingest" in text
        assert "listed together" not in text
        assert "thin 0, gap 0" in text


class TestMain:
    def run(self, capsys, argv=(), store=None):
        store = store or FakeStore(docs("healthcare", "experience", 3))
        code = main(list(argv), store=store, now_ts=NOW)
        return code, capsys.readouterr().out

    def test_uses_the_clock_when_no_time_is_given(self, capsys):
        rows = [
            chunk("gone", "healthcare", "experience", expires_at_ts=1),
            chunk("kept", "healthcare", "experience", expires_at_ts=9_999_999_999),
        ]
        code = main(["--json"], store=FakeStore(rows))
        summary = json.loads(capsys.readouterr().out)["summary"]
        assert code == 0
        assert (summary["counted_docs"], summary["expired_docs"]) == (1, 1)

    def test_prints_the_report(self, capsys):
        code, out = self.run(capsys)
        assert code == 0
        assert "Content coverage" in out and "What to ingest" in out

    def test_a_gap_does_not_change_the_exit_status(self, capsys):
        code, out = self.run(capsys, store=FakeStore([]))
        assert code == 0
        assert "gap 76" in out

    def test_json(self, capsys):
        code, out = self.run(capsys, ["--json"])
        data = json.loads(out)
        assert code == 0
        assert data["summary"]["recommended_cells"] == 76
        assert len(data["cells"]) == 96

    def test_json_lists_every_gap_whatever_top_says(self, capsys):
        _, out = self.run(capsys, ["--json", "--top", "1"])
        assert len(json.loads(out)["gaps"]) > 1

    def test_minimum(self, capsys):
        _, out = self.run(capsys, ["--minimum", "4"])
        assert "at least 4 documents per cell" in out

    def test_top_zero_lists_all_gaps(self, capsys):
        _, out = self.run(capsys, ["--top", "0"])
        assert "... and" not in out
        assert " of " in out

    def test_top(self, capsys):
        _, out = self.run(capsys, ["--top", "1"])
        assert " (1 of " in out

    @pytest.mark.parametrize(
        "argv",
        [["--minimum", "0"], ["--minimum", "x"], ["--top", "-1"], ["--top", "x"]],
    )
    def test_bad_numbers_are_refused(self, argv, capsys):
        with pytest.raises(SystemExit) as stop:
            main(argv, store=FakeStore([]), now_ts=NOW)
        assert stop.value.code == 2

    def test_checks_the_connection_first(self, capsys):
        code, out = self.run(capsys, store=DownStore([]))
        assert code == 1
        assert "Cannot reach ChromaDB: refused" in out
        assert "CHROMA_HOST" in out

    def test_nothing_is_read_when_the_connection_fails(self, capsys):
        store = DownStore([])
        self.run(capsys, store=store)
        assert store.calls == []

    def test_missing_collection_is_reported(self, capsys):
        store = FakeStore([], collections=[])
        code, out = self.run(capsys, store=store)
        assert code == 1
        assert out.startswith("Error: the collection 'interview_knowledge' does not")

    def test_a_read_failure_is_reported(self, capsys):
        code, out = self.run(capsys, store=BrokenStore([]))
        assert code == 1
        assert "Could not read the knowledge from ChromaDB: boom" in out

    def test_it_only_reads_the_interview_collection(self, capsys):
        store = FakeStore(docs("hr", "experience", 3))
        self.run(capsys, store=store)
        assert {name for name, _ in store.calls} == {INTERVIEW_COLLECTION}
        assert store.beats == 1
