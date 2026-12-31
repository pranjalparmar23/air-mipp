"""Tests for evals.privacy: what counts as personal data in a golden set, and what does not.

The scanner is tried on small strings first, then on files in a temporary folder. The last
tests read the real datasets folder and fail if a golden set holds something that looks like
personal data.
"""

import json
from pathlib import Path

import pytest

from evals import privacy as pv
from evals.freeze import DATASETS_DIR, dataset_files
from evals.privacy import (
    Finding,
    Report,
    describe,
    main,
    mask,
    refusal_lines,
    scan_directory,
    scan_file,
    scan_text,
    scan_value,
)


def kinds(text: str) -> list[str]:
    return [f.kind for f in scan_text(text)]


# ── masking ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, shown",
    [
        ("", "**"),
        ("a", "**"),
        ("ab", "**"),
        ("abc", "ab*"),
        ("abcdefg", "ab*****"),
        ("abcdefgh", "ab******"),
        ("a" * 40, "aa******"),
    ],
)
def test_mask_shows_two_characters_and_at_most_six_stars(text: str, shown: str) -> None:
    assert mask(text) == shown


def test_a_finding_never_holds_the_whole_value() -> None:
    (finding,) = scan_text("write to jane.doe@gmail.com today")
    assert finding == Finding("email", "ja******")
    assert "jane.doe" not in finding.shown and "gmail" not in finding.shown


# ── emails ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "jane@gmail.com",
        "jane.doe+work@company.co.uk",
        "J@Example.Evil.io",
        "a@notexample.com",
        "a@example.com.evil.io",
        "a@myexample.org",
        "a@test.com",
        "Contact: a@b.in.",
    ],
)
def test_a_real_looking_email_is_found(text: str) -> None:
    assert kinds(text) == ["email"]


@pytest.mark.parametrize(
    "text",
    [
        "a@example.com",
        "A@EXAMPLE.COM",
        "a@mail.example.org",
        "a@example.net",
        "a@host.invalid",
        "a@x.test",
        "a@foo.example",
        "a@box.localhost",
        "1234567890@example.com",
    ],
)
def test_an_email_on_a_reserved_domain_passes(text: str) -> None:
    assert scan_text(text) == []


def test_only_the_real_email_of_two_is_reported() -> None:
    assert kinds("a@example.com and b@gmail.com") == ["email"]


def test_text_with_an_at_sign_but_no_email_passes() -> None:
    assert scan_text("meet @ 5pm, user@host") == []


# ── phone numbers ────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "+91 98765 43210",
        "98765-43210",
        "9876543210",
        "+1 (212) 555-0200",
        "(212) 555-0200",
        "212.555.0300",
        "123456789",
        "07700 901123",
        "+44 7701 900123",
        "Call 98765 43210 now",
    ],
)
def test_a_phone_number_is_found(text: str) -> None:
    assert "phone" in kinds(text)


@pytest.mark.parametrize(
    "text",
    [
        "(212) 555-0100",
        "(212) 555-0199",
        "+1 212 555 0123",
        "212-555-0150",
        "1-800-555-0100",
        "07700 900000",
        "07700 900999",
        "+44 7700 900123",
        "447700900123",
        "7700 900123",
    ],
)
def test_a_number_in_a_reserved_range_passes(text: str) -> None:
    assert scan_text(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "2026-12-20",
        "added 2026-12-20 and 2026-12-29",
        "2018 - 2020 - 2022",
        "2018-2020",
        "12345678",
        "Python 3.12, 5.5 years, score 87.25",
        "ret-001",
        "about 150 words in 30 seconds",
        "1 2 3 4",
        "1 2 3 4 5 6 7 8",
        "2026-12-20 2026-12-29",
        "2026-12-20 - 2026-12-29",
        "1998 - 2002 - 2006",
        "98765 2026-12-20 43210",
        "abc9876543210",
        "9876543210x",
    ],
)
def test_dates_years_and_short_numbers_are_not_phone_numbers(text: str) -> None:
    assert scan_text(text) == []


def test_nine_digits_is_the_smallest_number_that_counts() -> None:
    assert kinds("12345678") == []
    assert kinds("123456789") == ["phone"]
    assert kinds("1 2 3 4 5 6 7 8") == []
    assert kinds("1 2 3 4 5 6 7 8 9") == ["phone"]


def test_a_year_range_with_a_number_that_is_not_a_year_is_a_phone_number() -> None:
    assert kinds("2018 - 2020 - 20231") == ["phone"]


def test_a_plus_sign_is_part_of_the_number_that_is_shown() -> None:
    (finding,) = scan_text("+91 98765 43210")
    assert finding.shown == "+9******"


def test_a_date_does_not_hide_a_phone_number_next_to_it() -> None:
    assert kinds("on 2026-12-20 call 98765 43210") == ["phone"]


def test_years_hide_nothing_when_a_number_is_mixed_in() -> None:
    assert kinds("2018 - 2020 - 98765 43210") == ["phone"]


# ── ID numbers ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    ["ABCDE1234F", "PAN is ABCDE1234F.", "123-45-6789", "1234 5678 9012"],
)
def test_an_id_number_is_found_once_and_not_as_a_phone(text: str) -> None:
    assert kinds(text) == ["id-number"]


@pytest.mark.parametrize(
    "text",
    [
        "ABCD1234F",
        "ABCDEF1234F",
        "ABCDE1234FG",
        "abcde1234f",
        "12-345-6789",
        "1234 5678",
    ],
)
def test_text_that_only_looks_a_little_like_an_id_number_passes(text: str) -> None:
    assert "id-number" not in kinds(text)


# ── profile links ────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "https://www.linkedin.com/in/jane-doe",
        "in.linkedin.com/in/jane-doe/",
        "linkedin.com/pub/jane-doe",
        "github.com/janedoe",
        "https://github.com/janedoe/",
        "twitter.com/jane",
        "x.com/jane",
        "instagram.com/jane.doe",
        "facebook.com/jane.doe",
        "x.com/jane/status/123",
        "instagram.com/jane/p/abc",
        "twitter.com/jane/likes",
    ],
)
def test_a_link_to_a_persons_profile_is_found(text: str) -> None:
    assert kinds(text) == ["profile-link"]


@pytest.mark.parametrize(
    "text",
    [
        "linkedin.com/in/example-jane",
        "linkedin.com/in/Example",
        "github.com/example",
        "github.com/janedoe/some-repo",
        "github.com/freeCodeCamp/freeCodeCamp",
        "linkedin.com/company/acme",
        "https://www.linkedin.com/learning/python",
        "x.com/share",
        "facebook.com/groups",
        "box.com/folder",
        "linux.com/news",
        "github.com/Example",
        "facebook.com/Groups",
        "ABCDE1234F@example.com",
    ],
)
def test_a_made_up_profile_a_repository_or_a_site_page_passes(text: str) -> None:
    assert scan_text(text) == []


# ── secrets ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "gsk_abcdefghijklmnopqrstuvwx",
        "sk-abcdefghijklmnopqrstuvwx",
        "ghp_abcdefghijklmnopqrstuvwx",
        "AKIAABCDEFGHIJKLMNOP",
        "Authorization: Bearer abcdefghijklmnopqrst",
        "https://site.io/x?token=abc123",
        "https://site.io/x?a=1&api_key=abc123",
        "https://site.io/x?password=hunter2",
        "https://user:secret@site.io/x",
    ],
)
def test_a_secret_is_found_and_is_not_also_called_an_email(text: str) -> None:
    assert kinds(text) == ["secret"]


@pytest.mark.parametrize(
    "text",
    [
        "sk-short",
        "the key idea is token-based",
        "https://site.io/x?page=2&sort=asc",
        "https://site.io/a:b/c",
    ],
)
def test_text_about_keys_and_tokens_is_not_a_secret(text: str) -> None:
    assert scan_text(text) == []


# ── JSON values ──────────────────────────────────────────────


def test_scan_value_gives_the_path_of_each_finding() -> None:
    value = {
        "input": {
            "resume": {
                "contact": {"email": "a@gmail.com"},
                "links": ["ok", "x.com/jane"],
            }
        },
        "notes": "fine",
    }
    assert scan_value(value) == [
        ("input.resume.contact.email", Finding("email", "a@******")),
        ("input.resume.links[1]", Finding("profile-link", "x.******")),
    ]


def test_scan_value_reads_a_phone_written_as_a_json_number() -> None:
    assert [w for w, _ in scan_value({"phone": 9876543210})] == ["phone"]


def test_scan_value_ignores_booleans_none_floats_and_short_numbers() -> None:
    assert scan_value({"a": True, "b": None, "c": 3.5, "d": 12345, "e": 0}) == []


def test_scan_value_does_not_read_keys() -> None:
    assert scan_value({"a@gmail.com": "fine"}) == []


def test_scan_value_names_a_top_level_string() -> None:
    assert scan_value("call 9876543210") == [("(line)", Finding("phone", "98******"))]


def test_scan_value_of_nothing_is_empty() -> None:
    assert scan_value({}) == [] and scan_value([]) == [] and scan_value("") == []


# ── files ────────────────────────────────────────────────────


def write(path: Path, *lines: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines) + "\n",
        encoding="utf-8",
    )
    return path


def test_a_clean_file_has_no_problems_and_is_counted(tmp_path: Path) -> None:
    path = write(
        tmp_path / "a.v1.jsonl", {"id": "x-001", "notes": "fine"}, "", {"id": "x-002"}
    )
    assert scan_file(path) == Report(1, 2, [])


def test_a_finding_names_the_file_the_line_the_field_and_the_kind(
    tmp_path: Path,
) -> None:
    path = write(
        tmp_path / "a.v1.jsonl",
        {"id": "x-001"},
        "",
        {"id": "x-002", "input": {"email": "jane@gmail.com"}},
    )
    report = scan_file(path)
    assert report.problems == ["a.v1.jsonl:3: input.email: email (ja******)"]
    assert (report.files, report.cases) == (1, 2)


def test_a_label_replaces_the_file_name(tmp_path: Path) -> None:
    path = write(tmp_path / "a.v1.jsonl", {"n": "x.com/jane"})
    assert (
        scan_file(path, "folder/a.v1.jsonl")
        .problems[0]
        .startswith("folder/a.v1.jsonl:1:")
    )


def test_a_line_that_is_not_json_is_scanned_as_text(tmp_path: Path) -> None:
    path = write(tmp_path / "a.v1.jsonl", "not json, call 9876543210")
    assert scan_file(path).problems == ["a.v1.jsonl:1: (line): phone (98******)"]


def test_every_finding_of_a_line_is_listed(tmp_path: Path) -> None:
    path = write(tmp_path / "a.v1.jsonl", {"a": "x@gmail.com", "b": "9876543210"})
    assert len(scan_file(path).problems) == 2


def test_the_report_never_repeats_the_value(tmp_path: Path) -> None:
    path = write(tmp_path / "a.v1.jsonl", {"a": "janedoe@gmail.com", "b": "9876543210"})
    text = " ".join(scan_file(path).problems)
    assert "janedoe" not in text and "gmail" not in text and "9876543210" not in text


def test_a_file_that_cannot_be_read_is_a_problem(tmp_path: Path) -> None:
    report = scan_file(tmp_path / "missing.v1.jsonl")
    assert report.files == 0
    assert report.problems[0].startswith("missing.v1.jsonl: cannot read")


# ── a folder ─────────────────────────────────────────────────


def test_scan_directory_reads_every_dataset_file_and_labels_it_with_its_key(
    tmp_path: Path,
) -> None:
    write(tmp_path / "one" / "a.v1.jsonl", {"id": "x"})
    write(tmp_path / "two" / "b.v1.jsonl", {"id": "y", "n": "jane@gmail.com"})
    write(tmp_path / "two" / "b.v2.jsonl", {"id": "y"}, {"id": "z"})
    report = scan_directory(tmp_path)
    assert (report.files, report.cases) == (3, 4)
    assert report.problems == ["two/b.v1.jsonl:1: n: email (ja******)"]


def test_scan_directory_skips_files_that_are_not_datasets(tmp_path: Path) -> None:
    write(tmp_path / "one" / "a.v1.jsonl", {"id": "x"})
    write(tmp_path / "one" / "README.md", "call 9876543210")
    write(tmp_path / "one" / "a.v1.baseline.json", {"n": "jane@gmail.com"})
    write(tmp_path / "one" / "notes.jsonl", {"n": "jane@gmail.com"})
    assert scan_directory(tmp_path).problems == []


def test_scan_directory_of_an_empty_folder_is_clean(tmp_path: Path) -> None:
    assert scan_directory(tmp_path) == Report(0, 0, [])


# ── the printed report and the command ───────────────────────


def test_describe_a_clean_report() -> None:
    assert (
        describe(Report(6, 100, []))
        == "No personal data found in 6 file(s), 100 case(s)."
    )


def test_describe_lists_every_problem_and_says_what_to_do() -> None:
    text = describe(
        Report(
            1,
            1,
            ["a.v1.jsonl:1: n: email (ja******)", "a.v1.jsonl:2: n: phone (98******)"],
        )
    )
    assert text.startswith("2 thing(s) that look like personal data:")
    assert "  a.v1.jsonl:1: n: email (ja******)" in text
    assert "  a.v1.jsonl:2: n: phone (98******)" in text
    assert "invented data only" in text and "reserved one" in text


def test_refusal_lines_of_nothing_is_empty() -> None:
    assert refusal_lines("a.v1.jsonl", []) == []


def test_refusal_lines_say_the_count_the_rule_and_how_to_see_them_all() -> None:
    lines = refusal_lines("a.v1.jsonl", ["a.v1.jsonl:1: n: email (ja******)"])
    assert lines[0].startswith(
        "a.v1.jsonl holds 1 thing(s) that look like personal data."
    )
    assert "invented data only" in lines[0] and "python -m evals.privacy" in lines[0]
    assert lines[1:] == ["a.v1.jsonl:1: n: email (ja******)"]


def test_refusal_lines_show_five_findings_and_count_the_rest() -> None:
    found = [f"f:{i}: n: email (ja******)" for i in range(1, 8)]
    lines = refusal_lines("f", found)
    assert "holds 7 thing(s)" in lines[0]
    assert lines[1:6] == found[:5] and lines[-1] == "... and 2 more"
    assert len(lines) == 7


def test_refusal_lines_of_exactly_five_say_nothing_about_more() -> None:
    found = [f"f:{i}: n: email (ja******)" for i in range(1, 6)]
    lines = refusal_lines("f", found)
    assert lines[1:] == found and not any("more" in line for line in lines)


def test_refusal_lines_can_show_another_number() -> None:
    found = [f"f:{i}: n: email (ja******)" for i in range(1, 5)]
    assert refusal_lines("f", found, shown=2)[1:] == [
        found[0],
        found[1],
        "... and 2 more",
    ]


def run(argv: list[str], directory: Path) -> tuple[int, str]:
    out: list[str] = []
    code = main(argv, directory=directory, printer=out.append)
    return code, "\n".join(out)


def test_main_on_a_clean_folder_exits_zero(tmp_path: Path) -> None:
    write(tmp_path / "one" / "a.v1.jsonl", {"id": "x"})
    code, out = run([], tmp_path)
    assert code == 0 and out == "No personal data found in 1 file(s), 1 case(s)."


def test_main_on_a_folder_with_a_finding_exits_one(tmp_path: Path) -> None:
    write(tmp_path / "one" / "a.v1.jsonl", {"id": "x", "n": "98765 43210"})
    code, out = run([], tmp_path)
    assert code == 1 and "one/a.v1.jsonl:1: n: phone" in out


def test_main_file_scans_that_file_and_not_the_folder(tmp_path: Path) -> None:
    write(tmp_path / "one" / "a.v1.jsonl", {"id": "x", "n": "98765 43210"})
    draft = write(tmp_path / "elsewhere" / "draft.jsonl", {"id": "y"})
    code, out = run(["--file", str(draft)], tmp_path)
    assert code == 0 and "1 file(s), 1 case(s)" in out


def test_main_file_that_is_missing_exits_one(tmp_path: Path) -> None:
    code, out = run(["--file", str(tmp_path / "nope.jsonl")], tmp_path)
    assert code == 1 and "cannot read" in out


def test_main_with_a_bad_argument_exits_two(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as stopped:
        run(["--nope"], tmp_path)
    assert stopped.value.code == 2


def test_main_prints_to_the_screen_by_default(tmp_path: Path, capsys) -> None:
    write(tmp_path / "one" / "a.v1.jsonl", {"id": "x"})
    assert main([], directory=tmp_path) == 0
    assert "No personal data found" in capsys.readouterr().out


# ── the rules written down in the module ─────────────────────


def test_the_reserved_domains_are_the_ones_of_rfc_2606() -> None:
    assert set(pv.RESERVED_DOMAINS) == {
        "example.com",
        "example.org",
        "example.net",
        "example",
        "invalid",
        "test",
        "localhost",
    }


def test_the_reserved_phone_ranges_are_fiction_ranges_only() -> None:
    assert len(pv.RESERVED_PHONES) == 2
    assert pv.RESERVED_PROFILE_PREFIX == "example"


# ── the real golden sets ─────────────────────────────────────


def test_the_real_golden_sets_hold_no_personal_data() -> None:
    report = scan_directory(DATASETS_DIR)
    assert report.problems == []


def test_the_scan_of_the_real_golden_sets_is_not_empty() -> None:
    report = scan_directory(DATASETS_DIR)
    assert report.files == len(dataset_files(DATASETS_DIR)) >= 6
    assert report.cases >= 300
