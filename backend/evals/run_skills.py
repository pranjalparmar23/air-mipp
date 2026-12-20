"""Measure how well skill phrases map to the skills taxonomy (Phase 9, task 2, step 4).

    python -m evals.run_skills                   # the whole set, report on screen
    python -m evals.run_skills --split dev       # tune on dev; test only confirms
    python -m evals.run_skills --family data --verbose
    python -m evals.run_skills --save            # also write the run to a file
    python -m evals.run_skills --compare mapping.v1.baseline.json
    python -m evals.run_skills --check           # only check the dataset file

Unlike the other runners this one is offline and instant: it calls
`app.skills.Taxonomy.resolve()` on each phrase. There is no model and no network,
so it costs nothing and can be re-run after every change to the taxonomy, the
aliases or the text rules.

A case is one phrase written the way a resume or job description would write it,
with the skills a careful person would accept for it (or none, when the taxonomy has
no fitting skill and the right answer is "no match"). See
`evals/datasets/skills/README.md` for the format and the metrics.

Why the set is not part of `evals/cases.py`: those cases are whole answers to judge
(20 to 60 each). This set is 150 or more one-line lookups, and the checks differ.
Reports, saved runs and comparisons use the same helpers as the other runners.
"""

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from app.registry import list_families
from app.skills import Resolution, Taxonomy, get_taxonomy
from app.skills.normalise import normalise_label
from evals.cases import DATASETS_DIR, SPLITS, DatasetError
from evals.metrics import fmt, render_table
from evals.reporting import (
    RESULTS_DIR,
    ReportError,
    compare_text,
    load_record,
    resolve_record_path,
    save_record,
)

AREA = "skills"
FOLDER = "skills"
NAME = "mapping"
GENERAL = "general"  # phrases every role writes, so they belong to no one family
ID_PATTERN = re.compile(r"^skm-\d{3}$")
VERSION_FILE = re.compile(rf"^{NAME}\.v(?P<number>\d+)\.jsonl$")
ALLOWED_TAGS = ("clear", "borderline", "no-match")
SOURCES = ("hand-written", "model-draft", "reviewed-draft")
MIN_NOTE = 20  # a borderline label must say why
TEXT_WIDTH = 60

# The verdicts, one per case.
HIT = "hit"  # answered, and the skill is one the label accepts
WRONG = "wrong"  # answered with a skill the label does not accept
FALSE_HIT = "false_hit"  # answered although the right answer was "no match"
MISSED = "missed"  # no answer (or ambiguous) although a skill was accepted
ABSTAIN = "abstain"  # no answer, and "no match" was the right answer
PASSING = (HIT, ABSTAIN)


# ── cases ────────────────────────────────────────────────────


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Accepted(_Strict):
    """One skill the label accepts: its label and where it comes from."""

    label: str
    src: Literal["esco", "onet"]


class PhraseCase(_Strict):
    id: str
    family: str
    track: Literal["technical", "non_technical", "general"]
    phrase: str
    shape: Literal["named", "concept", "soft"]
    accept: tuple[Accepted, ...]
    tags: tuple[str, ...]
    split: str
    note: str | None = None
    source: str
    added: date

    @model_validator(mode="after")
    def _check(self) -> "PhraseCase":
        problems: list[str] = []
        if not ID_PATTERN.match(self.id):
            problems.append("id must look like skm-001")
        if not self.phrase.strip():
            problems.append("phrase is empty")
        if self.split not in SPLITS:
            problems.append(f"split must be one of {', '.join(SPLITS)}")
        if self.source not in SOURCES:
            problems.append(f"source must be one of {', '.join(SOURCES)}")
        unknown = sorted(set(self.tags) - set(ALLOWED_TAGS))
        if unknown:
            problems.append(f"unknown tag(s): {', '.join(unknown)}")
        if len(set(self.tags)) != len(self.tags):
            problems.append("a tag is repeated")
        if ("clear" in self.tags) == ("borderline" in self.tags):
            problems.append("tags need exactly one of clear and borderline")
        if ("no-match" in self.tags) != (not self.accept):
            problems.append(
                "the no-match tag goes with an empty accept list, and only then"
            )
        if len(set(self.accept)) != len(self.accept):
            problems.append("accept lists the same skill twice")
        if "borderline" in self.tags and len((self.note or "").strip()) < MIN_NOTE:
            problems.append(f"a borderline case needs a note of {MIN_NOTE}+ characters")
        if problems:
            raise ValueError("; ".join(problems))
        return self


# ── reading and checking the file ────────────────────────────


def dataset_path(version: int | None = None, directory: Path | None = None) -> Path:
    """The file for a version, or the highest one that exists."""
    folder = (directory or DATASETS_DIR) / FOLDER
    found = {
        int(m["number"]): path
        for path in folder.glob(f"{NAME}.v*.jsonl")
        if (m := VERSION_FILE.match(path.name))
    }
    if not found:
        raise DatasetError([f"no {NAME}.v<N>.jsonl in {folder}"])
    if version is None:
        return found[max(found)]
    if version not in found:
        have = ", ".join(f"v{n}" for n in sorted(found))
        raise DatasetError([f"no version {version}. Have: {have}"])
    return found[version]


def version_of(path: Path) -> int:
    found = VERSION_FILE.match(path.name)
    return int(found["number"]) if found else 0


def read_cases(path: Path) -> list[PhraseCase]:
    """Every line of the file as a case. Raises DatasetError listing all mistakes."""
    problems: list[str] = []
    cases: list[PhraseCase] = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise DatasetError([f"cannot read {path}: {exc.strerror or exc}"]) from exc
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        where = f"{Path(path).name} line {number}"
        try:
            cases.append(PhraseCase.model_validate(json.loads(line)))
        except json.JSONDecodeError as exc:
            problems.append(f"{where}: not valid JSON ({exc.msg})")
        except ValidationError as exc:
            for err in exc.errors():
                field = ".".join(str(p) for p in err["loc"]) or "case"
                problems.append(f"{where}: {field}: {err['msg']}")
    if problems:
        raise DatasetError(problems)
    return cases


def family_tracks() -> dict[str, str]:
    """family id -> track, from the registry. `general` has its own track."""
    tracks = {f.id: f.track for f in list_families()}
    tracks[GENERAL] = "general"
    return tracks


def check_cases(
    cases: Sequence[PhraseCase],
    taxonomy: Taxonomy,
    tracks: Mapping[str, str] | None = None,
) -> list[str]:
    """Mistakes that need the whole set or the taxonomy to see. Empty means fine."""
    tracks = tracks if tracks is not None else family_tracks()
    known = {(s.label, s.src) for s in taxonomy.skills()}
    problems: list[str] = []
    seen_ids: dict[str, int] = {}
    seen_phrases: dict[str, str] = {}
    for case in cases:
        seen_ids[case.id] = seen_ids.get(case.id, 0) + 1
        if case.family not in tracks:
            problems.append(f"{case.id}: unknown family '{case.family}'")
        elif tracks[case.family] != case.track:
            problems.append(
                f"{case.id}: track '{case.track}' does not match family "
                f"'{case.family}' ({tracks[case.family]})"
            )
        key = normalise_label(case.phrase)
        if key in seen_phrases:
            problems.append(
                f"{case.id}: phrase '{case.phrase}' repeats {seen_phrases[key]}"
            )
        seen_phrases.setdefault(key, case.id)
        for accepted in case.accept:
            if (accepted.label, accepted.src) not in known:
                problems.append(
                    f"{case.id}: accepted skill '{accepted.label}' ({accepted.src}) "
                    "is not in the taxonomy"
                )
    problems.extend(f"{i}: id used {n} times" for i, n in seen_ids.items() if n > 1)
    return problems


def load_cases(
    path: Path, taxonomy: Taxonomy, tracks: Mapping[str, str] | None = None
) -> list[PhraseCase]:
    cases = read_cases(path)
    problems = check_cases(cases, taxonomy, tracks)
    if problems:
        raise DatasetError(problems)
    return cases


def select(
    cases: Iterable[PhraseCase],
    *,
    split: str | None = None,
    families: Sequence[str] = (),
    tags: Sequence[str] = (),
    ids: Sequence[str] = (),
) -> list[PhraseCase]:
    """Keep cases in one split, in any of the families, holding ALL the tags."""
    return [
        c
        for c in cases
        if (split is None or c.split == split)
        and (not families or c.family in families)
        and all(t in c.tags for t in tags)
        and (not ids or c.id in ids)
    ]


# ── scoring ──────────────────────────────────────────────────


@dataclass(frozen=True)
class CaseScore:
    id: str
    verdict: str
    how: str  # how the taxonomy resolved it: alias, preferred_label, unknown ...
    got: str | None  # label of the skill it answered with
    got_src: str | None
    groups: tuple[str, ...]  # the report groups this case belongs to
    split: str

    @property
    def ok(self) -> bool:
        return self.verdict in PASSING


def groups_of(case: PhraseCase) -> tuple[str, ...]:
    return (
        f"family={case.family}",
        f"track={case.track}",
        f"shape={case.shape}",
        *(f"tag={t}" for t in case.tags),
    )


def score_case(case: PhraseCase, resolution: Resolution) -> CaseScore:
    skill = resolution.skill
    if skill is None:
        verdict = MISSED if case.accept else ABSTAIN
    elif not case.accept:
        verdict = FALSE_HIT
    elif any(a.label == skill.label and a.src == skill.src for a in case.accept):
        verdict = HIT
    else:
        verdict = WRONG
    return CaseScore(
        id=case.id,
        verdict=verdict,
        how=resolution.how,
        got=skill.label if skill else None,
        got_src=skill.src if skill else None,
        groups=groups_of(case),
        split=case.split,
    )


def run_cases(
    cases: Sequence[PhraseCase],
    taxonomy: Taxonomy,
    *,
    use_aliases: bool = True,
) -> list[CaseScore]:
    return [
        score_case(case, taxonomy.resolve(case.phrase, use_aliases=use_aliases))
        for case in cases
    ]


@dataclass(frozen=True)
class Summary:
    cases: int
    counts: dict[str, int]  # verdicts, plus "ambiguous" and the `how` of each hit
    answerable: int  # cases where the label accepts some skill
    unanswerable: int  # cases where "no match" is right
    recall: float | None  # hits / answerable
    precision: float | None  # hits / everything it answered
    false_hit_rate: float | None  # false hits / unanswerable
    coverage: float | None  # answered / cases
    accuracy: float | None  # (hits + right abstentions) / cases

    def as_dict(self) -> dict[str, Any]:
        return {
            "cases": self.cases,
            "answerable": self.answerable,
            "unanswerable": self.unanswerable,
            "recall": self.recall,
            "precision": self.precision,
            "false_hit_rate": self.false_hit_rate,
            "coverage": self.coverage,
            "accuracy": self.accuracy,
            "counts": self.counts,
        }


def _ratio(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def summarise(scores: Sequence[CaseScore]) -> Summary:
    verdicts = Counter(s.verdict for s in scores)
    hit, wrong, false_hit = verdicts[HIT], verdicts[WRONG], verdicts[FALSE_HIT]
    answerable = hit + wrong + verdicts[MISSED]
    unanswerable = false_hit + verdicts[ABSTAIN]
    answered = hit + wrong + false_hit
    counts = {v: verdicts[v] for v in (HIT, WRONG, FALSE_HIT, MISSED, ABSTAIN)}
    counts["ambiguous"] = sum(1 for s in scores if s.how == "ambiguous")
    for how in sorted({s.how for s in scores if s.verdict == HIT}):
        counts[f"hit_by_{how}"] = sum(
            1 for s in scores if s.verdict == HIT and s.how == how
        )
    return Summary(
        cases=len(scores),
        counts=counts,
        answerable=answerable,
        unanswerable=unanswerable,
        recall=_ratio(hit, answerable),
        precision=_ratio(hit, answered),
        false_hit_rate=_ratio(false_hit, unanswerable),
        coverage=_ratio(answered, len(scores)),
        accuracy=_ratio(hit + verdicts[ABSTAIN], len(scores)),
    )


def report_skills(scores: Sequence[CaseScore]) -> dict[str, Summary]:
    """Scores for all cases, each split, and each family, track, shape and tag."""
    groups: dict[str, list[CaseScore]] = {"all": list(scores)}
    for split in sorted({s.split for s in scores}):
        groups[f"split={split}"] = [s for s in scores if s.split == split]
    for name in sorted({g for s in scores for g in s.groups}):
        groups[name] = [s for s in scores if name in s.groups]
    return {name: summarise(members) for name, members in groups.items()}


# ── printing ─────────────────────────────────────────────────

COLUMNS = ["group", "cases", "recall", "precision", "false_hit", "coverage", "accuracy"]


def _row(name: str, s: Summary) -> list[Any]:
    return [
        name,
        s.cases,
        fmt(s.recall),
        fmt(s.precision),
        fmt(s.false_hit_rate),
        fmt(s.coverage),
        fmt(s.accuracy),
    ]


def format_report(report: Mapping[str, Summary]) -> str:
    """Two tables: the overall cut, and one row per role family."""
    families = [k for k in report if k.startswith("family=")]
    overall = [k for k in report if k not in families]
    first = render_table(COLUMNS, [_row(k, report[k]) for k in overall])
    second = render_table(
        COLUMNS, [_row(k.removeprefix("family="), report[k]) for k in families]
    )
    return f"Overall\n{first}\n\nBy role family\n{second}"


LEGEND = (
    "recall      right skill found / cases that have a right skill\n"
    "precision   right skill found / every case it answered\n"
    "false_hit   answered when 'no match' was right / cases where it was\n"
    "coverage    answered / all cases\n"
    "accuracy    (right skill + right 'no match') / all cases"
)


def _short(text: str, width: int = TEXT_WIDTH) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def wanted(case: PhraseCase) -> str:
    if not case.accept:
        return "no match"
    return " | ".join(f"{a.label} ({a.src})" for a in case.accept)


def describe(case: PhraseCase, score: CaseScore) -> str:
    got = f"{score.got} ({score.got_src})" if score.got else score.how
    return (
        f"{case.id} [{case.family}] '{_short(case.phrase)}': {score.verdict}. "
        f"Got: {_short(got)}. Wanted: {_short(wanted(case), 90)}"
    )


def case_line(case: PhraseCase, score: CaseScore) -> str:
    mark = "ok  " if score.ok else "FAIL"
    return f"  {mark} {describe(case, score)}"


def case_record(score: CaseScore) -> dict[str, Any]:
    return {
        "id": score.id,
        "ok": score.ok,
        "verdict": score.verdict,
        "how": score.how,
        "got": score.got,
    }


def settings_of(taxonomy: Taxonomy, *, use_aliases: bool) -> dict[str, Any]:
    sources = taxonomy.meta.get("sources", {})
    return {
        "esco": (sources.get("esco") or {}).get("version"),
        "onet": (sources.get("onet") or {}).get("version"),
        "skills": len(taxonomy),
        "aliases": len(taxonomy.aliases) if use_aliases else 0,
        "normalise_version": taxonomy.meta.get("normalise_version"),
    }


def settings_text(settings: Mapping[str, Any]) -> str:
    return (
        f"Taxonomy: ESCO {settings['esco']} + O*NET {settings['onet']}, "
        f"{settings['skills']:,} skills, {settings['aliases']} aliases, "
        f"text rules v{settings['normalise_version']}"
    )


def build_record(
    scores: Sequence[CaseScore],
    *,
    dataset: str,
    version: int,
    filters: Mapping[str, Any],
    settings: Mapping[str, Any],
    now: datetime,
) -> dict[str, Any]:
    return {
        "area": AREA,
        "dataset": dataset,
        "version": version,
        "run_at": now.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "filters": dict(filters),
        "settings": dict(settings),
        "report": {k: v.as_dict() for k, v in report_skills(scores).items()},
        "cases": [case_record(s) for s in scores],
    }


# ── command line ─────────────────────────────────────────────


def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.run_skills",
        description="Measure how skill phrases map to the skills taxonomy (offline).",
    )
    parser.add_argument("--split", choices=SPLITS, help="only this split")
    parser.add_argument(
        "--family",
        action="append",
        default=[],
        help="only this role family, or general (repeatable)",
    )
    parser.add_argument(
        "--tag",
        action="append",
        default=[],
        help="only cases with this tag (repeatable)",
    )
    parser.add_argument(
        "--case", action="append", default=[], help="only this case id (repeatable)"
    )
    parser.add_argument("--version", type=int, help="dataset version (default: latest)")
    parser.add_argument(
        "--file", metavar="JSONL", help="a file of cases instead of the dataset"
    )
    parser.add_argument(
        "--no-aliases",
        action="store_true",
        help="ignore aliases.yaml, to see what the labels alone can do",
    )
    parser.add_argument(
        "--check", action="store_true", help="check the dataset file and stop"
    )
    parser.add_argument("--verbose", action="store_true", help="one line per case")
    parser.add_argument("--save", action="store_true", help="write the run to a file")
    parser.add_argument("--compare", metavar="FILE", help="compare with a saved run")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    taxonomy_factory: Callable[[], Taxonomy] = get_taxonomy,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    results_dir: Path = RESULTS_DIR,
    datasets_dir: Path | None = None,
) -> int:
    args = _make_parser().parse_args(argv)
    try:
        taxonomy = taxonomy_factory()
        path = (
            Path(args.file) if args.file else dataset_path(args.version, datasets_dir)
        )
        cases = load_cases(path, taxonomy)
    except DatasetError as exc:
        print("The dataset has problems:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    except Exception as exc:  # the taxonomy could not load: say why, do not trace
        print(f"Cannot load the skills taxonomy: {exc}", file=sys.stderr)
        return 2

    if args.check:
        print(f"{path.name}: {len(cases)} cases, no problems.")
        return 0

    unknown = sorted(set(args.case) - {c.id for c in cases})
    if unknown:
        print(f"No such case: {', '.join(unknown)}", file=sys.stderr)
        return 1
    bad_family = sorted(set(args.family) - set(family_tracks()))
    if bad_family:
        print(f"No such family: {', '.join(bad_family)}", file=sys.stderr)
        return 1
    chosen = select(
        cases,
        split=args.split,
        families=args.family,
        tags=args.tag,
        ids=args.case,
    )
    if not chosen:
        print("No case matches these options.", file=sys.stderr)
        return 1

    baseline = None
    if args.compare:
        try:
            baseline = load_record(
                resolve_record_path(args.compare, path.parent, results_dir)
            )
        except ReportError as exc:
            print(exc, file=sys.stderr)
            return 1
        if baseline["area"] != AREA:
            print(
                f"{args.compare} is a {baseline['area']} run, not {AREA}.",
                file=sys.stderr,
            )
            return 1

    started = now()
    use_aliases = not args.no_aliases
    settings = settings_of(taxonomy, use_aliases=use_aliases)
    scores = run_cases(chosen, taxonomy, use_aliases=use_aliases)
    by_id = {c.id: c for c in chosen}

    print(f"Skills mapping set: {path.name}, {len(chosen)} of {len(cases)} cases")
    print(settings_text(settings))
    print()
    print(format_report(report_skills(scores)))
    print()
    print(LEGEND)
    print()

    if args.verbose:
        for score in scores:
            print(case_line(by_id[score.id], score))
        print()

    failed = [s for s in scores if not s.ok]
    if failed:
        print(
            f"{len(failed)} case(s) did not pass. "
            "Decide for each: label wrong, or mapper wrong?"
        )
        for score in failed:
            print(f"  {describe(by_id[score.id], score)}")
    else:
        print("Every case passed.")

    record = build_record(
        scores,
        dataset=path.name,
        version=version_of(path),
        filters={
            "split": args.split,
            "families": sorted(args.family),
            "tags": sorted(args.tag),
            "cases": sorted(args.case),
        },
        settings=settings,
        now=started,
    )
    if baseline is not None:
        print()
        print(compare_text(baseline, record))
    if args.save:
        saved = save_record(record, now=started, results_dir=results_dir)
        print(f"\nSaved: {saved}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
