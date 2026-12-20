"""Unit tests for evals/run_skills.py (the skill mapping measurement).

Most tests use a tiny invented taxonomy and invented cases. The last section checks
the shipped dataset against the real extract, so a rebuild that drops a skill the labels
accept is caught here and not in a later run.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.skills import Taxonomy, get_taxonomy, load_taxonomy
from app.skills.normalise import NORMALISE_VERSION
from evals.cases import DatasetError
from evals.reporting import load_record
from evals.run_skills import (
    ABSTAIN,
    FALSE_HIT,
    HIT,
    MISSED,
    WRONG,
    PhraseCase,
    check_cases,
    dataset_path,
    load_cases,
    main,
    read_cases,
    report_skills,
    run_cases,
    score_case,
    select,
    summarise,
)

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)
TRACKS = {
    "software-engineering": "technical",
    "finance": "non_technical",
    "general": "general",
}

BUDGET = "esco:00000000-0000-4000-8000-0000000000a1"
SQL = "esco:00000000-0000-4000-8000-0000000000a2"
LEAD_1 = "esco:00000000-0000-4000-8000-0000000000a3"
LEAD_2 = "esco:00000000-0000-4000-8000-0000000000a4"
DOCKER = "onet:docker"
SQL_ONET = "onet:sql"  # same label as SQL, other source


def skill(skill_id, label, alt=()):
    return {
        "id": skill_id,
        "label": label,
        "alt": list(alt),
        "src": skill_id.split(":")[0],
        "kind": "skill",
        "reuse": None,
    }


def make_taxonomy(tmp_path: Path) -> Taxonomy:
    skills = [
        skill(BUDGET, "manage budgets", ["budgeting"]),
        skill(SQL, "SQL"),
        skill(LEAD_1, "lead"),
        skill(LEAD_2, "lead"),
        skill(DOCKER, "Docker"),
        skill(SQL_ONET, "SQL"),
    ]
    meta = {
        "format_version": 1,
        "normalise_version": NORMALISE_VERSION,
        "adapted": True,
        "sources": {"esco": {"version": "9.9"}, "onet": {"version": "8.8"}},
        "counts": {"skills": len(skills)},
    }
    data = tmp_path / "skills.json"
    data.write_text(json.dumps({"meta": meta, "skills": skills}), encoding="utf-8")
    aliases = tmp_path / "aliases.yaml"
    aliases.write_text('version: 1\naliases:\n  "k8s": "Docker"\n', encoding="utf-8")
    return load_taxonomy(data, aliases)


@pytest.fixture
def taxonomy(tmp_path):
    return make_taxonomy(tmp_path)


def case_dict(case_id="skm-001", **over):
    case = {
        "id": case_id,
        "family": "finance",
        "track": "non_technical",
        "phrase": "budgeting",
        "shape": "concept",
        "accept": [{"label": "manage budgets", "src": "esco"}],
        "tags": ["clear"],
        "split": "dev",
        "source": "hand-written",
        "added": "2026-12-20",
    }
    case.update(over)
    return case


def no_match(case_id="skm-002", phrase="origami"):
    return case_dict(case_id, phrase=phrase, accept=[], tags=["clear", "no-match"])


def write_cases(path: Path, rows) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def case(case_id="skm-001", **over) -> PhraseCase:
    return PhraseCase.model_validate(case_dict(case_id, **over))


# ── one case ─────────────────────────────────────────────────


def test_a_valid_case_loads():
    c = case()
    assert c.accept[0].label == "manage budgets"
    assert c.accept[0].src == "esco"


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"id": "skm-1"}, "id must look like"),
        ({"phrase": "   "}, "phrase is empty"),
        ({"split": "train"}, "split must be one of"),
        ({"source": "guess"}, "source must be one of"),
        ({"tags": ["clear", "messy"]}, "unknown tag"),
        ({"tags": ["clear", "clear"]}, "repeated"),
        ({"tags": []}, "exactly one of clear and borderline"),
        ({"tags": ["clear", "borderline"], "note": "x" * 30}, "exactly one of"),
        ({"tags": ["clear", "no-match"]}, "no-match tag goes with an empty"),
        ({"accept": [], "tags": ["clear"]}, "no-match tag goes with an empty"),
        (
            {"accept": [{"label": "a", "src": "esco"}] * 2},
            "same skill twice",
        ),
        ({"tags": ["borderline"]}, "needs a note"),
        ({"tags": ["borderline"], "note": "too short"}, "needs a note"),
        ({"shape": "gadget"}, "shape"),
        ({"track": "other"}, "track"),
        ({"extra": 1}, "extra"),
    ],
)
def test_a_bad_case_is_refused(over, message):
    with pytest.raises(ValueError, match=message):
        case(**over)


def test_a_borderline_case_with_a_note_is_fine():
    c = case(tags=["borderline"], note="Closest concept, not an exact match.")
    assert "borderline" in c.tags


# ── reading the file ─────────────────────────────────────────


def test_read_cases_skips_blank_lines(tmp_path):
    path = tmp_path / "mapping.v1.jsonl"
    path.write_text(
        json.dumps(case_dict()) + "\n\n  \n" + json.dumps(no_match()) + "\n",
        encoding="utf-8",
    )
    assert [c.id for c in read_cases(path)] == ["skm-001", "skm-002"]


def test_read_cases_lists_every_problem_with_its_line(tmp_path):
    path = tmp_path / "mapping.v1.jsonl"
    path.write_text(
        "\n".join(
            [
                json.dumps(case_dict()),
                "{not json",
                json.dumps(case_dict("skm-003", split="train")),
                json.dumps({"id": "skm-004"}),
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(DatasetError) as caught:
        read_cases(path)
    text = "\n".join(caught.value.problems)
    assert "line 2: not valid JSON" in text
    assert "line 3" in text and "split must be one of" in text
    assert "line 4" in text and "family: Field required" in text
    assert "line 1" not in text


def test_read_cases_names_a_missing_file(tmp_path):
    with pytest.raises(DatasetError, match="cannot read"):
        read_cases(tmp_path / "nope.jsonl")


# ── checks that need the whole set or the taxonomy ───────────


def test_check_passes_for_a_good_set(taxonomy):
    cases = [case(), PhraseCase.model_validate(no_match())]
    assert check_cases(cases, taxonomy, TRACKS) == []


def test_check_finds_each_kind_of_mistake(taxonomy):
    cases = [
        case("skm-001"),
        case("skm-001", phrase="other phrase"),  # id used twice
        case("skm-003", family="astrology"),
        case("skm-004", family="software-engineering", phrase="x"),  # wrong track
        case("skm-005", phrase="  BUDGETING "),  # same phrase as skm-001
        case(
            "skm-006",
            phrase="y",
            accept=[{"label": "Nonexistent", "src": "esco"}],
        ),
        case(
            "skm-007",
            phrase="z",
            accept=[
                {"label": "Docker", "src": "esco"}
            ],  # label exists, source does not
        ),
    ]
    text = "\n".join(check_cases(cases, taxonomy, TRACKS))
    assert "skm-001: id used 2 times" in text
    assert "skm-003: unknown family 'astrology'" in text
    assert "skm-004: track 'non_technical' does not match family" in text
    assert "skm-005: phrase '  BUDGETING ' repeats skm-001" in text
    assert "skm-006: accepted skill 'Nonexistent' (esco) is not in the taxonomy" in text
    assert "skm-007: accepted skill 'Docker' (esco) is not in the taxonomy" in text


def test_load_cases_raises_with_all_the_problems(tmp_path, taxonomy):
    path = write_cases(
        tmp_path / "mapping.v1.jsonl",
        [
            case_dict(family="astrology"),
            case_dict("skm-002", phrase="x", family="astrology"),
        ],
    )
    with pytest.raises(DatasetError) as caught:
        load_cases(path, taxonomy, TRACKS)
    assert len(caught.value.problems) == 2


# ── scoring one case ─────────────────────────────────────────


@pytest.mark.parametrize(
    ("phrase", "accept", "verdict", "how"),
    [
        ("budgeting", [("manage budgets", "esco")], HIT, "alternative_label"),
        ("manage budgets", [("manage budgets", "esco")], HIT, "preferred_label"),
        ("k8s", [("Docker", "onet")], HIT, "alias"),
        ("budgeting", [("SQL", "esco")], WRONG, "alternative_label"),
        ("budgeting", [], FALSE_HIT, "alternative_label"),
        ("origami", [("SQL", "esco")], MISSED, "unknown"),
        ("origami", [], ABSTAIN, "unknown"),
        ("", [("SQL", "esco")], MISSED, "empty"),
        # two skills share the label "lead": no answer, so it is a miss
        ("lead", [("manage budgets", "esco")], MISSED, "ambiguous"),
        ("lead", [], ABSTAIN, "ambiguous"),
    ],
)
def test_each_verdict(taxonomy, phrase, accept, verdict, how):
    c = case(
        phrase=phrase or "x",
        accept=[{"label": label, "src": src} for label, src in accept],
        tags=["clear"] if accept else ["clear", "no-match"],
    )
    scored = score_case(c, taxonomy.resolve(phrase))
    assert (scored.verdict, scored.how) == (verdict, how)
    assert scored.ok is (verdict in (HIT, ABSTAIN))


def test_the_same_label_from_the_other_source_is_wrong(taxonomy):
    """'Docker' is only in O*NET here. A case that accepts the ESCO 'Docker' is not met."""
    c = case(phrase="Docker", accept=[{"label": "Docker", "src": "esco"}])
    scored = score_case(c, taxonomy.resolve("Docker"))
    assert (scored.verdict, scored.got_src) == (WRONG, "onet")


def test_a_label_shared_by_two_skills_gives_no_answer_so_it_is_a_miss(taxonomy):
    """'SQL' exists in ESCO and in O*NET here, so the mapper cannot choose."""
    c = case(phrase="SQL", accept=[{"label": "SQL", "src": "onet"}])
    scored = score_case(c, taxonomy.resolve("SQL"))
    assert (scored.verdict, scored.how) == (MISSED, "ambiguous")


def test_a_scored_case_remembers_what_it_got(taxonomy):
    scored = score_case(case(), taxonomy.resolve("budgeting"))
    assert (scored.got, scored.got_src) == ("manage budgets", "esco")
    missing = score_case(case(), taxonomy.resolve("origami"))
    assert (missing.got, missing.got_src) == (None, None)


def test_aliases_can_be_switched_off(taxonomy):
    c = case(phrase="k8s", accept=[{"label": "Docker", "src": "onet"}])
    assert run_cases([c], taxonomy)[0].verdict == HIT
    assert run_cases([c], taxonomy, use_aliases=False)[0].verdict == MISSED


# ── summaries ────────────────────────────────────────────────


def scored_set(taxonomy):
    cases = [
        case("skm-001"),  # hit
        case(
            "skm-002", phrase="k8s", accept=[{"label": "Docker", "src": "onet"}]
        ),  # hit
        case("skm-003", phrase="origami"),  # missed
        case("skm-004", phrase="lead"),  # missed, ambiguous
        case(
            "skm-005", phrase="budgeting ", accept=[{"label": "SQL", "src": "esco"}]
        ),  # wrong
        no_match_case("skm-006", "juggling"),  # abstain
        no_match_case("skm-007", "k8s"),  # false hit
    ]
    return cases, run_cases(cases, taxonomy)


def no_match_case(case_id, phrase):
    return PhraseCase.model_validate(no_match(case_id, phrase))


def test_summary_counts_and_rates(taxonomy):
    _, scores = scored_set(taxonomy)
    s = summarise(scores)
    assert s.cases == 7
    assert (s.answerable, s.unanswerable) == (5, 2)
    assert s.counts[HIT] == 2 and s.counts[WRONG] == 1 and s.counts[MISSED] == 2
    assert s.counts[FALSE_HIT] == 1 and s.counts[ABSTAIN] == 1
    assert s.counts["ambiguous"] == 1
    assert s.counts["hit_by_alias"] == 1 and s.counts["hit_by_alternative_label"] == 1
    assert s.recall == pytest.approx(2 / 5)
    assert s.precision == pytest.approx(2 / 4)  # answered: 2 hits, 1 wrong, 1 false hit
    assert s.false_hit_rate == pytest.approx(1 / 2)
    assert s.coverage == pytest.approx(4 / 7)
    assert s.accuracy == pytest.approx(3 / 7)


def test_a_group_with_nothing_to_divide_by_has_no_rate(taxonomy):
    only_no_match = run_cases([no_match_case("skm-006", "juggling")], taxonomy)
    s = summarise(only_no_match)
    assert s.recall is None and s.precision is None
    assert s.false_hit_rate == 0.0 and s.accuracy == 1.0
    assert summarise([]).accuracy is None


def test_as_dict_is_what_a_saved_run_compares(taxonomy):
    _, scores = scored_set(taxonomy)
    data = summarise(scores).as_dict()
    assert {"recall", "precision", "false_hit_rate", "coverage", "accuracy"} <= set(
        data
    )
    assert isinstance(data["counts"], dict)  # compare skips nested counts
    json.dumps(data)


def test_report_has_a_group_for_every_cut(taxonomy):
    cases, scores = scored_set(taxonomy)
    report = report_skills(scores)
    assert {
        "all",
        "split=dev",
        "family=finance",
        "track=non_technical",
        "shape=concept",
    } <= set(report)
    assert {"tag=clear", "tag=no-match"} <= set(report)
    assert report["all"].cases == len(cases)
    assert report["tag=no-match"].cases == 2
    assert "split=test" not in report  # no case is in the test split here


# ── choosing cases ───────────────────────────────────────────


def test_select_combines_its_filters():
    cases = [
        case("skm-001", split="dev"),
        case("skm-002", phrase="b", split="test"),
        case("skm-003", phrase="c", family="general", track="general"),
        PhraseCase.model_validate(no_match("skm-004", "d")),
    ]
    assert [c.id for c in select(cases, split="test")] == ["skm-002"]
    assert [c.id for c in select(cases, families=["general"])] == ["skm-003"]
    assert [c.id for c in select(cases, tags=["no-match"])] == ["skm-004"]
    assert [c.id for c in select(cases, tags=["clear", "no-match"])] == ["skm-004"]
    assert [c.id for c in select(cases, ids=["skm-001", "skm-003"])] == [
        "skm-001",
        "skm-003",
    ]
    assert len(select(cases)) == 4


# ── finding the file ─────────────────────────────────────────


def test_dataset_path_picks_the_highest_version(tmp_path):
    folder = tmp_path / "skills"
    for name in (
        "mapping.v1.jsonl",
        "mapping.v2.jsonl",
        "mapping.v10.jsonl",
        "other.v3.jsonl",
    ):
        write_cases(folder / name, [case_dict()])
    assert dataset_path(directory=tmp_path).name == "mapping.v10.jsonl"
    assert dataset_path(2, tmp_path).name == "mapping.v2.jsonl"


def test_dataset_path_says_what_is_missing(tmp_path):
    with pytest.raises(DatasetError, match="no mapping"):
        dataset_path(directory=tmp_path)
    write_cases(tmp_path / "skills" / "mapping.v1.jsonl", [case_dict()])
    with pytest.raises(DatasetError, match="no version 3. Have: v1"):
        dataset_path(3, tmp_path)


# ── the command ──────────────────────────────────────────────


@pytest.fixture
def workspace(tmp_path, taxonomy):
    rows = [
        case_dict(
            "skm-001",
            family="software-engineering",
            track="technical",
            phrase="k8s",
            accept=[{"label": "Docker", "src": "onet"}],
        ),
        case_dict("skm-002", phrase="budgeting", split="test"),
        case_dict("skm-003", phrase="origami"),  # a miss
        no_match("skm-004", "juggling"),
    ]
    write_cases(tmp_path / "datasets" / "skills" / "mapping.v1.jsonl", rows)
    return tmp_path


def run_main(workspace, taxonomy, *args):
    return main(
        list(args),
        taxonomy_factory=lambda: taxonomy,
        now=lambda: NOW,
        results_dir=workspace / "results",
        datasets_dir=workspace / "datasets",
    )


def test_main_prints_the_report_and_the_misses(workspace, taxonomy, capsys):
    assert run_main(workspace, taxonomy) == 0
    out = capsys.readouterr().out
    assert "mapping.v1.jsonl, 4 of 4 cases" in out
    assert "ESCO 9.9 + O*NET 8.8, 6 skills, 1 aliases" in out
    assert "By role family" in out and "software-engineering" in out
    assert "1 case(s) did not pass" in out
    assert (
        "skm-003 [finance] 'origami': missed. Got: unknown. Wanted: manage budgets (esco)"
        in out
    )


def test_main_says_when_everything_passed(workspace, taxonomy, capsys):
    assert run_main(workspace, taxonomy, "--case", "skm-001", "--case", "skm-004") == 0
    assert "Every case passed." in capsys.readouterr().out


def test_main_filters(workspace, taxonomy, capsys):
    run_main(workspace, taxonomy, "--split", "test", "--verbose")
    out = capsys.readouterr().out
    assert "1 of 4 cases" in out
    assert "ok   skm-002" in out and "skm-003" not in out
    run_main(workspace, taxonomy, "--family", "software-engineering")
    assert "1 of 4 cases" in capsys.readouterr().out
    run_main(workspace, taxonomy, "--tag", "no-match")
    assert "1 of 4 cases" in capsys.readouterr().out


def test_verbose_marks_each_case_ok_or_fail(workspace, taxonomy, capsys):
    run_main(workspace, taxonomy, "--verbose")
    out = capsys.readouterr().out
    assert "ok   skm-001" in out
    assert "FAIL skm-003" in out


def test_main_can_ignore_the_aliases(workspace, taxonomy, capsys):
    run_main(workspace, taxonomy, "--no-aliases", "--case", "skm-001")
    out = capsys.readouterr().out
    assert "0 aliases" in out and "skm-001 [software-engineering] 'k8s': missed" in out


def test_main_check_only_validates(workspace, taxonomy, capsys):
    assert run_main(workspace, taxonomy, "--check") == 0
    assert "mapping.v1.jsonl: 4 cases, no problems." in capsys.readouterr().out


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--case", "skm-999"], "No such case: skm-999"),
        (["--family", "astrology"], "No such family: astrology"),
        (["--split", "test", "--tag", "no-match"], "No case matches"),
        (["--compare", "nothing.json"], "no such file"),
    ],
)
def test_main_refuses_a_bad_option(workspace, taxonomy, capsys, args, message):
    assert run_main(workspace, taxonomy, *args) == 1
    assert message in capsys.readouterr().err


def test_main_stops_on_a_bad_dataset(workspace, taxonomy, capsys):
    path = workspace / "datasets" / "skills" / "mapping.v1.jsonl"
    path.write_text(json.dumps(case_dict(family="astrology")) + "\n", encoding="utf-8")
    assert run_main(workspace, taxonomy) == 1
    err = capsys.readouterr().err
    assert "The dataset has problems:" in err and "unknown family 'astrology'" in err


def test_main_says_when_the_taxonomy_cannot_load(workspace, capsys):
    def broken():
        raise RuntimeError("extract is stale")

    code = main([], taxonomy_factory=broken, datasets_dir=workspace / "datasets")
    assert code == 2
    assert (
        "Cannot load the skills taxonomy: extract is stale" in capsys.readouterr().err
    )


def test_main_uses_a_file_given_with_file(workspace, taxonomy, tmp_path, capsys):
    other = write_cases(tmp_path / "mine.v7.jsonl", [case_dict()])
    assert run_main(workspace, taxonomy, "--file", str(other)) == 0
    assert "mine.v7.jsonl, 1 of 1 cases" in capsys.readouterr().out


def test_main_saves_a_run_and_compares_it_with_the_baseline(
    workspace, taxonomy, capsys
):
    assert run_main(workspace, taxonomy, "--save") == 0
    saved = workspace / "results" / "skills_v1_20261220T090000Z.json"
    assert saved.is_file()
    record = load_record(saved)
    assert record["area"] == "skills" and record["version"] == 1
    assert record["settings"]["aliases"] == 1
    assert record["report"]["all"]["counts"]["missed"] == 1
    assert [c["ok"] for c in record["cases"]] == [True, True, False, True]
    capsys.readouterr()

    # the same run compared with itself: nothing moved
    assert run_main(workspace, taxonomy, "--compare", str(saved)) == 0
    assert "No metric moved." in capsys.readouterr().out

    # without aliases the first case is lost, and the comparison names it
    assert run_main(workspace, taxonomy, "--no-aliases", "--compare", str(saved)) == 0
    out = capsys.readouterr().out
    assert "Settings that differ: aliases 1 -> 0" in out
    assert "Started failing: skm-001" in out


def test_main_refuses_a_run_of_another_area(workspace, taxonomy, tmp_path, capsys):
    other = tmp_path / "voice.json"
    other.write_text(
        json.dumps({"area": "voice", "report": {}, "cases": []}), encoding="utf-8"
    )
    assert run_main(workspace, taxonomy, "--compare", str(other)) == 1
    assert "is a voice run, not skills" in capsys.readouterr().err


# ── the shipped dataset, against the real extract ────────────


@pytest.fixture(scope="module")
def real_taxonomy():
    return get_taxonomy()


@pytest.fixture(scope="module")
def shipped(real_taxonomy):
    return load_cases(dataset_path(1), real_taxonomy)


def test_shipped_set_is_valid_against_the_registry_and_the_extract(shipped):
    assert (
        len(shipped) == 156
    )  # load_cases already checked every label, family and track


def test_shipped_set_covers_every_family_and_general(shipped):
    from app.registry import list_families

    wanted = {f.id for f in list_families()} | {"general"}
    per_family = {f: [c for c in shipped if c.family == f] for f in wanted}
    assert {f for f, cs in per_family.items() if not cs} == set()
    assert {len(cs) for cs in per_family.values()} == {12}
    for family, cs in per_family.items():
        assert {c.split for c in cs} == {"dev", "test"}, family


def test_shipped_set_has_a_balanced_split_and_some_no_match_cases(shipped):
    test_share = sum(1 for c in shipped if c.split == "test") / len(shipped)
    assert 0.2 <= test_share <= 0.35
    no_match_count = sum(1 for c in shipped if "no-match" in c.tags)
    assert 0.15 <= no_match_count / len(shipped) <= 0.35
    assert {c.shape for c in shipped} == {"named", "concept", "soft"}


def test_shipped_set_does_not_edit_a_case_in_place(shipped):
    """A frozen version is never edited. These ids, phrases and splits must not change."""
    by_id = {c.id: c for c in shipped}
    assert [c.id for c in shipped] == [f"skm-{n:03d}" for n in range(1, 157)]
    assert (by_id["skm-001"].phrase, by_id["skm-001"].split) == ("Python", "dev")
    assert (by_id["skm-004"].phrase, by_id["skm-004"].split) == (
        "Docker containers",
        "test",
    )
    assert (by_id["skm-156"].phrase, by_id["skm-156"].split) == ("organisation", "test")


def test_shipped_baseline_is_a_run_of_this_dataset(shipped):
    path = dataset_path(1).with_name("mapping.v1.baseline.json")
    record = load_record(path)
    assert record["area"] == "skills" and record["dataset"] == "mapping.v1.jsonl"
    assert {c["id"] for c in record["cases"]} == {c.id for c in shipped}
    assert record["report"]["all"]["cases"] == len(shipped)


def test_the_real_mapper_never_answers_when_no_match_is_right(real_taxonomy, shipped):
    """A wrong answer is worse than no answer, so this is the one hard floor.

    It is not a quality target: recall can move freely. If this fails, the mapper
    started answering for phrases that have no skill, and the interview would be
    built on a skill the person never had. Read the failing cases before anything else.
    """
    scores = run_cases([c for c in shipped if "no-match" in c.tags], real_taxonomy)
    answered = [s.id for s in scores if s.verdict == FALSE_HIT]
    assert answered == []
