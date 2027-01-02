"""Tests that keep the datasets index honest.

A golden set is registered in several places: `DATASETS`, `ID_PREFIX` and the `Case` union in
evals/cases.py, `FOLDERS` in the test builders, the folder on disk, and the table in
evals/datasets/README.md. If one of them is forgotten, a set is silently left out of a check
or a LangSmith upload. These tests fail when the places disagree.

The checks are small functions that take what they look at as arguments, so the first half
of this file tries them on broken input and the second half runs them on the real repo.
"""

import json
from pathlib import Path
from typing import get_args

import pytest

from evals import cases as cases_module
from evals.cases import DATASETS, DATASETS_DIR, ID_PATTERN, ID_PREFIX, Case
from evals.freeze import dataset_files, key_of
from tests.unit.evals import _builders

EVALS_DIR = Path(cases_module.__file__).parent
README = DATASETS_DIR / "README.md"

# Sets that are not an area of cases.py: they have their own case format and their own
# reader. folder -> (file name without ".v<N>.jsonl", id prefix).
OTHER_SETS = {"skills": ("mapping", "skm")}

GOOD_DATASETS = {"alpha": ("alpha_dir", "items"), "beta": ("beta_dir", "rows")}
GOOD_PREFIXES = {"alpha": "alp", "beta": "bet"}
GOOD_OTHER = {"extra_dir": ("lines", "ext")}
GOOD_UNION = ["alpha", "beta"]


def union_areas() -> list[str]:
    """The area of every class in the Case union, in the order they are listed."""
    union = get_args(Case)[0]
    areas: list[str] = []
    for case_class in get_args(union):
        areas.extend(get_args(case_class.model_fields["area"].annotation))
    return areas


def registry_problems(
    datasets: dict[str, tuple[str, str]],
    prefixes: dict[str, str],
    union: list[str],
    others: dict[str, tuple[str, str]],
) -> list[str]:
    """Where DATASETS, ID_PREFIX, the Case union and the other sets disagree."""
    problems: list[str] = []
    if set(datasets) != set(prefixes):
        problems.append(
            "DATASETS and ID_PREFIX name different areas: "
            f"{sorted(set(datasets) ^ set(prefixes))}"
        )
    if len(union) != len(set(union)):
        problems.append(f"the Case union lists an area twice: {sorted(union)}")
    if set(union) != set(datasets):
        problems.append(
            "the Case union and DATASETS name different areas: "
            f"{sorted(set(union) ^ set(datasets))}"
        )

    all_prefixes = list(prefixes.values()) + [p for _, p in others.values()]
    if len(all_prefixes) != len(set(all_prefixes)):
        problems.append(f"an id prefix is used twice: {sorted(all_prefixes)}")
    for prefix in all_prefixes:
        if not ID_PATTERN.match(f"{prefix}-001"):
            problems.append(f"prefix '{prefix}' does not make an id like 'abc-001'")

    folders = [folder for folder, _ in datasets.values()] + list(others)
    if len(folders) != len(set(folders)):
        problems.append(f"a folder holds two sets: {sorted(folders)}")
    return problems


def disk_problems(
    directory: Path,
    datasets: dict[str, tuple[str, str]],
    others: dict[str, tuple[str, str]],
) -> list[str]:
    """Where the folders and files on disk differ from the registrations."""
    sets = {folder: name for folder, name in datasets.values()}
    sets.update({folder: name for folder, (name, _) in others.items()})

    problems: list[str] = []
    on_disk = {
        p.name
        for p in directory.iterdir()
        if p.is_dir() and not p.name.startswith((".", "_"))
    }
    for folder in sorted(on_disk - set(sets)):
        problems.append(f"folder '{folder}' is not registered as a set")
    for folder in sorted(set(sets) - on_disk):
        problems.append(f"folder '{folder}' is registered but is not on disk")
    for folder in sorted(set(sets) & on_disk):
        if not (directory / folder / "README.md").is_file():
            problems.append(f"folder '{folder}' has no README.md")

    for path in dataset_files(directory):
        folder, _, rest = key_of(path, directory).partition("/")
        name = rest.rsplit(".v", 1)[0]
        if folder in sets and name != sets[folder]:
            problems.append(
                f"{folder}/{rest}: the registered name in this folder is '{sets[folder]}'"
            )
    return problems


def readme_rows(text: str) -> dict[str, list[str]]:
    """The rows of the table of sets: area (without backticks) -> the cells of its row."""
    rows: dict[str, list[str]] = {}
    for line in text.splitlines():
        if not line.startswith("| `"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows[cells[0].strip("`")] = cells
    return rows


def readme_problems(
    text: str,
    datasets: dict[str, tuple[str, str]],
    prefixes: dict[str, str],
    others: dict[str, tuple[str, str]],
) -> list[str]:
    """Where the table of sets in the README differs from the registrations."""
    expected: dict[str, tuple[str, str]] = {}
    for area, (folder, name) in datasets.items():
        expected[area] = (f"{folder}/{name}.v<N>.jsonl", f"{prefixes[area]}-001")
    for folder, (name, prefix) in others.items():
        expected[folder] = (f"{folder}/{name}.v<N>.jsonl", f"{prefix}-001")

    rows = readme_rows(text)
    problems: list[str] = []
    for key in sorted(set(expected) - set(rows)):
        problems.append(f"the README table has no row for '{key}'")
    for key in sorted(set(rows) - set(expected)):
        problems.append(f"the README table has a row for '{key}', which is not a set")
    for key in sorted(set(expected) & set(rows)):
        path, an_id = expected[key]
        cells = rows[key]
        if cells[1] != f"`{path}`":
            problems.append(f"README row '{key}': the file should be `{path}`")
        if cells[2] != f"`{an_id}`":
            problems.append(f"README row '{key}': the case ids should be `{an_id}`")
    return problems


def runner_of(cells: list[str]) -> str:
    """The module name in the 'Runner' cell of a README row, such as 'evals.run_voice'."""
    return cells[4].strip("`")


# ── the checks on broken input ───────────────────────────────


def test_a_consistent_registry_has_no_problems() -> None:
    assert registry_problems(GOOD_DATASETS, GOOD_PREFIXES, GOOD_UNION, GOOD_OTHER) == []


def test_an_area_missing_from_id_prefix_is_found() -> None:
    problems = registry_problems(
        GOOD_DATASETS, {"alpha": "alp"}, GOOD_UNION, GOOD_OTHER
    )
    assert any("DATASETS and ID_PREFIX" in p and "beta" in p for p in problems)


def test_an_area_missing_from_the_case_union_is_found() -> None:
    problems = registry_problems(GOOD_DATASETS, GOOD_PREFIXES, ["alpha"], GOOD_OTHER)
    assert any("Case union and DATASETS" in p and "beta" in p for p in problems)


def test_an_area_in_the_case_union_but_not_in_datasets_is_found() -> None:
    problems = registry_problems(
        GOOD_DATASETS, GOOD_PREFIXES, [*GOOD_UNION, "gamma"], GOOD_OTHER
    )
    assert any("Case union and DATASETS" in p and "gamma" in p for p in problems)


def test_an_area_listed_twice_in_the_case_union_is_found() -> None:
    problems = registry_problems(
        GOOD_DATASETS, GOOD_PREFIXES, ["alpha", "beta", "beta"], GOOD_OTHER
    )
    assert any("lists an area twice" in p for p in problems)


def test_a_prefix_used_by_two_areas_is_found() -> None:
    problems = registry_problems(
        GOOD_DATASETS, {"alpha": "alp", "beta": "alp"}, GOOD_UNION, GOOD_OTHER
    )
    assert any("used twice" in p for p in problems)


def test_a_prefix_that_another_kind_of_set_uses_is_found() -> None:
    problems = registry_problems(
        GOOD_DATASETS, {"alpha": "alp", "beta": "ext"}, GOOD_UNION, GOOD_OTHER
    )
    assert any("used twice" in p for p in problems)


@pytest.mark.parametrize("prefix", ["al", "alph", "AL1", "al-", ""])
def test_a_prefix_that_does_not_make_an_id_is_found(prefix: str) -> None:
    problems = registry_problems(
        GOOD_DATASETS, {"alpha": prefix, "beta": "bet"}, GOOD_UNION, GOOD_OTHER
    )
    assert any("does not make an id" in p for p in problems)


def test_two_sets_in_one_folder_are_found() -> None:
    datasets = {"alpha": ("shared", "items"), "beta": ("shared", "rows")}
    problems = registry_problems(datasets, GOOD_PREFIXES, GOOD_UNION, GOOD_OTHER)
    assert any("two sets" in p for p in problems)


def test_another_set_in_the_folder_of_an_area_is_found() -> None:
    problems = registry_problems(
        GOOD_DATASETS, GOOD_PREFIXES, GOOD_UNION, {"alpha_dir": ("lines", "ext")}
    )
    assert any("two sets" in p for p in problems)


def make_tree(tmp_path: Path, files: dict[str, str]) -> Path:
    """A datasets folder: relative path -> text. A path ending in '/' makes a folder."""
    for relative, text in files.items():
        target = tmp_path / relative
        if relative.endswith("/"):
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
    return tmp_path


GOOD_TREE = {
    "alpha_dir/README.md": "x",
    "alpha_dir/items.v1.jsonl": '{"id": "alp-001"}\n',
    "beta_dir/README.md": "x",
    "beta_dir/rows.v1.jsonl": '{"id": "bet-001"}\n',
    "beta_dir/rows.v2.jsonl": '{"id": "bet-001"}\n',
    "extra_dir/README.md": "x",
    "extra_dir/lines.v1.jsonl": '{"id": "ext-001"}\n',
}


def test_a_matching_tree_has_no_problems(tmp_path: Path) -> None:
    make_tree(tmp_path, GOOD_TREE)
    assert disk_problems(tmp_path, GOOD_DATASETS, GOOD_OTHER) == []


def test_files_that_are_not_folders_and_hidden_folders_are_ignored(
    tmp_path: Path,
) -> None:
    make_tree(
        tmp_path,
        {
            **GOOD_TREE,
            "README.md": "x",
            "manifest.json": "{}",
            ".hidden/": "",
            "__pycache__/": "",
        },
    )
    assert disk_problems(tmp_path, GOOD_DATASETS, GOOD_OTHER) == []


def test_a_folder_that_is_not_registered_is_found(tmp_path: Path) -> None:
    make_tree(tmp_path, {**GOOD_TREE, "gamma_dir/README.md": "x"})
    problems = disk_problems(tmp_path, GOOD_DATASETS, GOOD_OTHER)
    assert problems == ["folder 'gamma_dir' is not registered as a set"]


def test_a_dataset_file_in_an_unregistered_folder_is_reported_once(
    tmp_path: Path,
) -> None:
    make_tree(
        tmp_path,
        {**GOOD_TREE, "gamma_dir/README.md": "x", "gamma_dir/g.v1.jsonl": "{}\n"},
    )
    problems = disk_problems(tmp_path, GOOD_DATASETS, GOOD_OTHER)
    assert problems == ["folder 'gamma_dir' is not registered as a set"]


def test_a_registered_folder_that_is_not_on_disk_is_found(tmp_path: Path) -> None:
    tree = {k: v for k, v in GOOD_TREE.items() if not k.startswith("beta_dir/")}
    make_tree(tmp_path, tree)
    problems = disk_problems(tmp_path, GOOD_DATASETS, GOOD_OTHER)
    assert problems == ["folder 'beta_dir' is registered but is not on disk"]


def test_a_folder_without_a_readme_is_found(tmp_path: Path) -> None:
    tree = {k: v for k, v in GOOD_TREE.items() if k != "alpha_dir/README.md"}
    make_tree(tmp_path, tree)
    problems = disk_problems(tmp_path, GOOD_DATASETS, GOOD_OTHER)
    assert problems == ["folder 'alpha_dir' has no README.md"]


def test_a_readme_that_is_a_folder_does_not_count(tmp_path: Path) -> None:
    tree = {k: v for k, v in GOOD_TREE.items() if k != "alpha_dir/README.md"}
    make_tree(tmp_path, {**tree, "alpha_dir/README.md/": ""})
    problems = disk_problems(tmp_path, GOOD_DATASETS, GOOD_OTHER)
    assert problems == ["folder 'alpha_dir' has no README.md"]


def test_a_dataset_file_with_an_unregistered_name_is_found(tmp_path: Path) -> None:
    make_tree(tmp_path, {**GOOD_TREE, "alpha_dir/stray.v1.jsonl": "{}\n"})
    problems = disk_problems(tmp_path, GOOD_DATASETS, GOOD_OTHER)
    assert problems == [
        "alpha_dir/stray.v1.jsonl: the registered name in this folder is 'items'"
    ]


def test_a_dataset_file_of_another_kind_of_set_is_checked_too(tmp_path: Path) -> None:
    make_tree(tmp_path, {**GOOD_TREE, "extra_dir/other.v3.jsonl": "{}\n"})
    problems = disk_problems(tmp_path, GOOD_DATASETS, GOOD_OTHER)
    assert problems == [
        "extra_dir/other.v3.jsonl: the registered name in this folder is 'lines'"
    ]


def test_a_baseline_file_is_not_taken_for_a_dataset(tmp_path: Path) -> None:
    make_tree(tmp_path, {**GOOD_TREE, "alpha_dir/items.v1.baseline.json": "{}"})
    assert disk_problems(tmp_path, GOOD_DATASETS, GOOD_OTHER) == []


GOOD_README = """# Golden sets

| Area | File | Case ids | What it tells us | Runner | Added in |
|---|---|---|---|---|---|
| `alpha` | `alpha_dir/items.v<N>.jsonl` | `alp-001` | Is alpha fine? | `evals.run_alpha` | Phase 1 |
| `beta` | `beta_dir/rows.v<N>.jsonl` | `bet-001` | Is beta fine? | `evals.run_beta` | Phase 2 |
| `extra_dir` | `extra_dir/lines.v<N>.jsonl` | `ext-001` | Is extra fine? | `evals.run_extra` | Phase 3 |
"""


def test_a_matching_readme_has_no_problems() -> None:
    assert readme_problems(GOOD_README, GOOD_DATASETS, GOOD_PREFIXES, GOOD_OTHER) == []


def test_the_header_and_separator_rows_are_not_taken_for_sets() -> None:
    assert set(readme_rows(GOOD_README)) == {"alpha", "beta", "extra_dir"}


def test_a_set_missing_from_the_readme_is_found() -> None:
    text = "\n".join(
        line for line in GOOD_README.splitlines() if not line.startswith("| `beta`")
    )
    problems = readme_problems(text, GOOD_DATASETS, GOOD_PREFIXES, GOOD_OTHER)
    assert "the README table has no row for 'beta'" in problems


def test_a_row_for_something_that_is_not_a_set_is_found() -> None:
    text = (
        GOOD_README
        + "| `ghost` | `g/g.v<N>.jsonl` | `gho-001` | ? | `evals.run_g` | ? |\n"
    )
    problems = readme_problems(text, GOOD_DATASETS, GOOD_PREFIXES, GOOD_OTHER)
    assert "the README table has a row for 'ghost', which is not a set" in problems


def test_a_wrong_file_in_a_row_is_found() -> None:
    text = GOOD_README.replace("alpha_dir/items", "alpha_dir/old")
    problems = readme_problems(text, GOOD_DATASETS, GOOD_PREFIXES, GOOD_OTHER)
    assert problems == [
        "README row 'alpha': the file should be `alpha_dir/items.v<N>.jsonl`"
    ]


def test_a_wrong_id_in_a_row_is_found() -> None:
    text = GOOD_README.replace("`bet-001`", "`xyz-001`")
    problems = readme_problems(text, GOOD_DATASETS, GOOD_PREFIXES, GOOD_OTHER)
    assert problems == ["README row 'beta': the case ids should be `bet-001`"]


def test_the_runner_is_read_from_its_cell() -> None:
    assert runner_of(readme_rows(GOOD_README)["alpha"]) == "evals.run_alpha"


# ── the real repo ────────────────────────────────────────────


def test_the_real_registrations_agree() -> None:
    problems = registry_problems(DATASETS, ID_PREFIX, union_areas(), OTHER_SETS)
    assert problems == []


def test_the_case_union_is_read_correctly() -> None:
    assert sorted(union_areas()) == sorted(DATASETS)
    assert len(union_areas()) == 10


def test_every_real_id_prefix_makes_ids_the_case_check_accepts() -> None:
    for area, prefix in ID_PREFIX.items():
        assert ID_PATTERN.match(f"{prefix}-001"), area


def test_the_test_builders_know_the_same_folders_as_cases() -> None:
    assert _builders.FOLDERS == DATASETS


def test_the_real_folders_and_files_match_the_registrations() -> None:
    assert disk_problems(DATASETS_DIR, DATASETS, OTHER_SETS) == []


def test_the_datasets_readme_exists() -> None:
    assert README.is_file()


def test_the_real_readme_lists_every_set_and_nothing_else() -> None:
    text = README.read_text(encoding="utf-8")
    assert readme_problems(text, DATASETS, ID_PREFIX, OTHER_SETS) == []


def test_every_runner_named_in_the_real_readme_exists() -> None:
    rows = readme_rows(README.read_text(encoding="utf-8"))
    assert rows
    for key, cells in rows.items():
        module = runner_of(cells)
        assert module == "evals.run" or module.startswith("evals.run_"), key
        assert (EVALS_DIR / f"{module.removeprefix('evals.')}.py").is_file(), key


def test_every_real_case_file_uses_the_prefix_of_its_set() -> None:
    prefix_of = {folder: ID_PREFIX[area] for area, (folder, _) in DATASETS.items()}
    prefix_of.update({folder: prefix for folder, (_, prefix) in OTHER_SETS.items()})
    for path in dataset_files(DATASETS_DIR):
        folder = path.parent.name
        first = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
        assert first["id"].startswith(f"{prefix_of[folder]}-"), path.name
