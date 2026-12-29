"""Write the blank ratings sheet a person fills in to rate the calibration answers.

From backend/:

    python -m evals.export_ratings                       # ratings.v<N>.csv next to the dataset
    python -m evals.export_ratings --split dev           # only the answers of one split
    python -m evals.export_ratings --case cal-007 --case cal-012 --out retest.csv
    python -m evals.export_ratings --file my_draft.v1.jsonl --out my_ratings.csv

The sheet has one row for each answer and dimension of its rubric:

    case_id  dimension  score  note  setup  question  answer  what_to_judge

`case_id` and `dimension` are filled in; the person fills in `score` (0 to 10, or `n/a` when
the dimension cannot be judged from this one answer) and may add a `note`. The setup, the
question and the answer are given on the first row of each answer, and `what_to_judge` (the
dimension's definition, and what it does not measure) on every row. Open the file in Excel,
Numbers or Google Sheets and save it as CSV again. `evals/agreement.py` reads it back and
ignores every column but the first three.

**The sheet is blind.** It never shows what the answer was written to be (weak, middling or
strong), the split, the tags, or any score of the evaluator, so the rating is not
influenced by them. The answers of one role family are kept together, and their order inside
the family is shuffled (the same way every time, `--seed` changes it), so the order of the
file does not give the quality away either.

An existing file is never overwritten: a sheet with ratings in it is a day of work. Give
`--out` another name, or delete the old file yourself.
"""

import argparse
import csv
import random
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from app.registry.rubrics import get_rubric
from evals.cases import (
    SPLITS,
    CalibrationCase,
    DatasetError,
    dataset_path,
    load_dataset,
    read_cases,
    select,
)

AREA = "calibration"
COLUMNS = (
    "case_id",
    "dimension",
    "score",
    "note",
    "setup",
    "question",
    "answer",
    "what_to_judge",
)
DEFAULT_SEED = 1


def order_for_rating(
    cases: Sequence[CalibrationCase], seed: int = DEFAULT_SEED
) -> list[CalibrationCase]:
    """Keep each role family together (in the order the families first appear) and shuffle
    the answers inside a family, the same way for the same seed."""
    families: dict[str, list[CalibrationCase]] = {}
    for case in cases:
        families.setdefault(case.input.role_family, []).append(case)
    rng = random.Random(seed)
    ordered: list[CalibrationCase] = []
    for members in families.values():
        shuffled = list(members)
        rng.shuffle(shuffled)
        ordered.extend(shuffled)
    return ordered


def setup_text(case: CalibrationCase) -> str:
    """What the interview was, in a line: family, type, level, role (and a spoken note)."""
    given = case.input
    text = (
        f"{given.role_family} / {given.interview_type} / {given.level}: "
        f"applying as {given.role}"
    )
    if given.company:
        text += f" at {given.company}"
    if given.spoken:
        text += (
            ". Spoken answer, written down by speech recognition: judge what was said, "
            "not the punctuation"
        )
    return text


def sheet_rows(
    cases: Sequence[CalibrationCase], seed: int = DEFAULT_SEED
) -> list[dict[str, str]]:
    """The rows of the sheet. Nothing in them says how the answer was meant to be."""
    rows: list[dict[str, str]] = []
    for case in order_for_rating(cases, seed):
        rubric = get_rubric(case.input.interview_type)
        for number, dimension in enumerate(rubric.dimensions):
            first = number == 0
            rows.append(
                {
                    "case_id": case.id,
                    "dimension": dimension.key,
                    "score": "",
                    "note": "",
                    "setup": setup_text(case) if first else "",
                    "question": case.input.question if first else "",
                    "answer": case.input.answer if first else "",
                    "what_to_judge": (
                        f"{dimension.label}: {dimension.definition.strip()} "
                        f"Not this: {dimension.not_this.strip()}"
                    ),
                }
            )
    return rows


def write_sheet(path: Path, rows: Sequence[dict[str, str]]) -> None:
    """Write the sheet. A byte-order mark lets Excel open the accents and quotes right."""
    with Path(path).open("x", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


# ── command line ─────────────────────────────────────────────


def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.export_ratings",
        description="Write the blank ratings sheet for the calibration answers.",
    )
    parser.add_argument("--split", choices=SPLITS, help="only this split")
    parser.add_argument(
        "--tag",
        action="append",
        default=[],
        help="only cases with this tag (repeatable)",
    )
    parser.add_argument(
        "--case",
        action="append",
        default=[],
        help="only this case id (repeatable)",
    )
    parser.add_argument("--version", type=int, help="dataset version (default: latest)")
    parser.add_argument(
        "--file", metavar="JSONL", help="a file of calibration cases instead of the set"
    )
    parser.add_argument(
        "--out",
        metavar="CSV",
        help="where to write (default: ratings.v<N>.csv next to the dataset)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"changes the order inside each family (default {DEFAULT_SEED})",
    )
    return parser


def _load(args: argparse.Namespace) -> tuple[Path, list[CalibrationCase]]:
    if args.file:
        path = Path(args.file)
        cases = read_cases(path)
        other = [c.id for c in cases if c.area != AREA]
        if other:
            raise DatasetError(
                [f"{path.name}: cases of another area: {', '.join(other)}"]
            )
        return path, [c for c in cases if isinstance(c, CalibrationCase)]
    return dataset_path(AREA, args.version), [
        c for c in load_dataset(AREA, args.version) if isinstance(c, CalibrationCase)
    ]


def main(argv: Sequence[str] | None = None) -> int:
    args = _make_parser().parse_args(argv)
    try:
        path, cases = _load(args)
    except DatasetError as exc:
        print("The dataset has problems:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    unknown = sorted(set(args.case) - {c.id for c in cases})
    if unknown:
        print(f"No such case: {', '.join(unknown)}", file=sys.stderr)
        return 1
    chosen = select(cases, split=args.split, tags=args.tag)
    if args.case:
        chosen = [c for c in chosen if c.id in set(args.case)]
    if not chosen:
        print("No case matches these options.", file=sys.stderr)
        return 1

    if args.out:
        out = Path(args.out)
    else:
        found = re.search(r"\.v(\d+)\.jsonl$", path.name)
        if not found:
            print(
                f"{path.name} has no version number in its name, so say where to write "
                "with --out.",
                file=sys.stderr,
            )
            return 1
        out = path.with_name(f"ratings.v{found.group(1)}.csv")
    if out.exists():
        print(
            f"{out} already exists and is not overwritten (it may hold ratings). "
            "Choose another name with --out, or delete it yourself.",
            file=sys.stderr,
        )
        return 1

    rows = sheet_rows(chosen, args.seed)
    try:
        write_sheet(out, rows)
    except OSError as exc:
        print(f"Cannot write {out}: {exc.strerror or exc}", file=sys.stderr)
        return 1
    print(f"Wrote {out}: {len(chosen)} answer(s), {len(rows)} row(s) to fill in.")
    print(
        "Fill in the score column (0 to 10, or n/a when one answer cannot show the "
        "dimension), save as CSV, and do not look at the evaluator's scores first."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
