"""Guards for the written docs (Phase 9, task 18).

The README has a table of every endpoint. The API reference has the master list (its
"Endpoint index"). If someone adds an endpoint to one and forgets the other, a reader is
told something that is not true. These tests fail until both lists agree.

They also check that every link from the README and from the user guides to another file
in the repo points at a file that exists, so a renamed or deleted page is caught here and
not by a reader.

No network, no database, no model: the tests only read text files.
"""

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
README = REPO_ROOT / "README.md"
API_REFERENCE = REPO_ROOT / "docs" / "api" / "api-reference.md"
GUIDES_DIR = REPO_ROOT / "docs" / "guides"

# The guides that task 18 promised, one for each kind of reader.
EXPECTED_GUIDES = (
    "fresher.md",
    "career-changer.md",
    "experienced.md",
    "recruiter.md",
)

README_API_HEADING = "## The API"
INDEX_HEADING = "## 10. Endpoint index"

_ROW = re.compile(r"^\|\s*(GET|POST|PUT|PATCH|DELETE)\s*\|\s*`([^`]+)`\s*\|", re.M)
_TOTAL = re.compile(r"^Total: (\d+) endpoints", re.M)
_FENCE = re.compile(r"^```.*?^```", re.M | re.S)
_LINK = re.compile(r"\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


# ── helpers (tested below with small samples, so a broken parser cannot hide) ─────────


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def section(text: str, heading: str) -> str:
    """The text from `heading` (a line such as "## The API") to the next "## " heading.

    Raises ValueError when the heading is not there, so a renamed heading fails loudly.
    """
    match = re.search(rf"^{re.escape(heading)}\s*$", text, re.M)
    if match is None:
        raise ValueError(f"heading {heading!r} not found")
    rest = text[match.end() :]
    following = re.search(r"^## ", rest, re.M)
    return rest[: following.start()] if following else rest


def endpoint_rows(text: str) -> list[tuple[str, str]]:
    """Every (METHOD, path) table row in the text, in order."""
    return [(m.group(1), m.group(2)) for m in _ROW.finditer(text)]


def total_line(text: str) -> int | None:
    """The number in a line such as "Total: 36 endpoints (...)", or None."""
    match = _TOTAL.search(text)
    return int(match.group(1)) if match else None


def relative_links(text: str) -> list[str]:
    """Link targets that point at a file in the repo, without any "#section" part.

    Web links, mail links and links to a place in the same page are left out. So is
    anything inside a fenced code block, where `](` is just code.
    """
    found = []
    for target in _LINK.findall(_FENCE.sub("", text)):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I):  # http:, https:, mailto: ...
            continue
        path = target.split("#", 1)[0]
        if path:
            found.append(path)
    return found


def missing_links(page: Path) -> list[str]:
    """The relative links on `page` whose target does not exist."""
    return [
        target
        for target in relative_links(read(page))
        if not (page.parent / target).exists()
    ]


def guide_pages() -> list[Path]:
    return sorted(GUIDES_DIR.glob("*.md"))


# ── the helpers on small samples ────────────────────────────────────────────────────

SAMPLE_TABLE = """\
| Method | Path | What it does |
|---|---|---|
| GET | `/health` | Checks that the app is running |
| POST | `/api/auth/login` | Logs in |
| DELETE | `/api/admin/users/{user_id}` | Placeholder |
| FETCH | `/not/a/method` | Ignored |
| GET | health | Ignored: no backticks |
| GET | `/no/closing/bar` and then text
text before | GET | `/not/at/line/start` |
Some prose with a GET `/inside/prose` that is not a row.
"""


def test_endpoint_rows_reads_method_and_path_in_order() -> None:
    assert endpoint_rows(SAMPLE_TABLE) == [
        ("GET", "/health"),
        ("POST", "/api/auth/login"),
        ("DELETE", "/api/admin/users/{user_id}"),
    ]


def test_endpoint_rows_reads_the_index_style_with_more_columns() -> None:
    row = "| GET | `/api/x` | Logged in | [6](#6-candidate-endpoints) |"
    assert endpoint_rows(row) == [("GET", "/api/x")]


def test_endpoint_rows_of_text_without_a_table_is_empty() -> None:
    assert endpoint_rows("Nothing here.") == []


def test_total_line_reads_the_number() -> None:
    text = "intro\n\nTotal: 36 endpoints (3 of them admin stubs).\n"
    assert total_line(text) == 36


def test_total_line_is_none_when_missing() -> None:
    assert total_line("There are many endpoints.") is None


def test_total_line_needs_the_word_endpoints() -> None:
    assert total_line("Total: 3 files\n") is None


def test_total_line_must_start_the_line() -> None:
    assert total_line("In all, Total: 5 endpoints.") is None


def test_section_stops_at_the_next_second_level_heading() -> None:
    text = "## One\nfirst\n### Sub\ninside\n## Two\nsecond\n"
    assert section(text, "## One") == "\nfirst\n### Sub\ninside\n"


def test_section_runs_to_the_end_when_nothing_follows() -> None:
    assert section("## Last\nbody\n", "## Last") == "\nbody\n"


def test_section_does_not_match_a_longer_heading() -> None:
    with pytest.raises(ValueError):
        section("## The API reference\nbody\n", "## The API")


def test_section_raises_for_a_missing_heading() -> None:
    with pytest.raises(ValueError, match="not found"):
        section("## Other\nbody\n", "## The API")


def test_relative_links_keeps_files_and_drops_the_fragment() -> None:
    text = "[a](docs/a.md) [b](docs/b.md#part) [c](../c.md)"
    assert relative_links(text) == ["docs/a.md", "docs/b.md", "../c.md"]


def test_relative_links_skips_web_mail_and_same_page_links() -> None:
    text = (
        "[w](https://example.com) [h](http://example.com/x.md) "
        "[m](mailto:a@example.com) [s](#top) [f](docs/real.md)"
    )
    assert relative_links(text) == ["docs/real.md"]


def test_relative_links_skips_code_blocks() -> None:
    text = "```bash\necho [x](not/a/link.md)\n```\n[y](docs/y.md)\n"
    assert relative_links(text) == ["docs/y.md"]


def test_relative_links_ignores_a_link_title() -> None:
    assert relative_links('[t](docs/t.md "A title")') == ["docs/t.md"]


def test_relative_links_counts_an_image() -> None:
    assert relative_links("![logo](images/logo.png)") == ["images/logo.png"]


def test_missing_links_reports_only_the_files_that_are_gone(tmp_path: Path) -> None:
    (tmp_path / "here.md").write_text("x", encoding="utf-8")
    page = tmp_path / "page.md"
    page.write_text("[a](here.md) [b](gone.md) [c](https://example.com)", "utf-8")
    assert missing_links(page) == ["gone.md"]


def test_missing_links_resolves_from_the_page_folder_not_the_repo_root(
    tmp_path: Path,
) -> None:
    (tmp_path / "top.md").write_text("x", encoding="utf-8")
    sub = tmp_path / "sub"
    sub.mkdir()
    page = sub / "page.md"
    page.write_text("[up](../top.md) [wrong](top.md)", encoding="utf-8")
    assert missing_links(page) == ["top.md"]


# ── the real docs ────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def index_text() -> str:
    return section(read(API_REFERENCE), INDEX_HEADING)


@pytest.fixture(scope="module")
def readme_api_text() -> str:
    return section(read(README), README_API_HEADING)


def test_the_api_index_is_not_empty(index_text: str) -> None:
    # If the parser stopped finding rows, the comparison below would pass on two empty lists.
    assert len(endpoint_rows(index_text)) > 30


def test_the_api_index_has_no_repeated_endpoint(index_text: str) -> None:
    rows = endpoint_rows(index_text)
    assert len(rows) == len(set(rows))


def test_the_api_index_total_matches_its_rows(index_text: str) -> None:
    assert total_line(index_text) == len(endpoint_rows(index_text))


def test_the_readme_lists_the_same_endpoints_as_the_api_index(
    index_text: str, readme_api_text: str
) -> None:
    in_index = set(endpoint_rows(index_text))
    in_readme = set(endpoint_rows(readme_api_text))
    assert in_readme == in_index, (
        f"In the API index but not the README table: {sorted(in_index - in_readme)}. "
        f"In the README table but not the API index: {sorted(in_readme - in_index)}."
    )


def test_the_readme_lists_no_endpoint_twice(readme_api_text: str) -> None:
    rows = endpoint_rows(readme_api_text)
    assert len(rows) == len(set(rows))


def test_the_readme_total_matches_the_api_index_total(
    index_text: str, readme_api_text: str
) -> None:
    assert total_line(readme_api_text) == total_line(index_text)


def test_the_readme_total_matches_its_own_rows(readme_api_text: str) -> None:
    assert total_line(readme_api_text) == len(endpoint_rows(readme_api_text))


def test_every_expected_guide_exists() -> None:
    missing = [name for name in EXPECTED_GUIDES if not (GUIDES_DIR / name).is_file()]
    assert missing == []


def test_the_guide_link_checks_cover_every_expected_guide() -> None:
    # The parametrised link check below runs once for each page found, so a folder that
    # lost its pages would otherwise make it quietly check fewer of them.
    assert set(EXPECTED_GUIDES) <= {page.name for page in guide_pages()}


def test_the_readme_links_to_every_guide() -> None:
    linked = {Path(target).name for target in relative_links(read(README))}
    unlinked = [page.name for page in guide_pages() if page.name not in linked]
    assert unlinked == [], f"The README does not link to: {unlinked}"


def test_the_readme_links_all_point_at_files_that_exist() -> None:
    assert missing_links(README) == []


@pytest.mark.parametrize("page", guide_pages(), ids=lambda p: p.name)
def test_the_guide_links_all_point_at_files_that_exist(page: Path) -> None:
    assert missing_links(page) == []


def test_the_readme_has_links_to_check() -> None:
    # Guards the guard: a link parser that finds nothing would make the tests above pass.
    assert len(relative_links(read(README))) >= 10
