"""Tests for evals.langsmith_upload, with a fake LangSmith client. No network, no key.

`make_client` (the real client) is only tested for its missing-package message.
"""

import json
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from evals import langsmith_upload as up
from evals.langsmith_upload import (
    Result,
    UploadError,
    build_example,
    check_dataset,
    dataset_name,
    describe,
    describe_check,
    differs,
    main,
    sync,
    version_of,
)
from tests.unit.evals._builders import (
    answer_set,
    ats_set,
    calibration_set,
    fairness_pair,
    gap_set,
    jd_set,
    retrieval_case,
    retrieval_dict,
    resume_set,
    roadmap_dict,
    voice_dict,
    write_dataset,
)

ENV = {"LANGSMITH_API_KEY": "key"}


class FakeClient:
    """Keeps examples per dataset, like LangSmith does."""

    def __init__(self):
        self.datasets: dict[str, SimpleNamespace] = {}
        self.store: dict[uuid.UUID, dict[uuid.UUID, SimpleNamespace]] = {}
        self.calls: list[tuple] = []

    def has_dataset(self, *, dataset_name):
        return dataset_name in self.datasets

    def create_dataset(self, name, *, description, metadata):
        dataset = SimpleNamespace(
            id=uuid.uuid4(), name=name, description=description, metadata=metadata
        )
        self.datasets[name] = dataset
        self.store[dataset.id] = {}
        self.calls.append(("create_dataset", name))
        return dataset

    def read_dataset(self, *, dataset_name):
        return self.datasets[dataset_name]

    def list_examples(self, *, dataset_id):
        return list(self.store[dataset_id].values())

    def create_examples(self, *, dataset_id, inputs, outputs, metadata, splits):
        self.calls.append(("create_examples", len(inputs)))
        for i, o, m, s in zip(inputs, outputs, metadata, splits):
            example = SimpleNamespace(
                id=uuid.uuid4(),
                inputs=i,
                outputs=o,
                metadata={**m, "dataset_split": [s]},  # LangSmith adds its own keys
            )
            self.store[dataset_id][example.id] = example

    def update_example(self, example_id, *, inputs, outputs, metadata, split):
        self.calls.append(("update_example", example_id))
        for examples in self.store.values():
            if example_id in examples:
                examples[example_id] = SimpleNamespace(
                    id=example_id,
                    inputs=inputs,
                    outputs=outputs,
                    metadata={**metadata, "dataset_split": [split]},
                )

    def examples_of(self, name):
        return self.store[self.datasets[name].id]

    def only(self, name):
        return list(self.examples_of(name).values())


class ReadOnlyClient(FakeClient):
    """A client that fails the test if anything is written. Reads are recorded."""

    def has_dataset(self, *, dataset_name):
        self.calls.append(("has_dataset", dataset_name))
        return super().has_dataset(dataset_name=dataset_name)

    def create_dataset(self, *args, **kwargs):
        raise AssertionError("a check must not create a dataset")

    def create_examples(self, **kwargs):
        raise AssertionError("a check must not create examples")

    def update_example(self, *args, **kwargs):
        raise AssertionError("a check must not update an example")


def read_only_copy_of(client):
    """A ReadOnlyClient that holds what `client` holds."""
    copy = ReadOnlyClient()
    copy.datasets, copy.store = client.datasets, client.store
    return copy


def examples_for(*cases):
    return [build_example(c) for c in cases]


def do_sync(client, examples, name="air-mipp-retrieval-v1"):
    return sync(client, name, examples, description="d", metadata={"area": "retrieval"})


# ── names ────────────────────────────────────────────────────


def test_dataset_name():
    assert dataset_name("retrieval", 1) == "air-mipp-retrieval-v1"
    assert dataset_name("roadmap", 12) == "air-mipp-roadmap-v12"


def test_version_of():
    assert version_of(Path("data/links.v3.jsonl")) == 3
    assert version_of(Path("retrieval.v10.jsonl")) == 10


@pytest.mark.parametrize(
    "name", ["links.jsonl", "links.v1.baseline.json", "links.vX.jsonl"]
)
def test_version_of_rejects_names_without_a_version(name):
    with pytest.raises(UploadError, match="cannot read a version"):
        version_of(Path(name))


# ── one example ──────────────────────────────────────────────


def test_build_example_maps_a_case():
    case = retrieval_case(
        "ret-001", tags=("technical", "clear"), split="test", role_family="technical"
    )
    example = build_example(case)
    assert example["case_id"] == "ret-001"
    assert example["split"] == "test"
    assert example["inputs"] == {
        "query": "dynamic programming",
        "collection": "interview_knowledge",
        "role_family": "technical",
        "top_k": 5,
    }
    assert example["outputs"] == {
        "expect_empty": False,
        "relevant_keywords": ["dynamic programming"],
        "relevant_source_ids": [],
        "relevant_domains": [],
    }
    assert example["metadata"] == {
        "case_id": "ret-001",
        "area": "retrieval",
        "tags": ["technical", "clear"],
        "split": "test",
        "source": "hand-written",
        "added": "2026-11-23",
        "notes": "A core topic that the guide covers.",
    }


def test_build_example_leaves_out_empty_input_fields_and_a_missing_pair():
    example = build_example(retrieval_case())
    assert "domain" not in example["inputs"] and "level" not in example["inputs"]
    assert "pair_with" not in example["metadata"]


def test_build_example_keeps_pair_with_when_there_is_one():
    case = retrieval_case(tags=("technical", "fairness"), pair_with="ret-002")
    assert build_example(case)["metadata"]["pair_with"] == "ret-002"


def test_build_example_is_plain_json():
    json.dumps(build_example(retrieval_case()))  # `added` became text, not a date


# ── comparing with what LangSmith holds ──────────────────────


def remote_of(example, **changes):
    fields = {
        "inputs": example["inputs"],
        "outputs": example["outputs"],
        "metadata": {**example["metadata"], "dataset_split": ["dev"]},
    }
    fields.update(changes)
    return SimpleNamespace(id=uuid.uuid4(), **fields)


def test_an_identical_example_does_not_differ_even_with_extra_metadata():
    (example,) = examples_for(retrieval_case())
    assert differs(example, remote_of(example)) is False


@pytest.mark.parametrize(
    "change",
    [
        {"inputs": {"query": "other"}},
        {"outputs": {"expect_empty": True}},
        {"metadata": {"case_id": "ret-001", "split": "test"}},
    ],
)
def test_a_changed_part_differs(change):
    (example,) = examples_for(retrieval_case())
    assert differs(example, remote_of(example, **change)) is True


def test_a_missing_metadata_key_differs():
    (example,) = examples_for(retrieval_case())
    remote = remote_of(example, metadata={"case_id": "ret-001"})
    assert differs(example, remote) is True


def test_none_inputs_and_outputs_count_as_empty():
    (example,) = examples_for(retrieval_case())
    remote = remote_of(example, inputs=None, outputs=None, metadata=None)
    assert differs(example, remote) is True  # they are not the case's values


# ── syncing a dataset ────────────────────────────────────────


def test_a_new_dataset_is_created_with_every_example():
    client = FakeClient()
    cases = [retrieval_case("ret-001"), retrieval_case("ret-002")]
    result = do_sync(client, examples_for(*cases))
    assert result.created == ["ret-001", "ret-002"]
    assert result.updated == result.unchanged == result.extra == []
    assert client.calls == [
        ("create_dataset", "air-mipp-retrieval-v1"),
        ("create_examples", 2),
    ]
    stored = client.only("air-mipp-retrieval-v1")
    assert {e.metadata["case_id"] for e in stored} == {"ret-001", "ret-002"}
    assert {e.metadata["dataset_split"][0] for e in stored} == {"dev"}


def test_the_dataset_gets_a_description_and_metadata():
    client = FakeClient()
    sync(client, "n", [], description="the description", metadata={"area": "x"})
    dataset = client.datasets["n"]
    assert dataset.description == "the description" and dataset.metadata == {
        "area": "x"
    }


def test_running_again_changes_nothing():
    client = FakeClient()
    examples = examples_for(retrieval_case("ret-001"), retrieval_case("ret-002"))
    do_sync(client, examples)
    client.calls.clear()
    result = do_sync(client, examples)
    assert result.unchanged == ["ret-001", "ret-002"]
    assert result.created == result.updated == []
    assert client.calls == []  # not even an empty create call


def test_only_the_missing_examples_are_created():
    client = FakeClient()
    do_sync(client, examples_for(retrieval_case("ret-001")))
    client.calls.clear()
    result = do_sync(
        client, examples_for(retrieval_case("ret-001"), retrieval_case("ret-002"))
    )
    assert result.created == ["ret-002"] and result.unchanged == ["ret-001"]
    assert client.calls == [("create_examples", 1)]


def test_a_changed_label_overwrites_the_example_and_nothing_is_duplicated():
    client = FakeClient()
    do_sync(client, examples_for(retrieval_case("ret-001")))
    changed = retrieval_case("ret-001", expected={"relevant_keywords": ["graphs"]})
    result = do_sync(client, examples_for(changed))
    assert result.updated == ["ret-001"] and result.created == []
    (stored,) = client.only("air-mipp-retrieval-v1")
    assert stored.outputs["relevant_keywords"] == ["graphs"]


def test_an_example_that_is_not_in_the_file_is_reported_and_kept():
    client = FakeClient()
    do_sync(client, examples_for(retrieval_case("ret-001"), retrieval_case("ret-002")))
    result = do_sync(client, examples_for(retrieval_case("ret-001")))
    assert result.extra == ["ret-002"]
    assert len(client.only("air-mipp-retrieval-v1")) == 2  # never deleted
    assert not any(call[0].startswith("delete") for call in client.calls)


def test_an_example_added_by_hand_without_a_case_id_is_ignored():
    client = FakeClient()
    do_sync(client, [])
    dataset = client.datasets["air-mipp-retrieval-v1"]
    client.store[dataset.id][uuid.uuid4()] = SimpleNamespace(
        id=uuid.uuid4(), inputs={}, outputs={}, metadata={"note": "by hand"}
    )
    result = do_sync(client, examples_for(retrieval_case("ret-001")))
    assert result.extra == [] and result.created == ["ret-001"]


def test_a_case_id_seen_twice_in_langsmith_is_reported():
    client = FakeClient()
    (example,) = examples_for(retrieval_case("ret-001"))
    do_sync(client, [example])
    dataset = client.datasets["air-mipp-retrieval-v1"]
    client.store[dataset.id][uuid.uuid4()] = remote_of(example)
    result = do_sync(client, [example])
    assert result.duplicated == ["ret-001"]
    assert result.unchanged == ["ret-001"]


def test_two_datasets_do_not_share_examples():
    client = FakeClient()
    do_sync(client, examples_for(retrieval_case("ret-001")), name="one")
    result = do_sync(client, examples_for(retrieval_case("ret-001")), name="two")
    assert result.created == ["ret-001"]


# ── checking without writing ─────────────────────────────────


def test_a_dataset_that_does_not_exist_yet_is_reported_and_not_created():
    client = ReadOnlyClient()
    result = check_dataset(
        client, "air-mipp-retrieval-v1", examples_for(retrieval_case("ret-001"))
    )
    assert result.dataset_missing is True
    assert result.created == ["ret-001"]
    assert result.in_step is False
    assert client.datasets == {}
    assert client.calls == [("has_dataset", "air-mipp-retrieval-v1")]


def test_a_dataset_that_matches_the_file_is_in_step():
    client = FakeClient()
    examples = examples_for(retrieval_case("ret-001"), retrieval_case("ret-002"))
    do_sync(client, examples)
    client.calls.clear()
    result = check_dataset(client, "air-mipp-retrieval-v1", examples)
    assert result.in_step is True
    assert result.unchanged == ["ret-001", "ret-002"]
    assert result.created == result.updated == result.extra == result.duplicated == []
    assert result.dataset_missing is False
    assert client.calls == []


def test_a_case_that_is_not_in_langsmith_is_reported_and_not_created():
    client = FakeClient()
    do_sync(client, examples_for(retrieval_case("ret-001")))
    client.calls.clear()
    result = check_dataset(
        client,
        "air-mipp-retrieval-v1",
        examples_for(retrieval_case("ret-001"), retrieval_case("ret-002")),
    )
    assert result.created == ["ret-002"] and result.unchanged == ["ret-001"]
    assert result.in_step is False
    assert len(client.only("air-mipp-retrieval-v1")) == 1
    assert client.calls == []


def test_a_case_that_differs_is_reported_and_not_overwritten():
    client = FakeClient()
    do_sync(client, examples_for(retrieval_case("ret-001")))
    client.calls.clear()
    changed = retrieval_case("ret-001", expected={"relevant_keywords": ["graphs"]})
    result = check_dataset(client, "air-mipp-retrieval-v1", examples_for(changed))
    assert result.updated == ["ret-001"] and result.created == []
    assert result.in_step is False
    (stored,) = client.only("air-mipp-retrieval-v1")
    assert stored.outputs["relevant_keywords"] == ["dynamic programming"]
    assert client.calls == []


def test_an_example_that_is_not_in_the_file_makes_the_check_differ():
    client = FakeClient()
    do_sync(client, examples_for(retrieval_case("ret-001"), retrieval_case("ret-002")))
    result = check_dataset(
        client, "air-mipp-retrieval-v1", examples_for(retrieval_case("ret-001"))
    )
    assert result.extra == ["ret-002"]
    assert result.in_step is False
    assert len(client.only("air-mipp-retrieval-v1")) == 2


def test_a_case_id_seen_twice_makes_the_check_differ():
    client = FakeClient()
    (example,) = examples_for(retrieval_case("ret-001"))
    do_sync(client, [example])
    dataset = client.datasets["air-mipp-retrieval-v1"]
    client.store[dataset.id][uuid.uuid4()] = remote_of(example)
    result = check_dataset(client, "air-mipp-retrieval-v1", [example])
    assert result.duplicated == ["ret-001"] and result.unchanged == ["ret-001"]
    assert result.in_step is False


def test_an_example_added_by_hand_without_a_case_id_does_not_make_the_check_differ():
    client = FakeClient()
    (example,) = examples_for(retrieval_case("ret-001"))
    do_sync(client, [example])
    dataset = client.datasets["air-mipp-retrieval-v1"]
    client.store[dataset.id][uuid.uuid4()] = SimpleNamespace(
        id=uuid.uuid4(), inputs={}, outputs={}, metadata={"note": "by hand"}
    )
    assert check_dataset(client, "air-mipp-retrieval-v1", [example]).in_step is True


def test_the_check_and_the_upload_agree_on_what_differs():
    client = FakeClient()
    do_sync(client, examples_for(retrieval_case("ret-001"), retrieval_case("ret-002")))
    wanted = examples_for(
        retrieval_case("ret-001", expected={"relevant_keywords": ["graphs"]}),
        retrieval_case("ret-002"),
        retrieval_case("ret-003"),
    )
    checked = check_dataset(client, "air-mipp-retrieval-v1", wanted)
    uploaded = do_sync(client, wanted)
    assert checked.created == uploaded.created == ["ret-003"]
    assert checked.updated == uploaded.updated == ["ret-001"]
    assert checked.unchanged == uploaded.unchanged == ["ret-002"]


@pytest.mark.parametrize(
    "change",
    [
        {"created": ["a"]},
        {"updated": ["a"]},
        {"extra": ["a"]},
        {"duplicated": ["a"]},
        {"dataset_missing": True},
    ],
)
def test_any_one_difference_means_not_in_step(change):
    assert Result("ds", unchanged=["b"], **change).in_step is False


def test_a_result_with_only_unchanged_examples_is_in_step():
    assert Result("ds", unchanged=["a", "b"]).in_step is True


def test_describe_check_a_dataset_that_does_not_exist():
    result = Result("ds", created=["a", "b"], dataset_missing=True)
    assert (
        describe_check(result, verbose=False)
        == "ds: not in LangSmith yet (2 examples would be created)"
    )


def test_describe_check_a_dataset_in_step():
    result = Result("ds", unchanged=["a", "b", "c"])
    assert (
        describe_check(result, verbose=False)
        == "ds: in step with the file (3 examples)"
    )


def test_describe_check_counts_what_differs():
    result = Result("ds", created=["a"], updated=["b", "c"], unchanged=["d"])
    text = describe_check(result, verbose=False)
    assert text == "ds: 1 missing from LangSmith, 2 different from the file, 1 the same"


def test_describe_check_lists_the_cases_only_when_verbose():
    result = Result("ds", created=["a"], updated=["b"])
    assert "  missing a" not in describe_check(result, verbose=False)
    text = describe_check(result, verbose=True)
    assert "  missing a" in text and "  different b" in text


def test_describe_check_says_what_to_do_about_extras_and_duplicates():
    result = Result("ds", extra=["x", "y"], duplicated=["z"])
    text = describe_check(result, verbose=False)
    assert "In LangSmith but not in the file: x, y." in text
    assert "An upload leaves these alone; delete them in LangSmith" in text
    assert "More than one example for the same case id: z." in text


# ── the printed summary ──────────────────────────────────────


def test_describe_a_plain_result():
    result = Result("ds", created=["a", "b"], unchanged=["c"])
    assert describe(result, verbose=False) == "ds: 2 created, 0 updated, 1 unchanged"


def test_describe_verbose_lists_each_change():
    result = Result("ds", created=["a"], updated=["b"])
    text = describe(result, verbose=True)
    assert "  created a" in text and "  updated b" in text


def test_describe_warns_about_overwrites_extras_and_duplicates():
    result = Result("ds", updated=["a"], extra=["x", "y"], duplicated=["z"])
    text = describe(result, verbose=False)
    assert "differed from the file and were overwritten" in text
    assert "in LangSmith but not in the file (left alone): x, y" in text
    assert "more than one example for the same case id: z" in text


# ── main ─────────────────────────────────────────────────────


@pytest.fixture
def datasets(tmp_path, monkeypatch):
    write_dataset(
        tmp_path,
        monkeypatch,
        "retrieval",
        [retrieval_dict("ret-001"), retrieval_dict("ret-002", split="test")],
    )
    write_dataset(tmp_path, monkeypatch, "roadmap", [roadmap_dict("rdm-001")])
    write_dataset(tmp_path, monkeypatch, "voice", [voice_dict("vce-001")])
    write_dataset(tmp_path, monkeypatch, "fairness", fairness_pair())
    write_dataset(tmp_path, monkeypatch, "calibration", calibration_set())
    write_dataset(tmp_path, monkeypatch, "resume", resume_set())
    write_dataset(tmp_path, monkeypatch, "ats", ats_set())
    write_dataset(tmp_path, monkeypatch, "jd", jd_set())
    write_dataset(tmp_path, monkeypatch, "gap", gap_set())
    write_dataset(tmp_path, monkeypatch, "answer", answer_set())
    return tmp_path


def run(argv, client=None, environ=ENV, factory=None):
    return main(argv, client_factory=factory or (lambda: client), environ=environ)


def test_dry_run_needs_no_key_and_no_client(datasets, capsys):
    def never():
        raise AssertionError("a client was made")

    code = run(["--dry-run"], environ={}, factory=never)
    out = capsys.readouterr().out
    assert code == 0
    assert (
        "air-mipp-retrieval-v1: would send 2 examples from retrieval.v1.jsonl (dev 1, test 1)"
        in out
    )
    assert (
        "air-mipp-roadmap-v1: would send 1 examples from links.v1.jsonl (dev 1, test 0)"
        in out
    )
    assert (
        "air-mipp-voice-v1: would send 1 examples from answers.v1.jsonl (dev 1, test 0)"
        in out
    )


def test_without_a_key_nothing_is_uploaded_and_it_is_not_an_error(datasets, capsys):
    def never():
        raise AssertionError("a client was made")

    code = run([], environ={}, factory=never)
    assert code == 0
    assert (
        "LANGSMITH_API_KEY is not set, so nothing was uploaded."
        in capsys.readouterr().out
    )


def test_an_empty_key_counts_as_no_key(datasets, capsys):
    assert run([], environ={"LANGSMITH_API_KEY": ""}) == 0
    assert "not set" in capsys.readouterr().out


def test_a_run_with_a_key_uploads_every_area(datasets, capsys):
    client = FakeClient()
    code = run([], client)
    out = capsys.readouterr().out
    assert code == 0
    assert "air-mipp-retrieval-v1: 2 created, 0 updated, 0 unchanged" in out
    assert "air-mipp-roadmap-v1: 1 created, 0 updated, 0 unchanged" in out
    assert "air-mipp-voice-v1: 1 created, 0 updated, 0 unchanged" in out
    assert "air-mipp-fairness-v1: 2 created, 0 updated, 0 unchanged" in out
    assert "air-mipp-calibration-v1: 3 created, 0 updated, 0 unchanged" in out
    assert "air-mipp-resume-v1: 3 created, 0 updated, 0 unchanged" in out
    assert "air-mipp-ats-v1: 3 created, 0 updated, 0 unchanged" in out
    assert "air-mipp-jd-v1: 3 created, 0 updated, 0 unchanged" in out
    assert "air-mipp-gap-v1: 3 created, 0 updated, 0 unchanged" in out
    assert "air-mipp-answer-v1: 3 created, 0 updated, 0 unchanged" in out
    assert set(client.datasets) == {
        "air-mipp-retrieval-v1",
        "air-mipp-roadmap-v1",
        "air-mipp-voice-v1",
        "air-mipp-fairness-v1",
        "air-mipp-calibration-v1",
        "air-mipp-resume-v1",
        "air-mipp-ats-v1",
        "air-mipp-jd-v1",
        "air-mipp-gap-v1",
        "air-mipp-answer-v1",
    }


def test_one_area_only(datasets, capsys):
    client = FakeClient()
    run(["--area", "roadmap"], client)
    assert set(client.datasets) == {"air-mipp-roadmap-v1"}


def test_the_dataset_description_names_the_file_and_the_source_of_truth(datasets):
    client = FakeClient()
    run(["--area", "retrieval"], client)
    dataset = client.datasets["air-mipp-retrieval-v1"]
    assert "retrieval.v1.jsonl" in dataset.description
    assert "source of truth" in dataset.description
    assert dataset.metadata == {"area": "retrieval", "file": "retrieval.v1.jsonl"}


def test_a_second_run_is_all_unchanged(datasets, capsys):
    client = FakeClient()
    run([], client)
    capsys.readouterr()
    run([], client)
    out = capsys.readouterr().out
    assert "0 created, 0 updated, 2 unchanged" in out


def test_verbose_lists_the_cases_created(datasets, capsys):
    run(["--verbose", "--area", "retrieval"], FakeClient())
    assert "  created ret-001" in capsys.readouterr().out


def test_a_broken_dataset_stops_everything_before_anything_is_sent(
    datasets, monkeypatch, capsys
):
    path = datasets / "roadmap" / "links.v1.jsonl"
    path.write_text(json.dumps(roadmap_dict(split="x")) + "\n", encoding="utf-8")
    client = FakeClient()
    code = run([], client)
    err = capsys.readouterr().err
    assert code == 1
    assert "roadmap: PROBLEMS" in err and "links.v1.jsonl:1" in err
    assert client.calls == []  # retrieval was fine, but nothing was uploaded


def leak_in_retrieval(datasets, query="email jane@gmail.com for help"):
    path = datasets / "knowledge" / "retrieval.v1.jsonl"
    rows = [retrieval_dict("ret-001", query=query), retrieval_dict("ret-002")]
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def test_a_set_with_personal_data_stops_everything_before_anything_is_sent(
    datasets, capsys
):
    leak_in_retrieval(datasets)
    client = FakeClient()
    code = run([], client)
    err = capsys.readouterr().err
    assert code == 1
    assert "retrieval: PROBLEMS" in err
    assert "retrieval.v1.jsonl holds 1 thing(s) that look like personal data" in err
    assert "retrieval.v1.jsonl:1: input.query: email (ja******)" in err
    assert "jane@gmail.com" not in err
    assert client.calls == [] and client.datasets == {}  # the other areas were clean


@pytest.mark.parametrize("flag", ["--check", "--dry-run"])
def test_the_other_modes_refuse_a_set_with_personal_data_too(datasets, capsys, flag):
    leak_in_retrieval(datasets)
    client = ReadOnlyClient()
    assert run([flag], client) == 1
    assert "look like personal data" in capsys.readouterr().err
    assert client.calls == []


def test_a_reserved_example_address_is_not_personal_data(datasets, capsys):
    leak_in_retrieval(datasets, query="email jane@example.com for help")
    assert run([], FakeClient()) == 0
    assert "air-mipp-retrieval-v1: 2 created" in capsys.readouterr().out


def test_a_chosen_version_is_scanned_too(datasets, capsys):
    leak_in_retrieval(datasets)
    client = FakeClient()
    assert run(["--version", "1"], client) == 1
    assert "look like personal data" in capsys.readouterr().err
    assert client.calls == []


def test_a_case_that_is_wrong_is_reported_before_personal_data(datasets, capsys):
    path = datasets / "roadmap" / "links.v1.jsonl"
    row = roadmap_dict(split="x")
    row["notes"] = "Reach her on 98765 43210 about this plan."
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    assert run(["--area", "roadmap"], FakeClient()) == 1
    err = capsys.readouterr().err
    assert "links.v1.jsonl:1" in err and "personal data" not in err


def test_only_the_areas_that_are_asked_for_are_scanned(datasets, capsys):
    leak_in_retrieval(datasets)
    client = FakeClient()
    assert run(["--area", "roadmap"], client) == 0
    assert set(client.datasets) == {"air-mipp-roadmap-v1"}


def test_every_area_with_personal_data_is_named(datasets, capsys):
    leak_in_retrieval(datasets)
    path = datasets / "roadmap" / "links.v1.jsonl"
    row = roadmap_dict("rdm-001")
    row["notes"] = "Reach her on 98765 43210 about this plan."
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    assert run([], FakeClient()) == 1
    err = capsys.readouterr().err
    assert "retrieval: PROBLEMS" in err and "roadmap: PROBLEMS" in err
    assert "notes: phone (98******)" in err


def test_a_missing_version_exits_one(datasets, capsys):
    assert run(["--version", "9"], FakeClient()) == 1
    assert "no v9" in capsys.readouterr().err


def test_a_langsmith_error_exits_one_and_says_a_rerun_is_safe(datasets, capsys):
    class Broken(FakeClient):
        def has_dataset(self, **kwargs):
            raise RuntimeError("403 forbidden")

    code = run([], Broken())
    err = capsys.readouterr().err
    assert code == 1
    assert "Upload failed: RuntimeError: 403 forbidden" in err
    assert "Running it again is safe." in err


def test_an_upload_error_from_the_factory_exits_one(datasets, capsys):
    def factory():
        raise UploadError("the langsmith package is not installed")

    assert run([], factory=factory) == 1
    assert (
        "Upload failed: the langsmith package is not installed"
        in capsys.readouterr().err
    )


def test_make_client_says_what_to_install_when_the_package_is_missing(monkeypatch):
    monkeypatch.setitem(sys.modules, "langsmith", None)  # makes `import langsmith` fail
    with pytest.raises(UploadError, match="pip install langsmith"):
        up.make_client()


def test_a_bad_argument_exits_two(datasets):
    with pytest.raises(SystemExit) as stopped:
        run(["--area", "payroll"], FakeClient())
    assert stopped.value.code == 2


# ── main: --check ────────────────────────────────────────────


def never():
    raise AssertionError("a client was made")


def test_check_without_a_key_checks_nothing_and_is_not_an_error(datasets, capsys):
    code = run(["--check"], environ={}, factory=never)
    assert code == 0
    assert (
        "LANGSMITH_API_KEY is not set, so nothing was checked."
        in capsys.readouterr().out
    )


def test_check_with_an_empty_key_counts_as_no_key(datasets, capsys):
    assert run(["--check"], environ={"LANGSMITH_API_KEY": ""}, factory=never) == 0
    assert "so nothing was checked" in capsys.readouterr().out


def test_check_after_an_upload_finds_everything_in_step(datasets, capsys):
    client = FakeClient()
    run([], client)
    capsys.readouterr()
    reader = read_only_copy_of(client)
    code = run(["--check"], reader)
    out = capsys.readouterr().out
    assert code == 0
    assert "air-mipp-retrieval-v1: in step with the file (2 examples)" in out
    assert "air-mipp-roadmap-v1: in step with the file (1 examples)" in out
    assert "air-mipp-calibration-v1: in step with the file (3 examples)" in out
    assert "air-mipp-resume-v1: in step with the file (3 examples)" in out
    assert "air-mipp-ats-v1: in step with the file (3 examples)" in out
    assert "air-mipp-jd-v1: in step with the file (3 examples)" in out
    assert "air-mipp-gap-v1: in step with the file (3 examples)" in out
    assert "air-mipp-answer-v1: in step with the file (3 examples)" in out
    assert "All 10 datasets are in step with the files." in out
    assert [c[0] for c in reader.calls] == ["has_dataset"] * 10


def test_check_before_any_upload_exits_one_and_creates_nothing(datasets, capsys):
    client = ReadOnlyClient()
    code = run(["--check"], client)
    out = capsys.readouterr().out
    assert code == 1
    assert (
        "air-mipp-retrieval-v1: not in LangSmith yet (2 examples would be created)"
        in out
    )
    assert "10 of 10 datasets differ from the files." in out
    assert "It never deletes." in out
    assert client.datasets == {}


def test_check_reports_a_changed_file_and_leaves_langsmith_as_it_was(datasets, capsys):
    client = FakeClient()
    run([], client)
    capsys.readouterr()
    path = datasets / "knowledge" / "retrieval.v1.jsonl"
    rows = [
        retrieval_dict("ret-001", expected={"relevant_keywords": ["graphs"]}),
        retrieval_dict("ret-002", split="test"),
        retrieval_dict("ret-003"),
    ]
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    reader = read_only_copy_of(client)
    code = run(["--check", "--verbose"], reader)
    out = capsys.readouterr().out
    assert code == 1
    assert (
        "air-mipp-retrieval-v1: 1 missing from LangSmith, 1 different from the file, "
        "1 the same" in out
    )
    assert "  missing ret-003" in out and "  different ret-001" in out
    assert "air-mipp-roadmap-v1: in step with the file" in out
    assert "1 of 10 datasets differ from the files." in out
    stored = {e.metadata["case_id"]: e for e in client.only("air-mipp-retrieval-v1")}
    assert set(stored) == {"ret-001", "ret-002"}
    assert stored["ret-001"].outputs["relevant_keywords"] == ["dynamic programming"]


def test_check_reports_an_example_that_the_file_no_longer_has(datasets, capsys):
    client = FakeClient()
    run([], client)
    capsys.readouterr()
    path = datasets / "knowledge" / "retrieval.v1.jsonl"
    path.write_text(json.dumps(retrieval_dict("ret-001")) + "\n", encoding="utf-8")

    code = run(["--check"], read_only_copy_of(client))
    out = capsys.readouterr().out
    assert code == 1
    assert "In LangSmith but not in the file: ret-002." in out
    assert len(client.only("air-mipp-retrieval-v1")) == 2


def test_check_one_area_asks_about_that_dataset_only(datasets, capsys):
    client = FakeClient()
    run([], client)
    capsys.readouterr()
    reader = read_only_copy_of(client)
    assert run(["--check", "--area", "roadmap"], reader) == 0
    assert reader.calls == [("has_dataset", "air-mipp-roadmap-v1")]
    assert "All 1 datasets are in step with the files." in capsys.readouterr().out


def test_check_a_broken_dataset_stops_before_a_client_is_made(datasets, capsys):
    path = datasets / "roadmap" / "links.v1.jsonl"
    path.write_text(json.dumps(roadmap_dict(split="x")) + "\n", encoding="utf-8")
    code = run(["--check"], factory=never)
    err = capsys.readouterr().err
    assert code == 1
    assert "roadmap: PROBLEMS" in err and "links.v1.jsonl:1" in err


def test_check_cannot_be_combined_with_dry_run(datasets):
    with pytest.raises(SystemExit) as stopped:
        run(["--check", "--dry-run"], FakeClient())
    assert stopped.value.code == 2


def test_a_langsmith_error_during_a_check_exits_one_and_says_nothing_changed(
    datasets, capsys
):
    class Broken(ReadOnlyClient):
        def has_dataset(self, **kwargs):
            raise RuntimeError("403 forbidden")

    code = run(["--check"], Broken())
    err = capsys.readouterr().err
    assert code == 1
    assert "Check failed: RuntimeError: 403 forbidden" in err
    assert "Nothing was changed." in err


def test_an_upload_error_from_the_factory_during_a_check_exits_one(datasets, capsys):
    def factory():
        raise UploadError("the langsmith package is not installed")

    assert run(["--check"], factory=factory) == 1
    assert (
        "Check failed: the langsmith package is not installed"
        in capsys.readouterr().err
    )


def test_a_plain_upload_still_says_uploaded_without_a_key(datasets, capsys):
    run([], environ={}, factory=never)
    assert "so nothing was uploaded." in capsys.readouterr().out


def test_the_key_name_is_the_one_the_documentation_gives():
    assert up.KEY_NAME == "LANGSMITH_API_KEY"


def test_a_voice_case_is_sent_as_text_and_numbers_never_as_audio(datasets):
    client = FakeClient()
    run(["--area", "voice"], client)
    dataset = client.datasets["air-mipp-voice-v1"]
    (example,) = client.store[dataset.id].values()
    assert example.inputs == {
        "audio": "vce-001.m4a",
        "script": "I rolled back the deploy and then checked the logs again for errors.",
    }
    assert example.metadata["area"] == "voice"
