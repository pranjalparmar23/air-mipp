"""Upload a golden set to a LangSmith dataset. Optional: it does nothing without a key.

The JSONL files stay the source of truth. This copies them to LangSmith so a run can be
looked at there. Nothing is read back into the files.

How a case maps to a LangSmith example:

    case.input   -> example inputs
    case.expected -> example reference outputs
    case.split   -> example split (dev or test)
    case.id, area, tags, source, added, notes, pair_with -> example metadata

One dataset per area and version, for example `air-mipp-retrieval-v1`. A published
version is never edited, so a `v2` file becomes a new dataset and `v1` stays as it was.

Examples are matched by case id (stored in the metadata as `case_id`), so running this
again changes nothing that is already the same. It creates the missing examples and
overwrites the ones that differ from the file. It never deletes: an example in LangSmith
that has no case in the file is only reported.

Run from backend/:

    python -m evals.langsmith_upload --dry-run          # show what would be sent, no network
    python -m evals.langsmith_upload                    # every area, latest versions
    python -m evals.langsmith_upload --area retrieval --version 1 --verbose
    python -m evals.langsmith_upload --check            # compare with LangSmith, change nothing

`--check` only reads. It tells you whether the datasets in LangSmith still match the files:
cases missing there, cases that differ, examples that are not in the file, and datasets that
do not exist yet. It exits 1 when it finds any of them, so it can be used in a script.

It reads `LANGSMITH_API_KEY` from the environment or from backend/.env. Without it the
command prints a note and exits 0, so it is safe in any script. The cases are synthetic
and hold no secrets, but they do leave this machine, so leave the key unset if you do not
want that. Before anything is sent, every dataset is scanned for personal data
(`evals/privacy.py`). A finding stops the whole command with exit 1, in every mode, and
nothing is sent or compared.

Voice cases send the script text and the numbers only. The recordings (a person's voice)
are never uploaded: the case holds just the audio file's name.
"""

import argparse
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evals.cases import DATASETS, Case, DatasetError, dataset_path, load_dataset
from evals.privacy import refusal_lines, scan_file

DATASET_PREFIX = "air-mipp"
KEY_NAME = "LANGSMITH_API_KEY"
_VERSION_IN_NAME = re.compile(r"\.v(\d+)\.jsonl$")

# The metadata keys this file writes. Any other key LangSmith adds is left alone.
_METADATA_FIELDS = ("area", "tags", "split", "source", "added", "notes", "pair_with")


class UploadError(Exception):
    """Something that stops an upload (a missing package, a LangSmith error)."""


@dataclass
class Result:
    """What one dataset sync did."""

    dataset: str
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)  # in LangSmith, not in the file
    duplicated: list[str] = field(default_factory=list)  # case id seen twice remotely
    dataset_missing: bool = False  # --check only: LangSmith has no such dataset yet

    @property
    def in_step(self) -> bool:
        """True when LangSmith holds exactly what the file holds (read by --check)."""
        return not (
            self.dataset_missing
            or self.created
            or self.updated
            or self.extra
            or self.duplicated
        )


def dataset_name(area: str, version: int) -> str:
    return f"{DATASET_PREFIX}-{area}-v{version}"


def version_of(path: Path) -> int:
    """3 from 'links.v3.jsonl'."""
    match = _VERSION_IN_NAME.search(path.name)
    if not match:
        raise UploadError(f"cannot read a version number from {path.name}")
    return int(match.group(1))


def build_example(case: Case) -> dict[str, Any]:
    """One case as the parts of a LangSmith example. Plain JSON values only."""
    metadata: dict[str, Any] = {"case_id": case.id}
    dumped = case.model_dump(mode="json", exclude_none=True)
    for key in _METADATA_FIELDS:
        if key in dumped:
            metadata[key] = dumped[key]
    return {
        "case_id": case.id,
        "inputs": case.input.model_dump(mode="json", exclude_none=True),
        "outputs": case.expected.model_dump(mode="json", exclude_none=True),
        "metadata": metadata,
        "split": case.split,
    }


def differs(example: Mapping[str, Any], remote: Any) -> bool:
    """True when a LangSmith example is not the same as the case it came from.

    Only the keys this file writes are compared, so extra metadata that LangSmith adds
    does not look like a change.
    """
    if (remote.inputs or {}) != example["inputs"]:
        return True
    if (remote.outputs or {}) != example["outputs"]:
        return True
    remote_metadata = remote.metadata or {}
    return any(remote_metadata.get(k) != v for k, v in example["metadata"].items())


def _remote_by_case_id(
    client: Any, dataset_id: Any
) -> tuple[dict[str, Any], list[str]]:
    """The examples already in the dataset, keyed by case id, and ids that appear twice."""
    found: dict[str, Any] = {}
    twice: list[str] = []
    for remote in client.list_examples(dataset_id=dataset_id):
        case_id = (remote.metadata or {}).get("case_id")
        if not case_id:
            continue  # added by hand in LangSmith; not ours
        if case_id in found:
            twice.append(case_id)
        else:
            found[case_id] = remote
    return found, sorted(set(twice))


def _compare(
    examples: Sequence[Mapping[str, Any]], remote: Mapping[str, Any]
) -> tuple[list[Mapping[str, Any]], list[tuple[Mapping[str, Any], Any]], list[str]]:
    """Sort the examples into: not in LangSmith, different there, and the same.

    Used by both `sync` (which then writes) and `check_dataset` (which does not).
    """
    missing: list[Mapping[str, Any]] = []
    changed: list[tuple[Mapping[str, Any], Any]] = []
    same: list[str] = []
    for example in examples:
        current = remote.get(example["case_id"])
        if current is None:
            missing.append(example)
        elif differs(example, current):
            changed.append((example, current))
        else:
            same.append(example["case_id"])
    return missing, changed, same


def sync(
    client: Any,
    name: str,
    examples: Sequence[Mapping[str, Any]],
    *,
    description: str,
    metadata: Mapping[str, Any],
) -> Result:
    """Make the LangSmith dataset `name` hold these examples. Never deletes anything."""
    result = Result(dataset=name)
    if client.has_dataset(dataset_name=name):
        dataset = client.read_dataset(dataset_name=name)
    else:
        dataset = client.create_dataset(
            name, description=description, metadata=dict(metadata)
        )

    remote, result.duplicated = _remote_by_case_id(client, dataset.id)

    missing, changed, result.unchanged = _compare(examples, remote)
    for example, current in changed:
        client.update_example(
            current.id,
            inputs=example["inputs"],
            outputs=example["outputs"],
            metadata=example["metadata"],
            split=example["split"],
        )
        result.updated.append(example["case_id"])

    if missing:
        client.create_examples(
            dataset_id=dataset.id,
            inputs=[e["inputs"] for e in missing],
            outputs=[e["outputs"] for e in missing],
            metadata=[e["metadata"] for e in missing],
            splits=[e["split"] for e in missing],
        )
        result.created = [e["case_id"] for e in missing]

    wanted = {e["case_id"] for e in examples}
    result.extra = sorted(set(remote) - wanted)
    return result


def check_dataset(
    client: Any, name: str, examples: Sequence[Mapping[str, Any]]
) -> Result:
    """Compare the LangSmith dataset `name` with these examples. Only reads.

    In the result, `created` holds the cases LangSmith does not have yet and `updated` the
    ones that differ from the file: what an upload would create and overwrite.
    """
    result = Result(dataset=name)
    if not client.has_dataset(dataset_name=name):
        result.dataset_missing = True
        result.created = [e["case_id"] for e in examples]
        return result

    dataset = client.read_dataset(dataset_name=name)
    remote, result.duplicated = _remote_by_case_id(client, dataset.id)
    missing, changed, result.unchanged = _compare(examples, remote)
    result.created = [e["case_id"] for e in missing]
    result.updated = [e["case_id"] for e, _ in changed]
    result.extra = sorted(set(remote) - {e["case_id"] for e in examples})
    return result


def describe(result: Result, *, verbose: bool) -> str:
    """The summary printed for one dataset."""
    lines = [
        f"{result.dataset}: {len(result.created)} created, {len(result.updated)} "
        f"updated, {len(result.unchanged)} unchanged"
    ]
    if verbose:
        for label, ids in (
            ("created", result.created),
            ("updated", result.updated),
        ):
            lines.extend(f"  {label} {i}" for i in ids)
    if result.updated:
        lines.append(
            "  Note: these examples differed from the file and were overwritten with "
            "the file's version. A published version should not change; if this one "
            "is frozen, find out why the file changed."
        )
    if result.extra:
        lines.append(
            f"  Warning: in LangSmith but not in the file (left alone): "
            f"{', '.join(result.extra)}"
        )
    if result.duplicated:
        lines.append(
            f"  Warning: more than one example for the same case id: "
            f"{', '.join(result.duplicated)}. Delete the copies in LangSmith."
        )
    return "\n".join(lines)


def describe_check(result: Result, *, verbose: bool) -> str:
    """The summary printed for one dataset by --check."""
    if result.dataset_missing:
        return (
            f"{result.dataset}: not in LangSmith yet "
            f"({len(result.created)} examples would be created)"
        )
    if result.in_step:
        return f"{result.dataset}: in step with the file ({len(result.unchanged)} examples)"
    lines = [
        f"{result.dataset}: {len(result.created)} missing from LangSmith, "
        f"{len(result.updated)} different from the file, "
        f"{len(result.unchanged)} the same"
    ]
    if verbose:
        for label, ids in (("missing", result.created), ("different", result.updated)):
            lines.extend(f"  {label} {i}" for i in ids)
    if result.extra:
        lines.append(
            f"  In LangSmith but not in the file: {', '.join(result.extra)}. An upload "
            "leaves these alone; delete them in LangSmith if they should go."
        )
    if result.duplicated:
        lines.append(
            f"  More than one example for the same case id: "
            f"{', '.join(result.duplicated)}. Delete the copies in LangSmith."
        )
    return "\n".join(lines)


def _load_env() -> None:
    """Read backend/.env, so the key can live there like the other keys."""
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass


def make_client() -> Any:
    """The real LangSmith client. The package is imported only when it is needed."""
    try:
        from langsmith import Client
    except ImportError as exc:
        raise UploadError(
            "the langsmith package is not installed (pip install langsmith)"
        ) from exc
    return Client()


def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.langsmith_upload",
        description="Copy a golden set to a LangSmith dataset (optional; needs "
        f"{KEY_NAME}).",
    )
    parser.add_argument(
        "--area", choices=sorted(DATASETS), help="one area (default: all)"
    )
    parser.add_argument(
        "--version", type=int, help="a version number (default: latest)"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="show what would be sent. No network, no key needed.",
    )
    mode.add_argument(
        "--check",
        action="store_true",
        help="compare LangSmith with the files and change nothing. Needs the key. "
        "Exits 1 when they differ.",
    )
    parser.add_argument(
        "--verbose", action="store_true", help="list each case created or updated"
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    client_factory: Callable[[], Any] | None = None,
    environ: Mapping[str, str] | None = None,
) -> int:
    """Exit 0: done, or nothing to do without a key. 1: a problem (with --check, also
    LangSmith differing from the files). 2: bad arguments."""
    args = _make_parser().parse_args(argv)
    if environ is None:
        _load_env()
        environ = os.environ

    # Check and build every dataset before sending anything.
    prepared: list[tuple[str, Path, list[dict[str, Any]]]] = []
    problems = False
    for area in [args.area] if args.area else sorted(DATASETS):
        try:
            path = dataset_path(area, args.version)
            cases = load_dataset(area, args.version)
            leaks = scan_file(path).problems
            if leaks:
                raise DatasetError(refusal_lines(path.name, leaks))
            prepared.append(
                (
                    dataset_name(area, version_of(path)),
                    path,
                    [build_example(c) for c in cases],
                )
            )
        except (DatasetError, UploadError) as exc:
            problems = True
            print(f"{area}: PROBLEMS", file=sys.stderr)
            for line in getattr(exc, "problems", None) or [str(exc)]:
                print(f"  {line}", file=sys.stderr)
    if problems:
        return 1

    if args.dry_run:
        for name, path, examples in prepared:
            test = sum(1 for e in examples if e["split"] == "test")
            print(
                f"{name}: would send {len(examples)} examples from {path.name} "
                f"(dev {len(examples) - test}, test {test})"
            )
        return 0

    if not environ.get(KEY_NAME):
        done = "checked" if args.check else "uploaded"
        print(f"{KEY_NAME} is not set, so nothing was {done}.")
        return 0

    if args.check:
        return _run_check(prepared, client_factory, verbose=args.verbose)

    try:
        client = (client_factory or make_client)()
        for name, path, examples in prepared:
            area = examples[0]["metadata"]["area"] if examples else "unknown"
            result = sync(
                client,
                name,
                examples,
                description=(
                    f"AIR-MIPP golden set ({area}). Copy of "
                    f"backend/evals/datasets/.../{path.name}. The file in the "
                    "repository is the source of truth; do not edit here."
                ),
                metadata={"area": area, "file": path.name},
            )
            print(describe(result, verbose=args.verbose))
    except UploadError as exc:
        print(f"Upload failed: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # LangSmith or the network; report it, do not dump a trace
        print(
            f"Upload failed: {type(exc).__name__}: {exc}\n"
            "Some examples may already have been sent. Running it again is safe.",
            file=sys.stderr,
        )
        return 1
    return 0


def _run_check(
    prepared: Sequence[tuple[str, Path, list[dict[str, Any]]]],
    client_factory: Callable[[], Any] | None,
    *,
    verbose: bool,
) -> int:
    """--check: print how each dataset compares with its file. 1 if any differs."""
    differing = 0
    try:
        client = (client_factory or make_client)()
        for name, _path, examples in prepared:
            result = check_dataset(client, name, examples)
            print(describe_check(result, verbose=verbose))
            if not result.in_step:
                differing += 1
    except UploadError as exc:
        print(f"Check failed: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # LangSmith or the network; report it, do not dump a trace
        print(
            f"Check failed: {type(exc).__name__}: {exc}\nNothing was changed.",
            file=sys.stderr,
        )
        return 1

    if differing:
        print(
            f"{differing} of {len(prepared)} datasets differ from the files. "
            "`python -m evals.langsmith_upload` creates the missing examples and "
            "overwrites the different ones. It never deletes."
        )
        return 1
    print(f"All {len(prepared)} datasets are in step with the files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
