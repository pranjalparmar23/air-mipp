"""Tests for evals.freeze: fingerprints, the manifest, the check and the command.

Everything runs on small dataset files written into a temporary folder. The last tests read
the real datasets folder and fail if a frozen set was edited.
"""

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from evals import freeze as fz
from evals.freeze import (
    FreezeError,
    check,
    dataset_files,
    fingerprint,
    freeze,
    key_of,
    listing,
    load_manifest,
    main,
    write_manifest,
)
from tests.unit.evals._builders import retrieval_dict, write_dataset

TODAY = date(2026, 12, 31)
SHA = "a" * 64


def make_set(
    directory: Path,
    folder: str = "knowledge",
    name: str = "retrieval",
    version: int = 1,
    rows: list[dict[str, Any]] | None = None,
    *,
    text: str | None = None,
) -> Path:
    """Write `<folder>/<name>.v<N>.jsonl` with a few cases (or the exact text given)."""
    rows = rows if rows is not None else [{"id": "ret-001"}, {"id": "ret-002"}]
    target = directory / folder
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"{name}.v{version}.jsonl"
    path.write_text(
        text if text is not None else "".join(json.dumps(r) + "\n" for r in rows),
        encoding="utf-8",
    )
    return path


def put_manifest(directory: Path, frozen: dict[str, Any], **extra: Any) -> None:
    (directory / "manifest.json").write_text(
        json.dumps({"frozen": frozen, **extra}), encoding="utf-8"
    )


def entry(**changes: Any) -> dict[str, Any]:
    return {"sha256": SHA, "cases": 2, "frozen_on": "2026-12-31", **changes}


# ── fingerprint ──────────────────────────────────────────────────────────────────────


def test_fingerprint_is_a_64_character_hex_string(tmp_path: Path) -> None:
    path = make_set(tmp_path)
    value = fingerprint(path)
    assert len(value) == 64 and set(value) <= set("0123456789abcdef")


def test_fingerprint_is_the_same_for_the_same_content(tmp_path: Path) -> None:
    a = make_set(tmp_path, name="a")
    b = make_set(tmp_path, name="b")
    assert fingerprint(a) == fingerprint(b)


def test_fingerprint_changes_when_one_character_changes(tmp_path: Path) -> None:
    a = make_set(tmp_path, text='{"id": "x-001"}\n')
    before = fingerprint(a)
    a.write_text('{"id": "x-002"}\n', encoding="utf-8")
    assert fingerprint(a) != before


def test_fingerprint_ignores_windows_line_endings(tmp_path: Path) -> None:
    unix = make_set(tmp_path, name="unix", text='{"id": "a"}\n{"id": "b"}\n')
    windows = tmp_path / "knowledge" / "windows.v1.jsonl"
    windows.write_bytes(b'{"id": "a"}\r\n{"id": "b"}\r\n')
    assert fingerprint(unix) == fingerprint(windows)


def test_fingerprint_does_not_ignore_a_missing_final_newline(tmp_path: Path) -> None:
    with_end = make_set(tmp_path, name="with", text='{"id": "a"}\n')
    without = make_set(tmp_path, name="without", text='{"id": "a"}')
    assert fingerprint(with_end) != fingerprint(without)


# ── key_of and dataset_files ─────────────────────────────────────────────────────────


def test_key_of_is_the_path_under_the_datasets_folder(tmp_path: Path) -> None:
    path = make_set(tmp_path, "knowledge", "retrieval", 3)
    assert key_of(path, tmp_path) == "knowledge/retrieval.v3.jsonl"


def test_key_of_works_when_the_datasets_folder_is_given_by_a_link(
    tmp_path: Path,
) -> None:
    real = tmp_path / "real"
    path = make_set(real, "knowledge", "retrieval", 1)
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    assert key_of(path, link) == "knowledge/retrieval.v1.jsonl"


def test_key_of_refuses_a_file_outside_the_folder(tmp_path: Path) -> None:
    outside = tmp_path / "elsewhere.v1.jsonl"
    outside.write_text("x", encoding="utf-8")
    inner = tmp_path / "datasets"
    inner.mkdir()
    with pytest.raises(FreezeError, match="is not under"):
        key_of(outside, inner)


def test_dataset_files_finds_versioned_jsonl_files_only(tmp_path: Path) -> None:
    wanted = make_set(tmp_path, "knowledge", "retrieval", 1)
    folder = tmp_path / "knowledge"
    (folder / "README.md").write_text("x", encoding="utf-8")
    (folder / "retrieval.v1.baseline.json").write_text("{}", encoding="utf-8")
    (folder / "ratings.v1.csv").write_text("x", encoding="utf-8")
    (folder / "notes.jsonl").write_text("{}", encoding="utf-8")  # no version
    (folder / "retrieval.vX.jsonl").write_text("{}", encoding="utf-8")
    (folder / "Retrieval.v1.jsonl").write_text("{}", encoding="utf-8")  # capital
    (tmp_path / "root.v1.jsonl").write_text("{}", encoding="utf-8")  # not in a folder
    deeper = folder / "deeper"
    deeper.mkdir()
    (deeper / "deep.v1.jsonl").write_text("{}", encoding="utf-8")
    (tmp_path / "manifest.json").write_text("{}", encoding="utf-8")
    assert dataset_files(tmp_path) == [wanted]


def test_dataset_files_ignores_a_folder_that_is_named_like_a_dataset(
    tmp_path: Path,
) -> None:
    (tmp_path / "knowledge" / "trap.v1.jsonl").mkdir(parents=True)
    assert dataset_files(tmp_path) == []


def test_dataset_files_orders_by_folder_name_then_version_number(
    tmp_path: Path,
) -> None:
    made = [
        make_set(tmp_path, "voice", "answers", 1),
        make_set(tmp_path, "knowledge", "retrieval", 10),
        make_set(tmp_path, "knowledge", "retrieval", 2),
        make_set(tmp_path, "knowledge", "extra", 1),
    ]
    got = [key_of(p, tmp_path) for p in dataset_files(tmp_path)]
    assert got == [
        "knowledge/extra.v1.jsonl",
        "knowledge/retrieval.v2.jsonl",
        "knowledge/retrieval.v10.jsonl",
        "voice/answers.v1.jsonl",
    ]
    assert len(got) == len(made)


def test_dataset_files_of_an_empty_folder_is_empty(tmp_path: Path) -> None:
    assert dataset_files(tmp_path) == []


# ── load_manifest and write_manifest ─────────────────────────────────────────────────


def test_a_missing_manifest_means_nothing_is_frozen(tmp_path: Path) -> None:
    assert load_manifest(tmp_path)["frozen"] == {}


def test_a_valid_manifest_is_read(tmp_path: Path) -> None:
    put_manifest(tmp_path, {"knowledge/retrieval.v1.jsonl": entry()}, note="n")
    loaded = load_manifest(tmp_path)
    assert loaded["note"] == "n"
    assert loaded["frozen"]["knowledge/retrieval.v1.jsonl"]["cases"] == 2


def test_a_manifest_with_no_note_gets_the_standard_one(tmp_path: Path) -> None:
    put_manifest(tmp_path, {})
    assert load_manifest(tmp_path)["note"] == fz.MANIFEST_NOTE


def _manifest_problems(tmp_path: Path) -> list[str]:
    with pytest.raises(FreezeError) as raised:
        load_manifest(tmp_path)
    return raised.value.problems


def test_a_manifest_that_is_not_json_is_refused(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text("{not json", encoding="utf-8")
    assert "not JSON" in _manifest_problems(tmp_path)[0]


def test_a_manifest_that_is_a_list_is_refused(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text("[]", encoding="utf-8")
    assert "must hold one object" in _manifest_problems(tmp_path)[0]


def test_an_unknown_top_level_key_is_refused(tmp_path: Path) -> None:
    put_manifest(tmp_path, {}, extra="x")
    assert _manifest_problems(tmp_path) == ["manifest.json: unknown key 'extra'"]


def test_frozen_must_be_an_object(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text('{"frozen": []}', encoding="utf-8")
    assert "'frozen' must be an object" in _manifest_problems(tmp_path)[0]


def test_a_missing_frozen_key_is_refused(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text('{"note": "x"}', encoding="utf-8")
    assert "'frozen' must be an object" in _manifest_problems(tmp_path)[0]


@pytest.mark.parametrize(
    "key",
    [
        "retrieval.v1.jsonl",  # no folder
        "knowledge/retrieval.jsonl",  # no version
        "../knowledge/retrieval.v1.jsonl",
        "knowledge/Retrieval.v1.jsonl",
        "a/b/retrieval.v1.jsonl",
        "knowledge/retrieval.v1.json",
    ],
)
def test_a_key_that_is_not_a_dataset_path_is_refused(tmp_path: Path, key: str) -> None:
    put_manifest(tmp_path, {key: entry()})
    assert "is not a dataset path" in _manifest_problems(tmp_path)[0]


def test_an_entry_must_be_an_object(tmp_path: Path) -> None:
    put_manifest(tmp_path, {"knowledge/retrieval.v1.jsonl": "abc"})
    assert "must be an object" in _manifest_problems(tmp_path)[0]


def test_an_entry_with_an_unknown_key_is_refused(tmp_path: Path) -> None:
    put_manifest(tmp_path, {"knowledge/retrieval.v1.jsonl": entry(extra=1)})
    assert "unknown key 'extra'" in _manifest_problems(tmp_path)[0]


@pytest.mark.parametrize("missing", ["sha256", "cases", "frozen_on"])
def test_an_entry_with_a_missing_key_is_refused(tmp_path: Path, missing: str) -> None:
    broken = entry()
    del broken[missing]
    put_manifest(tmp_path, {"knowledge/retrieval.v1.jsonl": broken})
    assert f"'{missing}' is missing" in _manifest_problems(tmp_path)[0]


@pytest.mark.parametrize(
    "sha", ["a" * 63, "a" * 65, "A" * 64, "g" * 64, 12345, None, ""]
)
def test_a_bad_fingerprint_is_refused(tmp_path: Path, sha: Any) -> None:
    put_manifest(tmp_path, {"knowledge/retrieval.v1.jsonl": entry(sha256=sha)})
    assert "64 lowercase hex" in _manifest_problems(tmp_path)[0]


@pytest.mark.parametrize("cases", [0, -1, True, "3", 2.5, None])
def test_a_bad_case_count_is_refused(tmp_path: Path, cases: Any) -> None:
    put_manifest(tmp_path, {"knowledge/retrieval.v1.jsonl": entry(cases=cases)})
    assert "whole number" in _manifest_problems(tmp_path)[0]


@pytest.mark.parametrize(
    "when", ["yesterday", "2026-13-01", "", None, 20261231, "20261231", "2026-1-5"]
)
def test_a_bad_date_is_refused(tmp_path: Path, when: Any) -> None:
    put_manifest(tmp_path, {"knowledge/retrieval.v1.jsonl": entry(frozen_on=when)})
    assert "'frozen_on' must be a date" in _manifest_problems(tmp_path)[0]


def test_every_problem_in_the_manifest_is_reported(tmp_path: Path) -> None:
    put_manifest(
        tmp_path,
        {
            "knowledge/retrieval.v1.jsonl": entry(cases=0),
            "bad key": entry(),
        },
        extra="x",
    )
    assert len(_manifest_problems(tmp_path)) == 3


def test_write_manifest_sorts_the_keys_and_ends_with_a_newline(
    tmp_path: Path,
) -> None:
    manifest = {
        "frozen": {
            "voice/answers.v1.jsonl": entry(),
            "knowledge/retrieval.v1.jsonl": entry(),
        }
    }
    write_manifest(manifest, tmp_path)
    text = (tmp_path / "manifest.json").read_text(encoding="utf-8")
    assert text.endswith("}\n")
    assert text.index("knowledge/") < text.index("voice/")
    assert json.loads(text)["note"] == fz.MANIFEST_NOTE


def test_write_then_load_gives_the_same_manifest(tmp_path: Path) -> None:
    manifest = {"note": "n", "frozen": {"knowledge/retrieval.v1.jsonl": entry()}}
    write_manifest(manifest, tmp_path)
    assert load_manifest(tmp_path) == manifest


def test_the_empty_manifest_has_the_note_and_nothing_frozen() -> None:
    assert fz.empty_manifest() == {"note": fz.MANIFEST_NOTE, "frozen": {}}


# ── check ────────────────────────────────────────────────────────────────────────────


def test_check_is_clean_when_nothing_is_frozen_and_there_is_one_version(
    tmp_path: Path,
) -> None:
    make_set(tmp_path)
    assert check(tmp_path) == []


def test_check_is_clean_for_a_set_that_was_just_frozen(tmp_path: Path) -> None:
    path = make_set(tmp_path)
    freeze(path, tmp_path, today=TODAY)
    assert check(tmp_path) == []


def test_check_names_a_frozen_file_that_was_edited(tmp_path: Path) -> None:
    path = make_set(tmp_path)
    freeze(path, tmp_path, today=TODAY)
    path.write_text(path.read_text("utf-8") + '{"id": "ret-003"}\n', encoding="utf-8")
    problems = check(tmp_path)
    assert len(problems) == 1
    assert problems[0].startswith("knowledge/retrieval.v1.jsonl was edited")
    assert "next version" in problems[0]


def test_check_accepts_a_frozen_file_with_windows_line_endings(
    tmp_path: Path,
) -> None:
    path = make_set(tmp_path)
    freeze(path, tmp_path, today=TODAY)
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert check(tmp_path) == []


def test_check_names_a_frozen_file_that_is_gone(tmp_path: Path) -> None:
    path = make_set(tmp_path)
    freeze(path, tmp_path, today=TODAY)
    path.unlink()
    problems = check(tmp_path)
    assert len(problems) == 1
    assert problems[0].startswith("knowledge/retrieval.v1.jsonl is frozen but")


def test_check_wants_an_older_version_frozen_once_a_newer_one_exists(
    tmp_path: Path,
) -> None:
    make_set(tmp_path, version=1)
    make_set(tmp_path, version=2)
    problems = check(tmp_path)
    assert len(problems) == 1
    assert "knowledge/retrieval.v1.jsonl is not frozen" in problems[0]
    assert "retrieval.v2.jsonl exists" in problems[0]
    assert "--file knowledge/retrieval.v1.jsonl" in problems[0]


def test_check_is_clean_when_the_older_version_is_frozen(tmp_path: Path) -> None:
    older = make_set(tmp_path, version=1)
    make_set(tmp_path, version=2)
    freeze(older, tmp_path, today=TODAY)
    assert check(tmp_path) == []


def test_check_wants_every_older_version_frozen(tmp_path: Path) -> None:
    older = make_set(tmp_path, version=1)
    make_set(tmp_path, version=2)
    make_set(tmp_path, version=3)
    freeze(older, tmp_path, today=TODAY)
    problems = check(tmp_path)
    assert len(problems) == 1 and "retrieval.v2.jsonl is not frozen" in problems[0]


def test_check_does_not_ask_for_the_newest_version_to_be_frozen(
    tmp_path: Path,
) -> None:
    freeze(make_set(tmp_path, version=1), tmp_path, today=TODAY)
    make_set(tmp_path, version=2)
    assert check(tmp_path) == []


def test_check_compares_versions_only_within_one_set(tmp_path: Path) -> None:
    make_set(tmp_path, "knowledge", "retrieval", 1)
    make_set(tmp_path, "roadmap", "links", 2)  # another set: no v1 of its own
    make_set(tmp_path, "knowledge", "other", 2)  # same folder, another name
    assert check(tmp_path) == []


def test_check_compares_versions_by_number_not_by_text(tmp_path: Path) -> None:
    make_set(tmp_path, version=2)
    make_set(tmp_path, version=10)
    problems = check(tmp_path)
    assert len(problems) == 1 and "retrieval.v2.jsonl is not frozen" in problems[0]


def test_check_reports_every_problem(tmp_path: Path) -> None:
    edited = make_set(tmp_path, "knowledge", "retrieval", 1)
    freeze(edited, tmp_path, today=TODAY)
    edited.write_text('{"id": "changed"}\n', encoding="utf-8")
    make_set(tmp_path, "roadmap", "links", 1)
    make_set(tmp_path, "roadmap", "links", 2)
    assert len(check(tmp_path)) == 2


def test_check_returns_the_problems_of_a_bad_manifest(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text("{not json", encoding="utf-8")
    problems = check(tmp_path)
    assert len(problems) == 1 and "not JSON" in problems[0]


# ── freeze ───────────────────────────────────────────────────────────────────────────


def test_freeze_records_the_fingerprint_count_and_date(tmp_path: Path) -> None:
    path = make_set(tmp_path)
    recorded = freeze(path, tmp_path, today=TODAY)
    assert recorded == {
        "sha256": fingerprint(path),
        "cases": 2,
        "frozen_on": "2026-12-31",
    }
    assert load_manifest(tmp_path)["frozen"]["knowledge/retrieval.v1.jsonl"] == recorded


def test_freeze_uses_todays_date_when_none_is_given(tmp_path: Path) -> None:
    before = date.today()
    recorded = freeze(make_set(tmp_path), tmp_path)
    assert recorded["frozen_on"] in {before.isoformat(), date.today().isoformat()}


def test_freeze_keeps_the_other_frozen_sets(tmp_path: Path) -> None:
    first = make_set(tmp_path, "knowledge", "retrieval")
    second = make_set(tmp_path, "roadmap", "links")
    freeze(first, tmp_path, today=TODAY)
    freeze(second, tmp_path, today=TODAY)
    assert sorted(load_manifest(tmp_path)["frozen"]) == [
        "knowledge/retrieval.v1.jsonl",
        "roadmap/links.v1.jsonl",
    ]


def test_freezing_an_unchanged_file_again_changes_nothing(tmp_path: Path) -> None:
    path = make_set(tmp_path)
    first = freeze(path, tmp_path, today=TODAY)
    before = (tmp_path / "manifest.json").read_text(encoding="utf-8")
    again = freeze(path, tmp_path, today=date(2027, 1, 5))
    assert again == first
    assert (tmp_path / "manifest.json").read_text(encoding="utf-8") == before


def test_freeze_refuses_a_file_that_changed_since_it_was_frozen(
    tmp_path: Path,
) -> None:
    path = make_set(tmp_path)
    freeze(path, tmp_path, today=TODAY)
    path.write_text('{"id": "changed"}\n', encoding="utf-8")
    with pytest.raises(FreezeError, match="already frozen and the file has changed"):
        freeze(path, tmp_path, today=TODAY)
    assert (
        load_manifest(tmp_path)["frozen"]["knowledge/retrieval.v1.jsonl"]["cases"] == 2
    )


def test_freeze_refuses_model_drafts_and_names_them(tmp_path: Path) -> None:
    rows = [
        {"id": "ret-001", "source": "hand-written"},
        {"id": "ret-002", "source": "model-draft"},
        {"id": "ret-003", "source": "model-draft"},
    ]
    path = make_set(tmp_path, rows=rows)
    with pytest.raises(FreezeError) as raised:
        freeze(path, tmp_path, today=TODAY)
    message = raised.value.problems[0]
    assert "2 model-draft case(s)" in message
    assert "ret-002, ret-003" in message and "ret-001" not in message
    assert load_manifest(tmp_path)["frozen"] == {}


def test_freeze_names_at_most_five_drafts(tmp_path: Path) -> None:
    rows = [{"id": f"ret-{i:03d}", "source": "model-draft"} for i in range(1, 8)]
    path = make_set(tmp_path, rows=rows)
    with pytest.raises(FreezeError) as raised:
        freeze(path, tmp_path, today=TODAY)
    message = raised.value.problems[0]
    assert "7 model-draft" in message
    assert "ret-005 ..." in message and "ret-006" not in message


def test_freeze_names_exactly_five_drafts_without_an_ellipsis(
    tmp_path: Path,
) -> None:
    rows = [{"id": f"ret-{i:03d}", "source": "model-draft"} for i in range(1, 6)]
    path = make_set(tmp_path, rows=rows)
    with pytest.raises(FreezeError) as raised:
        freeze(path, tmp_path, today=TODAY)
    message = raised.value.problems[0]
    assert "5 model-draft" in message and "ret-005" in message
    assert "..." not in message


LEAKY = {"id": "ret-001", "source": "hand-written", "notes": "mail jane@gmail.com"}


def test_freeze_refuses_a_set_that_holds_personal_data(tmp_path: Path) -> None:
    path = make_set(tmp_path, rows=[{"id": "ret-000"}, LEAKY])
    with pytest.raises(FreezeError) as raised:
        freeze(path, tmp_path, today=TODAY)
    first, second = raised.value.problems
    assert first.startswith("knowledge/retrieval.v1.jsonl holds 1 thing(s)")
    assert second == "knowledge/retrieval.v1.jsonl:2: notes: email (ja******)"
    assert "jane@gmail.com" not in " ".join(raised.value.problems)
    assert load_manifest(tmp_path)["frozen"] == {}


def test_freeze_accepts_reserved_example_values(tmp_path: Path) -> None:
    rows = [
        {"id": "ret-001", "notes": "mail jane@example.com or call (212) 555-0100"},
        {"id": "ret-002", "notes": "see linkedin.com/in/example-jane"},
    ]
    assert freeze(make_set(tmp_path, rows=rows), tmp_path, today=TODAY)["cases"] == 2


def test_freeze_reports_drafts_first_and_personal_data_after_them(
    tmp_path: Path,
) -> None:
    rows = [{**LEAKY, "source": "model-draft"}]
    with pytest.raises(FreezeError) as raised:
        freeze(make_set(tmp_path, rows=rows), tmp_path, today=TODAY)
    problems = raised.value.problems
    assert "1 model-draft case(s)" in problems[0]
    assert "holds 1 thing(s)" in problems[1] and len(problems) == 3


def test_freeze_shows_five_findings_and_counts_the_rest(tmp_path: Path) -> None:
    rows = [
        {"id": f"ret-{i:03d}", "notes": f"mail a{i}@gmail.com"} for i in range(1, 8)
    ]
    with pytest.raises(FreezeError) as raised:
        freeze(make_set(tmp_path, rows=rows), tmp_path, today=TODAY)
    problems = raised.value.problems
    assert "holds 7 thing(s)" in problems[0]
    assert problems[-1] == "... and 2 more" and len(problems) == 7


def test_freeze_reads_a_set_that_has_its_own_case_format(tmp_path: Path) -> None:
    rows = [{"id": "skm-001", "phrase": "call 98765 43210", "source": "hand-written"}]
    path = make_set(tmp_path, "skills", "mapping", rows=rows)
    with pytest.raises(FreezeError, match="holds 1 thing"):
        freeze(path, tmp_path, today=TODAY)


def test_freeze_accepts_reviewed_and_hand_written_cases(tmp_path: Path) -> None:
    rows = [
        {"id": "ret-001", "source": "hand-written"},
        {"id": "ret-002", "source": "reviewed-draft"},
        {"id": "ret-003"},  # a set whose cases carry no source field
    ]
    recorded = freeze(make_set(tmp_path, rows=rows), tmp_path, today=TODAY)
    assert recorded["cases"] == 3


def test_freeze_refuses_a_file_that_is_not_a_dataset_file(tmp_path: Path) -> None:
    folder = tmp_path / "knowledge"
    folder.mkdir()
    for name in ("notes.jsonl", "retrieval.v1.baseline.json", "README.md"):
        path = folder / name
        path.write_text('{"id": "a"}\n', encoding="utf-8")
        with pytest.raises(FreezeError, match="is not a dataset file"):
            freeze(path, tmp_path, today=TODAY)


def test_freeze_refuses_a_file_outside_the_datasets_folder(tmp_path: Path) -> None:
    inner = tmp_path / "datasets"
    inner.mkdir()
    outside = make_set(tmp_path, "knowledge")
    with pytest.raises(FreezeError, match="is not under"):
        freeze(outside, inner, today=TODAY)


def test_freeze_refuses_an_empty_file(tmp_path: Path) -> None:
    path = make_set(tmp_path, text="\n\n")
    with pytest.raises(FreezeError, match="has no cases"):
        freeze(path, tmp_path, today=TODAY)


def test_freeze_refuses_a_line_that_is_not_json(tmp_path: Path) -> None:
    path = make_set(tmp_path, text='{"id": "a"}\nnot json\n')
    with pytest.raises(FreezeError) as raised:
        freeze(path, tmp_path, today=TODAY)
    assert raised.value.problems == [
        "retrieval.v1.jsonl line 2: not JSON (Expecting value)"
    ]


@pytest.mark.parametrize(
    "line", ["[1, 2]", '"text"', "5", '{"name": "x"}', '{"id": 7}']
)
def test_freeze_refuses_a_line_with_no_text_id(tmp_path: Path, line: str) -> None:
    path = make_set(tmp_path, text=f'{{"id": "a"}}\n{line}\n')
    with pytest.raises(FreezeError) as raised:
        freeze(path, tmp_path, today=TODAY)
    assert raised.value.problems == [
        "retrieval.v1.jsonl line 2: not an object with an id"
    ]


def test_freeze_reports_every_bad_line(tmp_path: Path) -> None:
    path = make_set(tmp_path, text="bad\n[]\n")
    with pytest.raises(FreezeError) as raised:
        freeze(path, tmp_path, today=TODAY)
    assert len(raised.value.problems) == 2


def test_freeze_ignores_blank_lines_when_counting(tmp_path: Path) -> None:
    path = make_set(tmp_path, text='{"id": "a"}\n\n   \n{"id": "b"}\n\n')
    assert freeze(path, tmp_path, today=TODAY)["cases"] == 2


def test_freeze_stops_on_a_bad_manifest_without_changing_it(tmp_path: Path) -> None:
    path = make_set(tmp_path)
    (tmp_path / "manifest.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(FreezeError, match="not JSON"):
        freeze(path, tmp_path, today=TODAY)
    assert (tmp_path / "manifest.json").read_text(encoding="utf-8") == "{not json"


# ── listing ──────────────────────────────────────────────────────────────────────────


def test_listing_shows_every_set_and_whether_it_is_frozen(tmp_path: Path) -> None:
    freeze(make_set(tmp_path, "knowledge", "retrieval"), tmp_path, today=TODAY)
    make_set(tmp_path, "roadmap", "links", rows=[{"id": "rdm-001"}])
    assert listing(tmp_path) == [
        "knowledge/retrieval.v1.jsonl: 2 cases, frozen 2026-12-31",
        "roadmap/links.v1.jsonl: 1 cases, not frozen",
    ]


def test_listing_does_not_count_blank_lines(tmp_path: Path) -> None:
    make_set(tmp_path, text='{"id": "a"}\n\n{"id": "b"}\n\n')
    assert listing(tmp_path) == ["knowledge/retrieval.v1.jsonl: 2 cases, not frozen"]


# ── the command ──────────────────────────────────────────────────────────────────────


def run(tmp_path: Path, *argv: str) -> int:
    return main(list(argv), directory=tmp_path)


def test_main_check_says_how_many_sets_are_frozen(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    freeze(make_set(tmp_path), tmp_path, today=TODAY)
    assert run(tmp_path, "--check") == 0
    assert "All 1 frozen set(s) are as they were frozen." in capsys.readouterr().out


def test_main_check_fails_and_names_the_edited_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = make_set(tmp_path)
    freeze(path, tmp_path, today=TODAY)
    path.write_text('{"id": "x"}\n', encoding="utf-8")
    assert run(tmp_path, "--check") == 1
    captured = capsys.readouterr()
    assert "PROBLEMS" in captured.err and "was edited" in captured.err
    assert captured.out == ""


def test_main_list_prints_the_listing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_set(tmp_path)
    assert run(tmp_path, "--list") == 0
    assert (
        capsys.readouterr().out == "knowledge/retrieval.v1.jsonl: 2 cases, not frozen\n"
    )


def test_main_file_freezes_and_prints_a_short_fingerprint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = make_set(tmp_path)
    assert run(tmp_path, "--file", "knowledge/retrieval.v1.jsonl") == 0
    out = capsys.readouterr().out
    assert out == (
        f"Frozen knowledge/retrieval.v1.jsonl: 2 cases, sha256 {fingerprint(path)[:12]}\n"
    )
    assert check(tmp_path) == []


def test_main_file_that_does_not_exist_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(tmp_path, "--file", "knowledge/missing.v1.jsonl") == 1
    assert "No such file" in capsys.readouterr().err


def test_main_file_with_drafts_fails_and_changes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_set(tmp_path, rows=[{"id": "a", "source": "model-draft"}])
    assert run(tmp_path, "--file", "knowledge/retrieval.v1.jsonl") == 1
    assert "model-draft" in capsys.readouterr().err
    assert not (tmp_path / "manifest.json").exists()


def test_main_file_with_personal_data_fails_and_changes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_set(tmp_path, rows=[LEAKY])
    assert run(tmp_path, "--file", "knowledge/retrieval.v1.jsonl") == 1
    err = capsys.readouterr().err
    assert "look like personal data" in err and "jane@gmail.com" not in err
    assert not (tmp_path / "manifest.json").exists()


def test_main_file_outside_the_folder_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    inner = tmp_path / "datasets"
    inner.mkdir()
    make_set(tmp_path, "knowledge")
    assert run(inner, "--file", "../knowledge/retrieval.v1.jsonl") == 1
    assert "is not under" in capsys.readouterr().err


def test_main_needs_one_action() -> None:
    with pytest.raises(SystemExit) as raised:
        main([])
    assert raised.value.code == 2


def test_main_refuses_two_actions_at_once() -> None:
    with pytest.raises(SystemExit) as raised:
        main(["--check", "--list"])
    assert raised.value.code == 2


def test_main_version_needs_an_area(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_set(tmp_path)
    assert (
        run(tmp_path, "--file", "knowledge/retrieval.v1.jsonl", "--version", "1") == 2
    )
    assert "--version needs --area" in capsys.readouterr().err


def test_main_area_freezes_the_latest_version_after_the_case_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write_dataset(tmp_path, monkeypatch, "retrieval", [retrieval_dict("ret-001")], 1)
    write_dataset(tmp_path, monkeypatch, "retrieval", [retrieval_dict("ret-001")], 2)
    assert run(tmp_path, "--area", "retrieval") == 0
    assert "Frozen knowledge/retrieval.v2.jsonl" in capsys.readouterr().out
    assert sorted(load_manifest(tmp_path)["frozen"]) == ["knowledge/retrieval.v2.jsonl"]


def test_main_area_with_a_version_freezes_that_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_dataset(tmp_path, monkeypatch, "retrieval", [retrieval_dict("ret-001")], 1)
    write_dataset(tmp_path, monkeypatch, "retrieval", [retrieval_dict("ret-001")], 2)
    assert run(tmp_path, "--area", "retrieval", "--version", "1") == 0
    assert sorted(load_manifest(tmp_path)["frozen"]) == ["knowledge/retrieval.v1.jsonl"]


def test_main_area_refuses_cases_that_fail_the_case_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = retrieval_dict("ret-001")
    bad["tags"] = ["not-a-tag"]
    write_dataset(tmp_path, monkeypatch, "retrieval", [bad])
    assert run(tmp_path, "--area", "retrieval") == 1
    assert "PROBLEMS" in capsys.readouterr().err
    assert not (tmp_path / "manifest.json").exists()


def test_main_area_refuses_model_drafts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = retrieval_dict("ret-001", source="model-draft")
    write_dataset(tmp_path, monkeypatch, "retrieval", [draft])
    assert run(tmp_path, "--area", "retrieval") == 1
    assert "model-draft" in capsys.readouterr().err
    assert not (tmp_path / "manifest.json").exists()


def test_main_area_that_does_not_exist_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write_dataset(tmp_path, monkeypatch, "retrieval", [retrieval_dict("ret-001")])
    assert run(tmp_path, "--area", "nonsense") == 1
    assert "unknown area" in capsys.readouterr().err


# ── the real datasets folder ─────────────────────────────────────────────────────────


def test_the_real_manifest_is_valid() -> None:
    assert load_manifest()["frozen"] is not None


def test_no_frozen_dataset_was_edited_and_no_published_version_is_unfrozen() -> None:
    assert check() == [], "\n".join(check())


def test_the_real_manifest_file_is_written_the_way_the_tool_writes_it() -> None:
    # A hand edit that is still valid JSON (a different order, no final newline) is a
    # change the tool would undo, so it is caught here.
    path = fz.manifest_path()
    manifest = load_manifest()
    expected = (
        json.dumps(
            {
                "note": manifest["note"],
                "frozen": dict(sorted(manifest["frozen"].items())),
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )
    assert path.read_text(encoding="utf-8") == expected


def test_every_real_dataset_file_has_the_expected_name_form() -> None:
    files = dataset_files()
    assert files, "no dataset files were found: the folder path is wrong"
    assert all(key_of(path) == f"{path.parent.name}/{path.name}" for path in files)
