"""Tests for the content coverage matrix (app.rag.coverage, Phase 9 task 15).

Pure Python: the rows are small dicts shaped like the metadata stored with a chunk. The
last class runs the shipped registries (roles.yaml and interview_types.yaml) against no
content at all, which pins the 96 and 76 cells counted in Decision 4.
"""

import pytest

from app.rag import coverage
from app.rag.coverage import (
    GAP,
    MIN_DOCS_PER_CELL,
    NOT_NEEDED,
    OK,
    THIN,
    build_matrix,
    count_docs,
)
from app.registry.interview_types import InterviewType, QuestionRange

NOW = 1_800_000_000


def row(doc="d1", domain="marketing", content_type="interview_question", **extra):
    """One chunk's metadata, valid unless a field is overridden."""
    base = {
        "doc_id": doc,
        "domain": domain,
        "content_type": content_type,
        "source_id": "src",
        "url": f"https://example.org/{doc}",
        "expires_at_ts": NOW + 1000,
    }
    base.update(extra)
    return base


def kind(type_id, families, content_types, selectable=True):
    return InterviewType(
        id=type_id,
        label=type_id,
        description="x",
        delivery="conversation",
        selectable=selectable,
        focus=("x",),
        recommended_families=tuple(families),
        recommended_levels=("mid",),
        content_types=tuple(content_types),
        questions=QuestionRange(1, 6, 10),
        minutes=30,
    )


QUESTIONS = kind("alpha", ["marketing", "sales"], ["interview_question"])
STORIES = kind("beta", ["marketing"], ["experience", "behavioral_question"])


def matrix(rows, types=(QUESTIONS, STORIES), families=("marketing", "sales"), **kw):
    return build_matrix(rows, NOW, families=families, types=types, **kw)


class TestCountDocs:
    def test_counts_documents_not_chunks(self):
        rows = [row("d1"), row("d1"), row("d1"), row("d2")]
        found = count_docs(rows, NOW).docs
        assert found[("marketing", "interview_question")] == {"d1", "d2"}

    def test_domain_and_content_type_ignore_case_and_spaces(self):
        found = count_docs([row(domain=" Marketing ", content_type="Experience")], NOW)
        assert ("marketing", "experience") in found.docs

    @pytest.mark.parametrize(
        "field", ["doc_id", "domain", "content_type", "source_id", "url"]
    )
    @pytest.mark.parametrize("bad", [None, "", "   ", 7])
    def test_row_without_a_sourced_field_is_ignored(self, field, bad):
        found = count_docs([row(**{field: bad}), row("ok")], NOW)
        assert found.ignored_rows == 1
        assert found.docs == {("marketing", "interview_question"): {"ok"}}

    def test_missing_key_is_ignored(self):
        broken = row()
        del broken["url"]
        assert count_docs([broken], NOW).ignored_rows == 1

    def test_expiry_boundary(self):
        found = count_docs(
            [
                row("old", expires_at_ts=NOW),
                row("older", expires_at_ts=NOW - 1),
                row("new", expires_at_ts=NOW + 1),
            ],
            NOW,
        )
        assert found.docs == {("marketing", "interview_question"): {"new"}}
        assert found.expired_docs == 2

    def test_expired_documents_are_counted_once(self):
        rows = [row("old", expires_at_ts=1), row("old", expires_at_ts=1)]
        assert count_docs(rows, NOW).expired_docs == 1

    def test_a_document_with_one_live_chunk_is_not_expired(self):
        rows = [row("d1", expires_at_ts=1), row("d1", expires_at_ts=NOW + 5)]
        found = count_docs(rows, NOW)
        assert found.expired_docs == 0
        assert found.docs == {("marketing", "interview_question"): {"d1"}}

    def test_no_expiry_means_not_expired(self):
        no_expiry = row("d1")
        del no_expiry["expires_at_ts"]
        found = count_docs([no_expiry], NOW)
        assert found.expired_docs == 0
        assert found.docs == {("marketing", "interview_question"): {"d1"}}

    @pytest.mark.parametrize("bad", ["soon", True, [1]])
    def test_unreadable_expiry_is_ignored(self, bad):
        found = count_docs([row(expires_at_ts=bad)], NOW)
        assert found.ignored_rows == 1
        assert found.docs == {}

    def test_float_expiry_is_read(self):
        found = count_docs([row(expires_at_ts=float(NOW + 1))], NOW)
        assert found.docs

    def test_accepts_a_generator(self):
        found = count_docs((row(f"d{i}") for i in range(3)), NOW)
        assert len(found.docs[("marketing", "interview_question")]) == 3

    def test_no_rows(self):
        found = count_docs([], NOW)
        assert (found.docs, found.expired_docs, found.ignored_rows) == ({}, 0, 0)


class TestCells:
    def test_status_at_each_boundary(self):
        assert MIN_DOCS_PER_CELL == 3
        for n, status in [(0, GAP), (1, THIN), (2, THIN), (3, OK), (4, OK)]:
            m = matrix([row(f"d{i}") for i in range(n)])
            assert m.cell("marketing", "alpha").status == status, n

    def test_minimum_can_be_changed(self):
        rows = [row("d1"), row("d2")]
        assert matrix(rows, minimum=2).cell("marketing", "alpha").status == OK
        assert matrix(rows, minimum=3).cell("marketing", "alpha").status == THIN

    def test_counts_only_the_family_and_the_types_content(self):
        rows = [
            row("a", "marketing", "interview_question"),
            row("b", "sales", "interview_question"),
            row("c", "marketing", "experience"),
            row("d", "marketing", "concept_note"),
        ]
        m = matrix(rows)
        assert m.cell("marketing", "alpha").docs == 1
        assert m.cell("sales", "alpha").docs == 1
        assert m.cell("marketing", "beta").docs == 1
        assert m.cell("sales", "beta").docs == 0

    def test_a_types_content_types_are_added_together(self):
        rows = [
            row("a", content_type="experience"),
            row("b", content_type="behavioral_question"),
            row("c", content_type="behavioral_question"),
        ]
        assert matrix(rows).cell("marketing", "beta").docs == 3

    def test_general_documents_are_counted_apart(self):
        rows = [row("g1", "general"), row("g2", "general"), row("m1")]
        cell = matrix(rows).cell("marketing", "alpha")
        assert (cell.docs, cell.fallback_docs) == (1, 2)
        assert cell.status == THIN

    def test_general_documents_never_fill_a_cell(self):
        cell = matrix([row(f"g{i}", "general") for i in range(5)]).cell(
            "marketing", "alpha"
        )
        assert (cell.docs, cell.fallback_docs, cell.status) == (0, 5, GAP)

    def test_recommended_flag(self):
        m = matrix([])
        assert m.cell("marketing", "beta").recommended
        assert not m.cell("sales", "beta").recommended

    def test_a_cell_that_is_not_recommended_is_still_counted(self):
        m = matrix([row(f"d{i}", "sales", "experience") for i in range(3)])
        cell = m.cell("sales", "beta")
        assert (cell.recommended, cell.docs, cell.status) == (False, 3, OK)

    def test_type_with_no_content_types_needs_none(self):
        quiet = kind("quiet", ["marketing"], [])
        cell = matrix([row()], types=(quiet,)).cell("marketing", "quiet")
        assert (cell.status, cell.docs, cell.shares_with) == (NOT_NEEDED, 0, ())

    def test_two_types_without_content_do_not_share(self):
        a, b = kind("a", ["marketing"], []), kind("b", ["marketing"], [])
        assert matrix([], types=(a, b)).cell("marketing", "a").shares_with == ()

    def test_types_with_the_same_content_share(self):
        twin = kind("twin", ["marketing"], ["interview_question"])
        other = kind("other", ["marketing"], ["interview_question", "concept_note"])
        m = matrix([], types=(QUESTIONS, twin, other))
        assert m.cell("marketing", "alpha").shares_with == ("twin",)
        assert m.cell("marketing", "twin").shares_with == ("alpha",)
        assert m.cell("marketing", "other").shares_with == ()

    def test_sharing_ignores_the_order_of_content_types(self):
        one = kind("one", ["marketing"], ["experience", "concept_note"])
        two = kind("two", ["marketing"], ["concept_note", "experience"])
        assert matrix([], types=(one, two)).cell("marketing", "one").shares_with == (
            "two",
        )

    def test_cells_run_row_by_row(self):
        m = matrix([])
        assert m.families == ("marketing", "sales")
        assert m.types == ("alpha", "beta")
        assert [(c.family_id, c.type_id) for c in m.cells] == [
            ("marketing", "alpha"),
            ("marketing", "beta"),
            ("sales", "alpha"),
            ("sales", "beta"),
        ]

    def test_unknown_cell_raises(self):
        with pytest.raises(KeyError):
            matrix([]).cell("marketing", "nope")

    def test_row_order_does_not_matter(self):
        rows = [row(f"d{i}", ["marketing", "sales"][i % 2]) for i in range(6)]
        assert matrix(rows) == matrix(list(reversed(rows)))


class TestSummary:
    def test_counts_over_recommended_cells_only(self):
        rows = [row(f"d{i}") for i in range(3)] + [row("s1", "sales")]
        rows += [row(f"x{i}", "sales", "experience") for i in range(5)]
        summary = matrix(rows).summary()
        # recommended: marketing/alpha (3 docs), marketing/beta (0), sales/alpha (1)
        assert summary["recommended_cells"] == 3
        assert (summary[OK], summary[THIN], summary[GAP]) == (1, 1, 1)
        assert summary["total_cells"] == 4
        assert summary["minimum"] == 3

    def test_counts_not_needed_apart(self):
        quiet = kind("quiet", ["marketing"], [])
        summary = matrix([], types=(quiet,)).summary()
        assert (summary[NOT_NEEDED], summary[GAP], summary["recommended_cells"]) == (
            1,
            0,
            1,
        )

    def test_reports_what_was_set_aside(self):
        rows = [row("a"), row("b"), row("old", expires_at_ts=1), row("c", url="")]
        summary = matrix(rows).summary()
        assert summary["counted_docs"] == 2
        assert summary["expired_docs"] == 1
        assert summary["ignored_rows"] == 1

    def test_counted_docs_are_distinct_across_cells(self):
        assert matrix([row("a"), row("a"), row("b", "sales")]).counted_docs == 2


class TestGapGroups:
    def test_ok_cells_and_other_cells_are_left_out(self):
        rows = [row(f"d{i}") for i in range(3)]  # marketing/alpha is OK
        groups = matrix(rows).gap_groups()
        assert [(g.family_id, g.type_ids) for g in groups] == [
            ("marketing", ("beta",)),
            ("sales", ("alpha",)),
        ]  # sales/beta is not recommended, so it is not listed

    def test_types_that_share_content_are_one_group(self):
        twin = kind("twin", ["marketing"], ["interview_question"])
        groups = matrix(
            [], types=(QUESTIONS, twin), families=("marketing",)
        ).gap_groups()
        assert len(groups) == 1
        assert groups[0].type_ids == ("alpha", "twin")
        assert groups[0].content_types == ("interview_question",)

    def test_a_shared_pair_is_not_merged_across_families(self):
        twin = kind("twin", ["marketing", "sales"], ["interview_question"])
        types = (QUESTIONS, twin)
        assert len(matrix([], types=types).gap_groups()) == 2

    def test_gaps_come_before_thin_cells(self):
        rows = [row("only", "sales")]  # sales/alpha is thin; marketing cells are gaps
        statuses = [g.status for g in matrix(rows).gap_groups()]
        assert statuses == [GAP, GAP, THIN]

    def test_the_group_that_helps_more_types_comes_first(self):
        twin = kind("twin", ["sales"], ["interview_question"])
        types = (QUESTIONS, twin, STORIES)
        groups = matrix([], types=types).gap_groups()
        assert groups[0].type_ids == ("alpha", "twin")
        assert groups[0].family_id == "sales"

    def test_fewer_documents_come_first_among_equals(self):
        rows = [row("a", "marketing"), row("b", "marketing"), row("c", "sales")]
        groups = matrix(rows, types=(QUESTIONS,)).gap_groups()
        assert [(g.family_id, g.docs) for g in groups] == [
            ("sales", 1),
            ("marketing", 2),
        ]

    def test_ties_follow_registry_order(self):
        groups = matrix([]).gap_groups()
        assert [(g.family_id, g.type_ids) for g in groups] == [
            ("marketing", ("alpha",)),
            ("marketing", ("beta",)),
            ("sales", ("alpha",)),
        ]

    def test_group_carries_the_fallback_count(self):
        groups = matrix([row("g", "general")]).gap_groups()
        assert {g.fallback_docs for g in groups if "alpha" in g.type_ids} == {1}

    def test_nothing_to_list_when_everything_is_covered(self):
        rows = [row(f"q{i}", "marketing") for i in range(3)]
        rows += [row(f"s{i}", "sales") for i in range(3)]
        rows += [row(f"e{i}", "marketing", "experience") for i in range(3)]
        assert matrix(rows).gap_groups() == ()


class TestInput:
    @pytest.mark.parametrize("bad", [0, -1, 2.5, True, "3", None])
    def test_bad_minimum(self, bad):
        with pytest.raises(ValueError):
            matrix([], minimum=bad)

    @pytest.mark.parametrize("bad", ["now", True, None])
    def test_bad_clock(self, bad):
        with pytest.raises(TypeError):
            build_matrix([], bad, families=("marketing",), types=(QUESTIONS,))

    def test_repeated_family(self):
        with pytest.raises(ValueError):
            matrix([], families=("marketing", "marketing"))

    def test_repeated_type(self):
        with pytest.raises(ValueError):
            matrix([], types=(QUESTIONS, QUESTIONS))

    def test_rows_may_be_a_generator(self):
        m = matrix(row(f"d{i}") for i in range(3))
        assert m.cell("marketing", "alpha").docs == 3

    def test_module_exposes_its_statuses(self):
        assert {OK, THIN, GAP, NOT_NEEDED} == {"ok", "thin", "gap", "not_needed"}
        assert coverage.MIN_DOCS_PER_CELL == 3


class TestShippedRegistries:
    """The real family and type files, with no content stored at all."""

    def test_cell_counts_match_decision_4(self):
        m = build_matrix([], NOW)
        assert len(m.families) == 12
        assert len(m.types) == 8
        assert len(m.cells) == 96
        assert len(m.recommended_cells()) == 76

    def test_general_family_and_unrunnable_types_are_left_out(self):
        m = build_matrix([], NOW)
        assert "general" not in m.families
        assert not {"group-discussion", "presentation", "aptitude"} & set(m.types)

    def test_with_no_content_every_recommended_cell_is_a_gap(self):
        summary = build_matrix([], NOW).summary()
        assert summary[GAP] == 76
        assert (summary[OK], summary[THIN], summary[NOT_NEEDED]) == (0, 0, 0)

    def test_every_recommended_cell_is_in_exactly_one_group(self):
        m = build_matrix([], NOW)
        groups = m.gap_groups()
        assert sum(len(g.type_ids) for g in groups) == 76
        assert 0 < len(groups) < 76  # types that share content are merged
        for g in groups:
            for type_id in g.type_ids:
                assert m.cell(g.family_id, type_id).recommended

    def test_the_known_twins_share_content(self):
        m = build_matrix([], NOW)
        technical = m.cell("software-engineering", "technical")
        behavioral = m.cell("software-engineering", "behavioral")
        assert technical.shares_with == ("case",)
        assert behavioral.shares_with == ("phone-screen",)

    def test_a_real_family_and_type(self):
        rows = [
            row(f"nurse{i}", "healthcare", "behavioral_question") for i in range(3)
        ] + [row("nurse-x", "healthcare", "experience")]
        m = build_matrix(rows, NOW)
        assert m.cell("healthcare", "behavioral").docs == 4
        assert m.cell("healthcare", "behavioral").status == OK
        assert m.cell("healthcare", "technical").docs == 0
