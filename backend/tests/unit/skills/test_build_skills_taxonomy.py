"""Unit tests for scripts/build_skills_taxonomy.py.

Every input here is tiny and invented. No test reads the real ESCO or O*NET
downloads (they are git-ignored), and nothing touches the network. The .xlsx test
files are written by hand with the standard library, which also checks that the
reader needs no spreadsheet package.
"""

import gzip
import json
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from scripts import build_skills_taxonomy as bt

ESCO_HEADER = [
    "conceptType",
    "conceptUri",
    "skillType",
    "reuseLevel",
    "preferredLabel",
    "altLabels",
    "hiddenLabels",
    "status",
    "modifiedDate",
]


def uuid(n: int) -> str:
    return f"00000000-0000-4000-8000-{n:012d}"


def esco_row(
    n, label, *, alt="", kind="skill/competence", reuse="cross-sector", **extra
):
    row = {
        "conceptType": "KnowledgeSkillCompetence",
        "conceptUri": f"http://data.europa.eu/esco/skill/{uuid(n)}",
        "skillType": kind,
        "reuseLevel": reuse,
        "preferredLabel": label,
        "altLabels": alt,
        "hiddenLabels": "",
        "status": "released",
        "modifiedDate": "2025-01-01T00:00:00Z",
    }
    row.update(extra)
    return row


def onet_row(
    name, *, soc="11-1011.00", category="Spreadsheet software", hot="N", demand="N"
):
    return {
        "O*NET-SOC Code": soc,
        "Title": "Some Title",
        "Workplace Example": name,
        "Element ID": "2.E.1",
        "Element Name": category,
        "Hot Technology": hot,
        "In Demand": demand,
    }


def build(esco_rows, onet_rows, **kw):
    kw.setdefault("esco_version", "1.2.1")
    kw.setdefault("onet_version", "31.1")
    kw.setdefault("min_esco_skills", 1)
    kw.setdefault("min_onet_names", 1)
    return bt.build_extract(esco_rows, onet_rows, **kw)


def by_id(extract):
    return {s["id"]: s for s in extract["skills"]}


# ---------------------------------------------------------------------------
# A hand-made .xlsx
# ---------------------------------------------------------------------------


def make_xlsx(path: Path, rows, *, shared=True, extra_sheet=False):
    """Write a minimal .xlsx. Cells that are strings go to the shared strings table."""
    strings: list[str] = []

    def cell(ref, value):
        if value is None:
            return ""
        if isinstance(value, (int, float)):
            return f'<c r="{ref}"><v>{value}</v></c>'
        if shared:
            strings.append(value)
            return f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'

    def column_letter(i):
        return chr(ord("A") + i)

    body = []
    for r, row in enumerate(rows, start=1):
        cells = "".join(
            cell(f"{column_letter(c)}{r}", v)
            for c, v in enumerate(row)
            if v is not None
        )
        body.append(f'<row r="{r}">{cells}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    sheet = f'<worksheet {ns}><sheetData>{"".join(body)}</sheetData></worksheet>'
    sheets = '<sheet name="Data" sheetId="1" r:id="rId1"/>'
    rels = '<Relationship Id="rId1" Type="x" Target="worksheets/data1.xml"/>'
    if extra_sheet:
        sheets += '<sheet name="Other" sheetId="2" r:id="rId2"/>'
        rels += '<Relationship Id="rId2" Type="x" Target="worksheets/data2.xml"/>'
    workbook = (
        f'<workbook {ns} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/'
        f'relationships"><sheets>{sheets}</sheets></workbook>'
    )
    rel_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            f'<Relationships xmlns="{rel_ns}">{rels}</Relationships>',
        )
        zf.writestr("xl/worksheets/data1.xml", sheet)
        if extra_sheet:
            other = f'<worksheet {ns}><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>WRONG</t></is></c></row></sheetData></worksheet>'
            zf.writestr("xl/worksheets/data2.xml", other)
        if shared:
            items = "".join(f"<si><t>{escape(s)}</t></si>" for s in strings)
            zf.writestr("xl/sharedStrings.xml", f"<sst {ns}>{items}</sst>")
    return path


class TestReadXlsx:
    def test_reads_rows_and_numbers(self, tmp_path):
        path = make_xlsx(tmp_path / "a.xlsx", [["Name", "Count"], ["Excel", 12]])
        assert list(bt.read_xlsx_rows(path)) == [["Name", "Count"], ["Excel", "12"]]

    def test_inline_strings_work_without_a_shared_table(self, tmp_path):
        path = make_xlsx(tmp_path / "a.xlsx", [["Name"], ["Excel"]], shared=False)
        assert list(bt.read_xlsx_rows(path)) == [["Name"], ["Excel"]]

    def test_empty_cell_in_the_middle_keeps_columns_in_place(self, tmp_path):
        path = make_xlsx(tmp_path / "a.xlsx", [["A", "B", "C"], ["x", None, "z"]])
        assert list(bt.read_xlsx_rows(path))[1] == ["x", "", "z"]

    def test_trailing_empty_cells_are_cut(self, tmp_path):
        path = make_xlsx(tmp_path / "a.xlsx", [["A", "B", "C"], ["x", None, None]])
        assert list(bt.read_xlsx_rows(path))[1] == ["x"]

    def test_text_is_unescaped(self, tmp_path):
        path = make_xlsx(tmp_path / "a.xlsx", [["Name"], ["R&D <tools>"]])
        assert list(bt.read_xlsx_rows(path))[1] == ["R&D <tools>"]

    def test_only_the_first_sheet_is_read(self, tmp_path):
        path = make_xlsx(tmp_path / "a.xlsx", [["Name"], ["Excel"]], extra_sheet=True)
        assert list(bt.read_xlsx_rows(path)) == [["Name"], ["Excel"]]

    def test_rich_text_and_phonetic_hints(self, tmp_path):
        path = tmp_path / "rich.xlsx"
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr(
                "xl/sharedStrings.xml",
                f"<sst {ns}><si><r><t>Mic</t></r><r><t>rosoft</t></r>"
                "<rPh><t>HINT</t></rPh></si></sst>",
            )
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                f'<worksheet {ns}><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c>'
                "</row></sheetData></worksheet>",
            )
        assert list(bt.read_xlsx_rows(path)) == [["Microsoft"]]

    def test_not_a_zip_is_an_error(self, tmp_path):
        path = tmp_path / "bad.xlsx"
        path.write_text("hello")
        with pytest.raises(bt.TaxonomyBuildError, match="not a readable .xlsx"):
            list(bt.read_xlsx_rows(path))

    def test_dangling_shared_string_is_an_error(self, tmp_path):
        path = tmp_path / "bad.xlsx"
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                f'<worksheet {ns}><sheetData><row r="1"><c r="A1" t="s"><v>5</v></c>'
                "</row></sheetData></worksheet>",
            )
        with pytest.raises(bt.TaxonomyBuildError, match="missing shared string"):
            list(bt.read_xlsx_rows(path))

    def test_missing_worksheet_is_an_error(self, tmp_path):
        path = tmp_path / "empty.xlsx"
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("hello.txt", "x")
        with pytest.raises(bt.TaxonomyBuildError, match="no worksheet"):
            list(bt.read_xlsx_rows(path))


class TestReadTable:
    def test_xlsx_becomes_dicts(self, tmp_path):
        path = make_xlsx(
            tmp_path / "a.xlsx", [["Name", "Count"], ["Excel", 12], ["Word"]]
        )
        assert bt.read_table(path) == [
            {"Name": "Excel", "Count": "12"},
            {"Name": "Word", "Count": ""},
        ]

    def test_blank_rows_are_skipped(self, tmp_path):
        path = make_xlsx(tmp_path / "a.xlsx", [["Name"], [None], ["Excel"]])
        assert bt.read_table(path) == [{"Name": "Excel"}]

    def test_csv_with_a_line_break_inside_a_cell(self, tmp_path):
        path = tmp_path / "a.csv"
        path.write_text('name,alt\nExcel,"one\ntwo"\n', encoding="utf-8")
        assert bt.read_table(path) == [{"name": "Excel", "alt": "one\ntwo"}]

    def test_tab_delimited_text_and_a_byte_order_mark(self, tmp_path):
        path = tmp_path / "a.txt"
        path.write_text("\ufeffName\tCount\nExcel\t12\n", encoding="utf-8")
        assert bt.read_table(path) == [{"Name": "Excel", "Count": "12"}]

    def test_header_names_are_stripped(self, tmp_path):
        path = tmp_path / "a.csv"
        path.write_text(" name , alt \nx,y\n", encoding="utf-8")
        assert bt.read_table(path) == [{"name": "x", "alt": "y"}]

    def test_file_with_no_rows_is_an_error(self, tmp_path):
        path = tmp_path / "a.csv"
        path.write_text("\n\n", encoding="utf-8")
        with pytest.raises(bt.TaxonomyBuildError, match="no rows"):
            bt.read_table(path)

    def test_unknown_file_type_is_an_error(self, tmp_path):
        path = tmp_path / "a.json"
        path.write_text("{}")
        with pytest.raises(bt.TaxonomyBuildError, match="unsupported"):
            bt.read_table(path)


# ---------------------------------------------------------------------------
# Finding files and versions
# ---------------------------------------------------------------------------


class TestFindFiles:
    def test_finds_a_nested_file(self, tmp_path):
        target = tmp_path / "a" / "b" / "skills_en.csv"
        target.parent.mkdir(parents=True)
        target.write_text("x")
        assert bt.find_single_file(tmp_path, ("skills_en.csv",), "ESCO") == target

    def test_two_copies_are_an_error(self, tmp_path):
        for sub in ("one", "two"):
            (tmp_path / sub).mkdir()
            (tmp_path / sub / "skills_en.csv").write_text("x")
        with pytest.raises(bt.TaxonomyBuildError, match="more than one"):
            bt.find_single_file(tmp_path, ("skills_en.csv",), "ESCO")

    def test_nothing_found_is_an_error(self, tmp_path):
        with pytest.raises(bt.TaxonomyBuildError, match="none of"):
            bt.find_single_file(tmp_path, ("skills_en.csv",), "ESCO")

    def test_missing_folder_is_an_error(self, tmp_path):
        with pytest.raises(bt.TaxonomyBuildError, match="folder not found"):
            bt.find_single_file(tmp_path / "nope", ("x",), "ESCO")

    def test_first_name_in_the_list_wins_when_present(self, tmp_path):
        (tmp_path / "Software Skills.xlsx").write_text("x")
        (tmp_path / "Technology Skills.xlsx").write_text("x")
        found = bt.find_single_file(tmp_path, bt.ONET_FILE_NAMES, "O*NET")
        assert found.name == "Software Skills.xlsx"

    def test_older_technology_skills_name_still_works(self, tmp_path):
        (tmp_path / "Technology Skills.xlsx").write_text("x")
        found = bt.find_single_file(tmp_path, bt.ONET_FILE_NAMES, "O*NET")
        assert found.name == "Technology Skills.xlsx"


class TestVersions:
    def test_esco_version_from_the_folder_name(self):
        path = Path(
            "raw/ESCO dataset - v1.2.1 - classification - en - csv/skills_en.csv"
        )
        assert bt.parse_esco_version(path) == "1.2.1"

    def test_esco_version_unknown(self):
        assert bt.parse_esco_version(Path("raw/esco/skills_en.csv")) is None

    def test_onet_version_from_the_read_me(self, tmp_path):
        (tmp_path / "Read Me.txt").write_text(
            "O*NET 31.1 Database\nDecember 2026 Release"
        )
        assert bt.parse_onet_version(tmp_path / "Software Skills.xlsx") == "31.1"

    def test_onet_version_from_the_folder_name_without_a_read_me(self, tmp_path):
        folder = tmp_path / "db_30_2_excel"
        folder.mkdir()
        assert bt.parse_onet_version(folder / "Software Skills.xlsx") == "30.2"

    def test_onet_version_unknown(self, tmp_path):
        assert bt.parse_onet_version(tmp_path / "x.xlsx") is None


# ---------------------------------------------------------------------------
# ESCO
# ---------------------------------------------------------------------------


class TestLoadEsco:
    def test_fields_of_a_kept_skill(self):
        rows = [
            esco_row(
                1, "manage staff", alt="lead staff\ndirect staff", reuse="Cross-Sector"
            )
        ]
        entries, stats = bt.load_esco_skills(rows, min_skills=1)
        assert entries == [
            {
                "id": f"esco:{uuid(1)}",
                "label": "manage staff",
                "alt": ["lead staff", "direct staff"],
                "src": "esco",
                "kind": "skill",
                "reuse": "cross-sector",
            }
        ]
        assert stats["kept"] == 1 and stats["with_alt_labels"] == 1

    def test_id_is_lower_case_and_taken_from_the_address(self):
        row = esco_row(1, "x")
        row["conceptUri"] = row["conceptUri"].upper().replace("HTTP", "http")
        row["conceptUri"] = row["conceptUri"].replace("/SKILL/", "/skill/")
        entries, _ = bt.load_esco_skills([row], min_skills=1)
        assert entries[0]["id"] == f"esco:{uuid(1)}"

    def test_knowledge_kind(self):
        entries, _ = bt.load_esco_skills(
            [esco_row(1, "x", kind="knowledge")], min_skills=1
        )
        assert entries[0]["kind"] == "knowledge"

    def test_blank_type_and_reuse_become_none_and_are_counted(self):
        entries, stats = bt.load_esco_skills(
            [esco_row(1, "ICT safety", kind="", reuse="")], min_skills=1
        )
        assert entries[0]["kind"] is None and entries[0]["reuse"] is None
        assert stats["without_skill_type"] == 1

    def test_alt_labels_are_cleaned(self):
        alt = "lead staff\r\n  Lead   Staff \n\nmanage staff\nMANAGE STAFF\n---\ndirect staff"
        entries, _ = bt.load_esco_skills(
            [esco_row(1, "manage staff", alt=alt)], min_skills=1
        )
        # "Lead Staff" repeats "lead staff"; "manage staff" repeats the preferred label;
        # "---" has no letters.
        assert entries[0]["alt"] == ["lead staff", "direct staff"]

    def test_labels_are_kept_as_published(self):
        entries, _ = bt.load_esco_skills(
            [esco_row(1, "Python (computer programming)", alt="Python 3K")],
            min_skills=1,
        )
        assert entries[0]["label"] == "Python (computer programming)"
        assert entries[0]["alt"] == ["Python 3K"]

    def test_hidden_labels_are_not_kept_but_are_counted(self):
        rows = [esco_row(1, "x", hiddenLabels="secret misspelling")]
        entries, stats = bt.load_esco_skills(rows, min_skills=1)
        assert "secret misspelling" not in json.dumps(entries)
        assert stats["with_hidden_labels_not_kept"] == 1

    def test_rows_that_are_not_usable_are_skipped_and_counted(self):
        rows = [
            esco_row(1, "kept"),
            esco_row(2, "old", status="deprecated"),
            esco_row(3, "other", conceptType="Occupation"),
            esco_row(4, "bad", conceptUri="http://example.org/not-a-skill"),
            esco_row(5, "---"),
        ]
        entries, stats = bt.load_esco_skills(rows, min_skills=1)
        assert [e["label"] for e in entries] == ["kept"]
        assert stats["skipped_not_released"] == 1
        assert stats["skipped_other_concept_type"] == 1
        assert stats["skipped_bad_uri"] == 1
        assert stats["skipped_no_label"] == 1

    def test_repeated_concept_keeps_the_newest_row(self):
        rows = [
            esco_row(1, "pumps", alt="old alt", modifiedDate="2025-07-31T09:41:33Z"),
            esco_row(1, "pumps", alt="new alt", modifiedDate="2025-11-26T10:07:57Z"),
        ]
        entries, stats = bt.load_esco_skills(rows, min_skills=1)
        assert len(entries) == 1 and entries[0]["alt"] == ["new alt"]
        assert stats["duplicate_rows_dropped"] == 1

    def test_repeated_concept_newest_row_first_in_file(self):
        rows = [
            esco_row(1, "pumps", alt="new alt", modifiedDate="2025-11-26T10:07:57Z"),
            esco_row(1, "pumps", alt="old alt", modifiedDate="2025-07-31T09:41:33Z"),
        ]
        entries, _ = bt.load_esco_skills(rows, min_skills=1)
        assert entries[0]["alt"] == ["new alt"]

    def test_repeated_concept_with_equal_dates_keeps_the_first(self):
        rows = [esco_row(1, "pumps", alt="first"), esco_row(1, "pumps", alt="second")]
        entries, _ = bt.load_esco_skills(rows, min_skills=1)
        assert entries[0]["alt"] == ["first"]

    def test_counts_after_a_repeat_are_not_doubled(self):
        rows = [
            esco_row(1, "pumps", alt="a", hiddenLabels="h", modifiedDate="2025-01-01"),
            esco_row(1, "pumps", alt="b", hiddenLabels="h", modifiedDate="2025-02-01"),
        ]
        _, stats = bt.load_esco_skills(rows, min_skills=1)
        assert stats["with_alt_labels"] == 1
        assert stats["with_hidden_labels_not_kept"] == 1

    def test_two_skills_with_the_same_label_stay_separate(self):
        rows = [esco_row(1, "sql", kind="knowledge"), esco_row(2, "sql")]
        entries, _ = bt.load_esco_skills(rows, min_skills=1)
        assert len(entries) == 2

    def test_missing_column_is_an_error(self):
        row = esco_row(1, "x")
        del row["altLabels"]
        with pytest.raises(bt.TaxonomyBuildError, match="altLabels"):
            bt.load_esco_skills([row], min_skills=1)

    def test_too_few_skills_is_an_error(self):
        with pytest.raises(bt.TaxonomyBuildError, match="right file"):
            bt.load_esco_skills([esco_row(1, "x")], min_skills=2)

    def test_no_rows_is_an_error(self):
        with pytest.raises(bt.TaxonomyBuildError, match="no rows"):
            bt.load_esco_skills([], min_skills=1)


def test_label_index_covers_preferred_and_alternative_labels():
    entries, _ = bt.load_esco_skills(
        [
            esco_row(1, "Manage Staff", alt="Lead the Staff"),
            esco_row(2, "lead the staff"),
        ],
        min_skills=1,
    )
    index = bt.esco_label_index(entries)
    assert index["manage staff"] == {f"esco:{uuid(1)}"}
    assert index["lead the staff"] == {f"esco:{uuid(1)}", f"esco:{uuid(2)}"}


# ---------------------------------------------------------------------------
# O*NET
# ---------------------------------------------------------------------------


class TestSlugify:
    @pytest.mark.parametrize(
        "key, slug",
        [
            ("microsoft excel", "microsoft-excel"),
            ("c++", "c-plus-plus"),
            ("c#", "c-sharp"),
            ("node.js", "node-dot-js"),
            (".net", "dot-net"),
            ("adobe systems adobe photoshop", "adobe-systems-adobe-photoshop"),
        ],
    )
    def test_slug(self, key, slug):
        assert bt.slugify(key) == slug

    def test_other_scripts_give_no_slug(self):
        assert bt.slugify("\u8868\u8a08\u7b97") == ""


class TestLoadOnet:
    def tools(self, rows, esco_rows=(), **kw):
        entries, _ = bt.load_esco_skills(
            list(esco_rows) or [esco_row(1, "filler")], min_skills=1
        )
        index = bt.esco_label_index(entries)
        kw.setdefault("min_names", 1)
        return bt.load_onet_tools(rows, index, **kw)

    def test_fields_of_a_new_tool(self):
        rows = [
            onet_row("Microsoft Excel", soc="11-1011.00", hot="Y", demand="N"),
            onet_row("Microsoft Excel", soc="13-2011.00", hot="Y", demand="Y"),
            onet_row("Microsoft Excel", soc="13-2011.00", category="Data tools"),
        ]
        tools, stats = self.tools(rows)
        assert tools == [
            {
                "id": "onet:microsoft-excel",
                "label": "Microsoft Excel",
                "alt": [],
                "src": "onet",
                "kind": "tool",
                "reuse": None,
                "categories": ["Data tools", "Spreadsheet software"],
                "hot": True,
                "in_demand": True,
                "occupations": 2,
            }
        ]
        assert stats["added"] == 1 and stats["distinct_names"] == 1

    def test_flags_stay_false_when_no_row_says_yes(self):
        tools, _ = self.tools([onet_row("Some Tool")])
        assert tools[0]["hot"] is False and tools[0]["in_demand"] is False

    def test_name_already_in_esco_is_not_added(self):
        tools, stats = self.tools(
            [onet_row("JavaScript"), onet_row("Obscure Tool")],
            esco_rows=[esco_row(1, "JavaScript")],
        )
        assert [t["label"] for t in tools] == ["Obscure Tool"]
        assert stats["already_in_esco"] == 1

    def test_name_matching_an_esco_alt_label_is_not_added(self):
        tools, stats = self.tools(
            [onet_row("Python")],
            esco_rows=[esco_row(1, "Python (computer programming)", alt="Python")],
        )
        assert tools == [] and stats["already_in_esco"] == 1

    def test_name_that_fits_several_esco_skills_is_left_out(self):
        tools, stats = self.tools(
            [onet_row("SQL")],
            esco_rows=[esco_row(1, "SQL", kind="knowledge"), esco_row(2, "SQL")],
        )
        assert tools == [] and stats["skipped_ambiguous_in_esco"] == 1

    def test_spellings_that_normalise_alike_become_one_tool(self):
        rows = [onet_row("Node.js"), onet_row("Node.js"), onet_row("NODE.JS")]
        tools, stats = self.tools(rows)
        assert len(tools) == 1 and tools[0]["label"] == "Node.js"
        assert stats["distinct_names"] == 1

    def test_names_with_the_same_id_are_merged(self):
        # "c plus plus" and "c++" normalise differently but give the same id.
        rows = [
            onet_row("C++"),
            onet_row("C++"),
            onet_row("C plus plus", soc="99-0000.00"),
        ]
        tools, stats = self.tools(rows)
        assert len(tools) == 1
        assert tools[0]["label"] == "C++" and tools[0]["alt"] == ["C plus plus"]
        assert tools[0]["occupations"] == 2
        assert stats["merged_same_id"] == 1

    def test_label_choice_does_not_depend_on_file_order(self):
        forward = [onet_row("Tool X"), onet_row("TOOL X")]
        backward = list(reversed(forward))
        assert self.tools(forward)[0] == self.tools(backward)[0]

    def test_vendor_prefixed_names_are_kept_whole(self):
        tools, _ = self.tools([onet_row("Adobe Systems Adobe Photoshop")])
        assert tools[0]["id"] == "onet:adobe-systems-adobe-photoshop"

    def test_rows_without_a_name_or_id_are_skipped(self):
        rows = [
            onet_row(""),
            onet_row("???"),
            onet_row("\u8868\u8a08\u7b97"),
            onet_row("Real Tool"),
        ]
        tools, stats = self.tools(rows)
        assert [t["label"] for t in tools] == ["Real Tool"]
        assert stats["skipped_no_name"] == 2 and stats["skipped_no_id"] == 1

    def test_older_example_column_name_is_accepted(self):
        row = onet_row("Old Tool")
        row["Example"] = row.pop("Workplace Example")
        tools, _ = self.tools([row])
        assert tools[0]["label"] == "Old Tool"

    def test_only_the_name_column_is_required(self):
        tools, _ = self.tools([{"Workplace Example": "Bare Tool"}])
        assert tools[0]["categories"] == [] and tools[0]["occupations"] == 0

    def test_missing_name_column_is_an_error(self):
        with pytest.raises(bt.TaxonomyBuildError, match="Workplace Example"):
            self.tools([{"Title": "x"}])

    def test_too_few_names_is_an_error(self):
        with pytest.raises(bt.TaxonomyBuildError, match="right file"):
            self.tools([onet_row("One")], min_names=2)

    def test_no_rows_is_an_error(self):
        with pytest.raises(bt.TaxonomyBuildError, match="no rows"):
            self.tools([])


# ---------------------------------------------------------------------------
# The extract
# ---------------------------------------------------------------------------


class TestBuildExtract:
    def sample(self):
        esco = [
            esco_row(2, "JavaScript", alt="JS\nECMAScript", kind="knowledge"),
            esco_row(1, "manage staff"),
        ]
        onet = [onet_row("JavaScript"), onet_row("Microsoft Excel", hot="Y")]
        return esco, onet

    def test_skills_are_sorted_by_id_and_ids_are_unique(self):
        extract, _ = build(*self.sample())
        ids = [s["id"] for s in extract["skills"]]
        assert ids == sorted(ids) and len(ids) == len(set(ids))
        assert ids == [f"esco:{uuid(1)}", f"esco:{uuid(2)}", "onet:microsoft-excel"]

    def test_meta_records_sources_versions_and_the_adaptation(self):
        extract, _ = build(*self.sample())
        meta = extract["meta"]
        assert meta["format_version"] == bt.FORMAT_VERSION
        assert meta["normalise_version"] == bt.NORMALISE_VERSION
        assert meta["adapted"] is True and "not the official ESCO" in meta["notice"]
        assert meta["sources"]["esco"]["version"] == "1.2.1"
        assert meta["sources"]["esco"]["skills"] == 2
        assert meta["sources"]["onet"]["version"] == "31.1"
        assert meta["sources"]["onet"]["tools_added"] == 1
        assert meta["counts"] == {"skills": 3}

    def test_meta_holds_file_names_only_and_no_build_time(self):
        extract, _ = build(*self.sample())
        assert set(extract["meta"]) == {
            "format_version",
            "normalise_version",
            "adapted",
            "notice",
            "sources",
            "counts",
        }
        sources = json.dumps(extract["meta"]["sources"])
        assert "/" not in sources and "\\" not in sources

    def test_the_same_input_gives_the_same_extract(self):
        esco, onet = self.sample()
        first, _ = build(esco, onet)
        second, _ = build(list(reversed(esco)), list(reversed(onet)))
        assert bt.render_extract(first) == bt.render_extract(second)

    def test_report_counts(self):
        _, stats = build(*self.sample())
        assert stats["onet"]["already_in_esco"] == 1
        assert stats["index"]["labels"] == 4  # manage staff, javascript, js, ecmascript

    def test_shared_labels_are_counted(self):
        esco = [esco_row(1, "sql", kind="knowledge"), esco_row(2, "sql")]
        _, stats = build(esco, [onet_row("Other")])
        assert stats["index"]["labels_shared_by_several_esco_skills"] == 1

    def test_default_size_checks_apply(self):
        with pytest.raises(bt.TaxonomyBuildError, match="right file"):
            bt.build_extract(
                [esco_row(1, "x")], [onet_row("y")], esco_version="1", onet_version="1"
            )


class TestRender:
    def extract(self):
        return build([esco_row(1, "caf\u00e9 skill")], [onet_row("Tool")])[0]

    def test_output_is_valid_json_with_one_skill_per_line(self):
        text = bt.render_extract(self.extract())
        assert text.endswith("\n")
        parsed = json.loads(text)
        assert parsed == self.extract()
        skill_lines = [ln for ln in text.splitlines() if ln.startswith('    {"id"')]
        assert len(skill_lines) == len(parsed["skills"]) == 2

    def test_non_ascii_text_is_written_as_is(self):
        assert "caf\u00e9 skill" in bt.render_extract(self.extract())

    def test_plain_file_round_trip(self, tmp_path):
        path = tmp_path / "out" / "skills.json"
        bt.write_extract(self.extract(), path)
        assert json.loads(path.read_text(encoding="utf-8")) == self.extract()

    def test_gzip_file_round_trip_and_same_bytes_each_time(self, tmp_path):
        first, second = tmp_path / "a.json.gz", tmp_path / "b.json.gz"
        bt.write_extract(self.extract(), first)
        bt.write_extract(self.extract(), second)
        assert first.read_bytes() == second.read_bytes()
        assert json.loads(gzip.decompress(first.read_bytes())) == self.extract()


# ---------------------------------------------------------------------------
# The command line
# ---------------------------------------------------------------------------


@pytest.fixture
def raw_dir(tmp_path, monkeypatch):
    """A raw folder shaped like the real downloads, with tiny files in it."""
    monkeypatch.setattr(bt, "MIN_ESCO_SKILLS", 1)
    monkeypatch.setattr(bt, "MIN_ONET_NAMES", 1)
    esco_dir = (
        tmp_path / "raw" / "esco" / "ESCO dataset - v1.2.1 - classification - en - csv"
    )
    esco_dir.mkdir(parents=True)
    import csv

    with (esco_dir / "skills_en.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ESCO_HEADER)
        writer.writeheader()
        writer.writerow(esco_row(1, "manage staff", alt="lead staff\ndirect staff"))
        writer.writerow(esco_row(2, "JavaScript", kind="knowledge"))
    onet_dir = tmp_path / "raw" / "onet" / "db_31_1_excel"
    onet_dir.mkdir(parents=True)
    (onet_dir / "Read Me.txt").write_text(
        "O*NET 31.1 Database\nDecember 2026 Release\n"
    )
    make_xlsx(
        onet_dir / "Software Skills.xlsx",
        [
            [
                "O*NET-SOC Code",
                "Title",
                "Workplace Example",
                "Element ID",
                "Element Name",
                "Hot Technology",
                "In Demand",
            ],
            [
                "11-1011.00",
                "Chief Executives",
                "Microsoft Excel",
                "2.E.1",
                "Spreadsheet software",
                "Y",
                "Y",
            ],
            [
                "11-1011.00",
                "Chief Executives",
                "JavaScript",
                "2.E.2",
                "Web software",
                "N",
                "N",
            ],
        ],
    )
    return tmp_path / "raw"


class TestCommandLine:
    def test_writes_the_extract_and_reports(self, raw_dir, tmp_path, capsys):
        out = tmp_path / "out" / "skills.json"
        assert bt.main(["--raw-dir", str(raw_dir), "--out", str(out)]) == 0
        extract = json.loads(out.read_text(encoding="utf-8"))
        assert [s["id"] for s in extract["skills"]] == [
            f"esco:{uuid(1)}",
            f"esco:{uuid(2)}",
            "onet:microsoft-excel",
        ]
        assert extract["meta"]["sources"]["esco"]["version"] == "1.2.1"
        assert extract["meta"]["sources"]["onet"]["version"] == "31.1"
        report = capsys.readouterr().out
        assert "ESCO 1.2.1" in report and "O*NET 31.1" in report
        assert "1 already in ESCO, 1 added" in report

    def test_dry_run_writes_nothing(self, raw_dir, tmp_path, capsys):
        out = tmp_path / "out" / "skills.json"
        assert bt.main(["--raw-dir", str(raw_dir), "--out", str(out), "--dry-run"]) == 0
        assert not out.exists() and not out.parent.exists()
        assert "Dry run: nothing was written" in capsys.readouterr().out

    def test_default_output_is_the_plain_json_file_inside_the_package(self):
        assert bt.DEFAULT_OUTPUT.name == "skills.v1.json"
        assert bt.DEFAULT_OUTPUT.parent == bt.BACKEND_ROOT / "app" / "skills" / "data"

    def test_default_raw_folder_is_git_ignored_one(self):
        assert bt.DEFAULT_RAW_DIR == bt.REPO_ROOT / "data" / "taxonomy" / "raw"

    def test_missing_raw_folder_exits_with_1(self, tmp_path, capsys):
        assert bt.main(["--raw-dir", str(tmp_path / "nope"), "--dry-run"]) == 1
        assert "folder not found" in capsys.readouterr().err

    def test_versions_can_be_given_by_hand(self, raw_dir, tmp_path):
        (raw_dir / "onet" / "db_31_1_excel" / "Read Me.txt").unlink()
        renamed = raw_dir / "onet" / "plain"
        (raw_dir / "onet" / "db_31_1_excel").rename(renamed)
        args = ["--raw-dir", str(raw_dir), "--dry-run"]
        assert bt.main(args) == 1
        assert bt.main([*args, "--onet-version", "31.1"]) == 0

    def test_unknown_esco_version_is_reported(self, raw_dir, capsys):
        folder = next((raw_dir / "esco").iterdir())
        folder.rename(raw_dir / "esco" / "download")
        assert bt.main(["--raw-dir", str(raw_dir), "--dry-run"]) == 1
        assert "--esco-version" in capsys.readouterr().err
        assert (
            bt.main(["--raw-dir", str(raw_dir), "--dry-run", "--esco-version", "1.2.1"])
            == 0
        )

    def test_explicit_file_paths(self, raw_dir, tmp_path):
        esco = next((raw_dir / "esco").rglob("skills_en.csv"))
        onet = next((raw_dir / "onet").rglob("Software Skills.xlsx"))
        args = [
            "--raw-dir",
            str(tmp_path / "empty"),
            "--esco-file",
            str(esco),
            "--onet-file",
            str(onet),
            "--dry-run",
        ]
        assert bt.main(args) == 0

    def test_explicit_file_that_does_not_exist(self, raw_dir, tmp_path, capsys):
        args = [
            "--raw-dir",
            str(raw_dir),
            "--esco-file",
            str(tmp_path / "nope.csv"),
            "--dry-run",
        ]
        assert bt.main(args) == 1
        assert "not found" in capsys.readouterr().err

    def test_a_bad_input_never_leaves_a_partial_output(self, raw_dir, tmp_path):
        esco = next((raw_dir / "esco").rglob("skills_en.csv"))
        esco.write_text("wrong,columns\n1,2\n", encoding="utf-8")
        out = tmp_path / "out.json"
        assert bt.main(["--raw-dir", str(raw_dir), "--out", str(out)]) == 1
        assert not out.exists()

    def test_the_report_does_not_hide_skipped_rows(self, raw_dir, capsys):
        esco = next((raw_dir / "esco").rglob("skills_en.csv"))
        text = esco.read_text(encoding="utf-8")
        esco.write_text(text.replace("released", "deprecated", 1), encoding="utf-8")
        assert bt.main(["--raw-dir", str(raw_dir), "--dry-run"]) == 0
        assert "1 skipped (not released)" in capsys.readouterr().out
