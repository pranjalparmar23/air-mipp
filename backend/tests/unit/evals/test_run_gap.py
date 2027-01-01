"""Tests for the skill-gap suite of evals.run: the fake agent, the six evaluators, the suite,
the real agent's call and the command line. No model and no network: the agent is faked
everywhere, and the real one is only checked for how it is built and called."""

import asyncio
import sys
import types
from typing import Any

import pytest

from evals import run as rn
from evals.cases import DatasetError, GapCase, load_dataset
from evals.harness import HarnessError, StopRun
from evals.run import (
    REGISTRY,
    SKILL_GAP_SECONDS,
    Entry,
    build_gap_analyze,
    fake_gap_analysis,
    gap_exact_evaluator,
    gap_licence_evaluator,
    gap_matching_evaluator,
    gap_missing_evaluator,
    gap_partition_evaluator,
    gap_priority_evaluator,
    main,
    skill_gap_suite,
)
from tests.unit.evals._builders import gap_dict

LICENCE = "Forklift licence"


def case_of(
    case_id: str = "gap-001",
    *,
    skills: tuple[str, ...] | None = None,
    jd: tuple[str, ...] | None = None,
    certs: tuple[str, ...] = (),
    matching: list[str] | None = None,
    missing: list[str] | None = None,
    licences: list[str] | None = None,
    tags: tuple[str, ...] = ("technical", "clear"),
) -> GapCase:
    """A gap case. With no arguments: the candidate has Python and Docker, the JD asks for
    Python, Docker and Kafka, and Kafka is missing."""
    expected = {
        "matching": ["Python", "Docker"] if matching is None else matching,
        "missing": ["Kafka"] if missing is None else missing,
        "licences": licences or [],
    }
    row = gap_dict(
        case_id,
        skills=skills,
        jd_skills=jd,
        certifications=certs,
        expected=expected,
        tags=tags,
    )
    return GapCase.model_validate(row)


def licence_case() -> GapCase:
    """The candidate lacks a licence that the JD asks for, and Kafka too."""
    return case_of(
        skills=("Python",),
        jd=("Python", LICENCE, "Kafka"),
        matching=["Python"],
        missing=[LICENCE, "Kafka"],
        licences=[LICENCE],
        tags=("technical", "licence"),
    )


def good(case: GapCase | None = None) -> dict[str, Any]:
    """What a perfect agent returns for the default case."""
    return fake_gap_analysis(case or case_of())


FAILED_CALL = {"_parse_error": True, "_error_reason": "connection error"}
UNREADABLE = {
    "matching_skills": [],
    "missing_skills": [],
    "gap_percentage": 0.0,
    "priority_missing": [],
    "notes": "Analysis unavailable — please try again",
    "_parse_error": True,
}

# ── the fake agent ───────────────────────────────────────────


def test_a_fake_agent_returns_the_split_the_labels_say():
    answer = good()
    assert answer["matching_skills"] == ["Python", "Docker"]
    assert answer["missing_skills"] == ["Kafka"]
    assert answer["priority_missing"] == ["Kafka"]
    assert answer["gap_percentage"] == pytest.approx(33.3)
    assert isinstance(answer["notes"], str) and answer["notes"]
    assert not answer.get("_parse_error")


def test_a_fake_agent_does_not_share_its_lists_with_the_case():
    case = case_of()
    answer = good(case)
    answer["matching_skills"].append("Rust")
    answer["missing_skills"].append("Rust")
    assert case.expected.matching == ["Python", "Docker"]
    assert case.expected.missing == ["Kafka"]


def test_a_fake_agent_names_at_most_five_priority_skills():
    names = tuple(f"Skill {n}" for n in range(8))
    case = case_of(
        skills=("Own",),
        jd=names,
        matching=[],
        missing=list(names),
        tags=("technical", "none-match"),
    )
    assert good(case)["priority_missing"] == list(names[:5])


def test_a_fake_agent_treats_a_missing_licence_as_a_requirement_to_confirm():
    notes = good(licence_case())["notes"]
    assert "requirement" in notes and "confirm" in notes
    assert "week" not in notes


def test_a_fake_agent_gives_a_plain_note_when_no_licence_is_missing():
    assert "licence" not in good()["notes"]


def test_a_fake_agent_is_perfect_on_every_case_of_the_real_dataset():
    cases = load_dataset("gap")
    assert len(cases) == 30
    for case in cases:
        answer = fake_gap_analysis(case)
        assert gap_partition_evaluator(case, answer).passed is True, case.id
        assert gap_priority_evaluator(case, answer).passed is True, case.id
        assert gap_exact_evaluator(case, answer).passed is True, case.id
        licence = gap_licence_evaluator(case, answer)
        assert licence.passed in (True, None), case.id
        for evaluator in (gap_matching_evaluator, gap_missing_evaluator):
            assert evaluator(case, answer).value in (1.0, None), case.id


def test_the_fake_agent_gets_a_licence_verdict_only_where_a_licence_is_missing():
    verdicts = {
        case.id: gap_licence_evaluator(case, fake_gap_analysis(case)).passed
        for case in load_dataset("gap")
    }
    assert [i for i, v in verdicts.items() if v is True] == ["gap-020", "gap-027"]
    assert all(v in (True, None) for v in verdicts.values())


# ── the evaluators ───────────────────────────────────────────


def test_partition_passes_a_split_of_the_jd_skills():
    result = gap_partition_evaluator(case_of(), good())
    assert result.passed is True
    assert result.note == "a split of the JD's skills"


def test_partition_fails_a_jd_skill_that_was_left_out():
    answer = {**good(), "missing_skills": [], "priority_missing": []}
    result = gap_partition_evaluator(case_of(), answer)
    assert result.passed is False and result.note == "left out: Kafka"


def test_partition_fails_a_skill_that_is_in_both_lists():
    answer = {**good(), "matching_skills": ["Python", "Docker", "Kafka"]}
    result = gap_partition_evaluator(case_of(), answer)
    assert result.passed is False and result.note == "in both lists: Kafka"


def test_partition_fails_a_skill_that_the_jd_does_not_name():
    answer = {**good(), "matching_skills": ["Python", "Docker", "Rust"]}
    result = gap_partition_evaluator(case_of(), answer)
    assert result.passed is False and result.note == "not a skill of the JD: Rust"


def test_partition_fails_a_skill_named_twice():
    answer = {**good(), "matching_skills": ["Python", "Docker", "Docker"]}
    result = gap_partition_evaluator(case_of(), answer)
    assert result.passed is False and result.note == "named twice: Docker"


def test_partition_wants_the_spelling_of_the_jd_not_the_candidates():
    case = case_of(
        skills=("K8s", "Python"),
        jd=("Kubernetes", "Python"),
        matching=["Kubernetes", "Python"],
        missing=[],
        tags=("technical", "synonym", "all-match"),
    )
    answer = {**good(case), "matching_skills": ["K8s", "Python"]}
    result = gap_partition_evaluator(case, answer)
    assert result.passed is False
    assert result.note == "not a skill of the JD: K8s; left out: Kubernetes"


def test_partition_does_not_mind_case_or_order():
    answer = {**good(), "matching_skills": ["docker", "PYTHON"]}
    assert gap_partition_evaluator(case_of(), answer).passed is True


def test_partition_fails_an_answer_that_could_not_be_read():
    result = gap_partition_evaluator(case_of(), UNREADABLE)
    assert result.passed is False
    assert result.note == "the answer could not be read"


def test_partition_and_priority_valid_are_the_hard_rules():
    hard = [e.name for e in skill_gap_suite(live=False).evaluators if e.hard]
    assert hard == ["partition", "priority_valid"]


def test_priority_passes_missing_skills_only():
    result = gap_priority_evaluator(case_of(), good())
    assert result.passed is True and result.note == "valid"


def test_priority_fails_a_skill_that_is_not_missing():
    answer = {**good(), "priority_missing": ["Kafka", "Python"]}
    result = gap_priority_evaluator(case_of(), answer)
    assert result.passed is False
    assert result.note == "priority skill that is not missing: Python"


def test_priority_fails_a_skill_named_twice():
    answer = {**good(), "priority_missing": ["Kafka", "Kafka"]}
    result = gap_priority_evaluator(case_of(), answer)
    assert result.note == "priority skill named twice: Kafka"


def test_priority_fails_more_than_five_skills():
    names = tuple(f"Skill {n}" for n in range(7))
    case = case_of(
        skills=("Own",),
        jd=names,
        matching=[],
        missing=list(names),
        tags=("technical", "none-match"),
    )
    answer = {**good(case), "priority_missing": list(names[:6])}
    result = gap_priority_evaluator(case, answer)
    assert result.passed is False
    assert result.note == "6 priority skills, at most 5"


def test_priority_names_every_problem_at_once():
    answer = {**good(), "priority_missing": ["Kafka", "Kafka", "Python"]}
    result = gap_priority_evaluator(case_of(), answer)
    assert result.note == (
        "priority skill named twice: Kafka; priority skill that is not missing: Python"
    )


def test_priority_passes_no_priority_skills_and_fails_an_unreadable_answer():
    assert gap_priority_evaluator(case_of(), {**good(), "priority_missing": []}).passed
    result = gap_priority_evaluator(case_of(), UNREADABLE)
    assert result.passed is False
    assert result.note == "the answer could not be read"


def test_matching_is_the_f1_of_the_matching_skills():
    result = gap_matching_evaluator(case_of(), good())
    assert result.value == 1.0
    assert result.note == "recall 1.00, precision 1.00"


def test_a_missed_matching_skill_lowers_recall():
    answer = {**good(), "matching_skills": ["Python"], "missing_skills": ["Kafka"]}
    result = gap_matching_evaluator(case_of(), answer)
    assert result.note == "recall 0.50, precision 1.00"
    assert result.value == pytest.approx(2 / 3)


def test_a_gap_hidden_is_named_in_the_matching_note():
    answer = {
        **good(),
        "matching_skills": ["Python", "Docker", "Kafka"],
        "missing_skills": [],
        "priority_missing": [],
    }
    result = gap_matching_evaluator(case_of(), answer)
    assert result.note == "recall 1.00, precision 0.67; a gap hidden: Kafka"
    assert result.value == pytest.approx(0.8)


def test_a_skill_they_have_called_missing_is_named_in_the_missing_note():
    answer = {
        **good(),
        "matching_skills": ["Python"],
        "missing_skills": ["Kafka", "Docker"],
    }
    result = gap_missing_evaluator(case_of(), answer)
    assert result.note == (
        "recall 1.00, precision 0.50; a skill they have called missing: Docker"
    )
    assert result.value == pytest.approx(2 / 3)


def test_a_skill_is_named_through_case_and_spelling_of_the_label():
    answer = {**good(), "missing_skills": ["kafka", "DOCKER"]}
    note = gap_missing_evaluator(case_of(), answer).note
    assert note.endswith("a skill they have called missing: DOCKER")


def test_a_list_has_no_value_when_nothing_is_labelled_and_nothing_came_back():
    all_match = case_of(
        skills=("Python", "Docker", "Kafka"),
        matching=["Python", "Docker", "Kafka"],
        missing=[],
        tags=("technical", "all-match"),
    )
    result = gap_missing_evaluator(all_match, good(all_match))
    assert result.value is None and result.passed is None and result.note == ""
    none_match = case_of(
        skills=("Go",),
        matching=[],
        missing=["Python", "Docker", "Kafka"],
        tags=("technical", "none-match"),
    )
    assert gap_matching_evaluator(none_match, good(none_match)).value is None


def test_a_skill_called_missing_when_nothing_is_missing_is_a_wrong_item():
    all_match = case_of(
        skills=("Python", "Docker", "Kafka"),
        matching=["Python", "Docker", "Kafka"],
        missing=[],
        tags=("technical", "all-match"),
    )
    answer = {**good(all_match), "missing_skills": ["Kafka"]}
    result = gap_missing_evaluator(all_match, answer)
    assert result.value == 0.0
    assert result.note.startswith("recall 1.00, precision 0.00")


def test_an_unreadable_answer_scores_zero_where_something_was_labelled():
    assert gap_matching_evaluator(case_of(), UNREADABLE).value == 0.0
    assert gap_missing_evaluator(case_of(), UNREADABLE).value == 0.0


def test_an_entry_that_is_not_text_is_ignored_and_does_not_break_the_note():
    answer = {**good(), "matching_skills": ["Python", "Docker", 5, None, ["x"]]}
    result = gap_matching_evaluator(case_of(), answer)
    assert result.value == 1.0 and result.note == "recall 1.00, precision 1.00"
    answer = {**good(), "missing_skills": ["Kafka", 7, "Docker"]}
    assert gap_missing_evaluator(case_of(), answer).note.endswith(
        "a skill they have called missing: Docker"
    )


def test_the_lists_of_an_answer_that_is_not_a_dict_are_empty():
    assert gap_matching_evaluator(case_of(), ["x"]).value == 0.0
    assert gap_missing_evaluator(case_of(), None).value == 0.0


def test_exact_passes_the_labelled_split_in_any_order():
    result = gap_exact_evaluator(case_of(), good())
    assert result.passed is True and result.note == "the labelled split"
    shuffled = {**good(), "matching_skills": ["docker", "Python"]}
    assert gap_exact_evaluator(case_of(), shuffled).passed is True


def test_exact_fails_a_skill_in_the_other_list():
    answer = {
        **good(),
        "matching_skills": ["Python", "Docker", "Kafka"],
        "missing_skills": [],
        "priority_missing": [],
    }
    result = gap_exact_evaluator(case_of(), answer)
    assert result.passed is False
    assert result.note == "differs from the labelled split"


def test_exact_fails_an_unreadable_answer():
    assert gap_exact_evaluator(case_of(), UNREADABLE).passed is False


def test_a_licence_note_has_no_verdict_when_no_licence_is_missing():
    result = gap_licence_evaluator(case_of(), good())
    assert result.passed is None and result.value is None and result.note == ""


def test_a_licence_note_has_no_verdict_when_the_licence_is_matching():
    case = case_of(
        skills=("Python", LICENCE),
        jd=("Python", LICENCE, "Kafka"),
        matching=["Python", LICENCE],
        missing=["Kafka"],
        licences=[LICENCE],
        tags=("technical", "licence"),
    )
    assert gap_licence_evaluator(case, good(case)).passed is None


def test_a_missing_licence_is_a_requirement_to_confirm():
    result = gap_licence_evaluator(licence_case(), good(licence_case()))
    assert result.passed is True
    assert result.note == "a requirement to confirm, no time to learn it"


@pytest.mark.parametrize(
    "notes",
    [
        "Learn the forklift skill.",
        "Confirm the licence: it takes 3 weeks.",
        None,
        "",
    ],
)
def test_a_note_without_a_requirement_or_with_a_time_fails(notes):
    answer = {**good(licence_case()), "notes": notes}
    result = gap_licence_evaluator(licence_case(), answer)
    assert result.passed is False
    assert result.note == "no requirement word in the notes, or a time to learn it"


# ── the suite ────────────────────────────────────────────────


def test_the_suite_has_six_evaluators_and_calls_the_model_once_a_case():
    suite = skill_gap_suite(live=False)
    assert suite.name == "skill_gap"
    assert [e.name for e in suite.evaluators] == [
        "partition",
        "priority_valid",
        "matching",
        "missing",
        "exact",
        "licence_note",
    ]
    assert suite.model_calls_per_case == 1 and suite.calls_model
    assert suite.gap_seconds == SKILL_GAP_SECONDS == 30.0
    assert suite.smoke_cases == 5


def test_a_fake_suite_calls_no_model_and_waits_for_nothing():
    suite = skill_gap_suite(fake=True)
    assert suite.model_calls_per_case == 0 and not suite.calls_model
    assert suite.gap_seconds == 0.0


def test_the_suite_loads_the_dataset_of_the_version_asked_for():
    assert len(skill_gap_suite(version=1, live=False).cases()) == 30
    with pytest.raises(DatasetError, match="no v99"):
        skill_gap_suite(version=99, live=False).cases()


def test_a_suite_built_for_its_plan_does_not_build_the_agent_and_cannot_run():
    calls = []
    suite = skill_gap_suite(live=False, analyze_factory=lambda: calls.append(1))
    assert calls == []
    with pytest.raises(HarnessError, match="only to read its plan"):
        suite.target(case_of())


def test_a_live_suite_builds_the_agent_once_and_reads_the_answer_through_it():
    built = []

    def factory():
        built.append(1)
        return lambda case: {"notes": "X", "_seen": case.id}

    suite = skill_gap_suite(analyze_factory=factory)
    assert built == [1]
    assert suite.target(case_of("gap-007")) == {"notes": "X", "_seen": "gap-007"}
    suite.target(case_of("gap-008"))
    assert built == [1]


def test_a_live_suite_makes_a_failed_call_an_error_and_a_rate_limit_a_stop():
    suite = skill_gap_suite(analyze_factory=lambda: lambda case: FAILED_CALL)
    with pytest.raises(RuntimeError, match="connection error"):
        suite.target(case_of())
    limited = {"_parse_error": True, "_error_reason": "Error code: 429"}
    suite = skill_gap_suite(analyze_factory=lambda: lambda case: limited)
    with pytest.raises(StopRun):
        suite.target(case_of())


def test_a_live_suite_scores_an_answer_the_agent_could_not_read():
    suite = skill_gap_suite(analyze_factory=lambda: lambda case: UNREADABLE)
    assert suite.target(case_of()) is UNREADABLE


def test_a_factory_that_fails_stops_the_build():
    def factory():
        raise RuntimeError("GROQ_API_KEY is not set")

    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        skill_gap_suite(analyze_factory=factory)


def test_a_fake_suite_does_not_touch_the_factory():
    def factory():
        raise AssertionError("must not be called")

    suite = skill_gap_suite(fake=True, analyze_factory=factory)
    assert suite.target(case_of())["missing_skills"] == ["Kafka"]


def test_the_real_agent_is_the_default(monkeypatch):
    calls = []

    def make():
        calls.append(1)
        return fake_gap_analysis

    monkeypatch.setattr(rn, "build_gap_analyze", make)
    skill_gap_suite()
    assert calls == [1]


def test_the_suite_is_registered_with_the_gap_dataset():
    assert REGISTRY["skill_gap"] == Entry("gap", skill_gap_suite)


# ── the real agent ───────────────────────────────────────────


class FakeAgent:
    """Stands in for SkillGapAgent: records how it was called."""

    created = 0
    calls: list[dict[str, Any]] = []

    def __init__(self):
        type(self).created += 1

    async def analyze(self, candidate_skills, jd_skills, **kwargs):
        type(self).calls.append(
            {
                "candidate": candidate_skills,
                "jd": jd_skills,
                "kwargs": kwargs,
                "loop": asyncio.get_running_loop(),
            }
        )
        return {"notes": "Analysed"}


@pytest.fixture
def fake_agent_module(monkeypatch):
    FakeAgent.created = 0
    FakeAgent.calls = []
    module = types.ModuleType("app.agents.candidate.skill_gap_agent")
    module.SkillGapAgent = FakeAgent  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "app.agents.candidate.skill_gap_agent", module)
    closers = []
    monkeypatch.setattr(rn.atexit, "register", closers.append)
    yield closers
    for close in closers:
        close()


def test_the_real_agent_needs_a_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "  ")
    with pytest.raises(RuntimeError, match="GROQ_API_KEY is not set"):
        build_gap_analyze()
    monkeypatch.delenv("GROQ_API_KEY")
    with pytest.raises(RuntimeError, match="GROQ_API_KEY is not set"):
        build_gap_analyze()


def test_the_real_agent_is_given_the_skills_then_the_certificates_and_no_field(
    monkeypatch, fake_agent_module
):
    monkeypatch.setenv("GROQ_API_KEY", "key")
    analyze = build_gap_analyze()
    case = case_of(certs=("CPA",), tags=("technical", "clear", "certificate"))
    assert analyze(case) == {"notes": "Analysed"}
    call = FakeAgent.calls[0]
    assert call["candidate"] == ["Python", "Docker", "Tool1", "CPA"]
    assert call["jd"] == ["Python", "Docker", "Kafka"]
    assert call["kwargs"] == {}


def test_the_real_agent_gets_its_own_copy_of_the_lists(monkeypatch, fake_agent_module):
    monkeypatch.setenv("GROQ_API_KEY", "key")
    analyze = build_gap_analyze()
    case = case_of()
    analyze(case)
    FakeAgent.calls[0]["jd"].append("Rust")
    FakeAgent.calls[0]["candidate"].append("Rust")
    assert case.input.jd_skills == ["Python", "Docker", "Kafka"]
    assert case.input.skills == ["Python", "Docker", "Tool1"]


def test_the_real_agent_is_made_once_and_keeps_one_event_loop(
    monkeypatch, fake_agent_module
):
    monkeypatch.setenv("GROQ_API_KEY", "key")
    analyze = build_gap_analyze()
    analyze(case_of("gap-001"))
    analyze(case_of("gap-002"))
    assert FakeAgent.created == 1
    first, second = (call["loop"] for call in FakeAgent.calls)
    assert first is second
    assert not first.is_closed()
    assert len(fake_agent_module) == 1  # its close is left for the end of the process
    assert fake_agent_module[0].__self__ is first


# ── the command line ─────────────────────────────────────────


def run_main(capsys, *argv, analyze=None, monkeypatch=None):
    sleeps: list[float] = []
    if analyze is not None:
        monkeypatch.setattr(rn, "build_gap_analyze", lambda: analyze)
    code = main(
        ["--suite", "skill_gap", *argv],
        sleep=sleeps.append,
        prepare_environment=lambda: None,
    )
    out, err = capsys.readouterr()
    return code, out, err, sleeps


def test_a_dry_run_says_what_a_smoke_run_costs_and_runs_nothing(capsys):
    code, out, _, sleeps = run_main(capsys, "--size", "smoke", "--dry-run")
    assert code == 0 and sleeps == []
    assert "skill_gap (smoke): 5 case(s)" in out
    assert "model calls: 5, about 2.0 minutes of pauses" in out
    assert "traces if sent to LangSmith: at least 5, at most 35" in out


def test_a_full_run_is_thirty_calls_and_about_fifteen_minutes_of_pauses(capsys):
    _, out, _, _ = run_main(capsys, "--size", "full", "--dry-run")
    assert "skill_gap (full): 30 case(s)" in out
    assert "model calls: 30, about 14.5 minutes of pauses" in out
    assert "at most 210" in out


def test_a_real_run_cannot_be_offline(capsys):
    code, _, err, _ = run_main(capsys, "--size", "offline")
    assert code == 2 and "offline" in err


def test_a_fake_run_splits_every_jd_perfectly_and_waits_for_nothing(capsys):
    code, out, _, sleeps = run_main(capsys, "--size", "offline", "--fake")
    assert code == 0 and sleeps == []
    assert "skill_gap (offline): 30 of 30 case(s) run" in out
    assert "Did not pass" not in out
    for name in ("matching", "missing"):
        first = out.split(f"\n{name}\n")[1].splitlines()[0]
        assert first.endswith("mean 1"), name
    assert "FAKE" in out


def test_a_fake_run_of_the_test_split_is_eight_cases(capsys):
    _, out, _, _ = run_main(capsys, "--size", "offline", "--fake", "--split", "test")
    assert "skill_gap (offline, split test): 8 of 8 case(s) run" in out


def test_a_real_run_is_paced_and_reads_the_environment(capsys, monkeypatch):
    code, out, _, sleeps = run_main(
        capsys,
        "--size",
        "full",
        "--split",
        "test",
        analyze=fake_gap_analysis,
        monkeypatch=monkeypatch,
    )
    assert code == 0
    assert sleeps == [30.0] * 7
    assert "FAKE" not in out


def test_an_agent_that_leaves_a_skill_out_breaks_a_hard_rule(capsys, monkeypatch):
    def analyze(case):
        answer = fake_gap_analysis(case)
        if case.id == "gap-004":
            answer["missing_skills"] = answer["missing_skills"][1:]
            answer["priority_missing"] = []
        return answer

    code, out, _, _ = run_main(
        capsys,
        "--size",
        "full",
        "--split",
        "test",
        analyze=analyze,
        monkeypatch=monkeypatch,
    )
    assert code == 1
    assert "Did not pass partition (1): gap-004" in out


def test_an_agent_that_cannot_read_its_answer_breaks_a_hard_rule(capsys, monkeypatch):
    def analyze(case):
        return UNREADABLE if case.id == "gap-010" else fake_gap_analysis(case)

    code, out, _, _ = run_main(
        capsys,
        "--size",
        "full",
        "--split",
        "test",
        analyze=analyze,
        monkeypatch=monkeypatch,
    )
    assert code == 1
    assert "Did not pass partition (1): gap-010" in out
    assert "Did not pass priority_valid (1): gap-010" in out


def test_a_priority_skill_that_is_not_missing_breaks_a_hard_rule(capsys, monkeypatch):
    def analyze(case):
        answer = fake_gap_analysis(case)
        if case.expected.matching:
            answer["priority_missing"] = [case.expected.matching[0]]
        return answer

    code, out, _, _ = run_main(
        capsys,
        "--size",
        "full",
        "--split",
        "test",
        analyze=analyze,
        monkeypatch=monkeypatch,
    )
    assert code == 1
    assert "Did not pass priority_valid" in out
    assert "Did not pass partition" not in out


def test_a_wrong_but_valid_split_is_a_finding_and_not_a_failure(capsys, monkeypatch):
    def analyze(case):
        answer = fake_gap_analysis(case)
        if answer["missing_skills"]:
            moved = answer["missing_skills"].pop(0)
            answer["matching_skills"].append(moved)
            answer["priority_missing"] = [
                s for s in answer["priority_missing"] if s != moved
            ]
        return answer

    code, out, _, _ = run_main(
        capsys,
        "--size",
        "full",
        "--split",
        "test",
        analyze=analyze,
        monkeypatch=monkeypatch,
    )
    assert code == 0
    assert "Did not pass exact (" in out
    assert "Did not pass partition" not in out


def test_a_missing_licence_noted_as_a_skill_to_learn_is_a_finding(capsys, monkeypatch):
    def analyze(case):
        answer = fake_gap_analysis(case)
        answer["notes"] = "Learn it in 3 weeks."
        return answer

    code, out, _, _ = run_main(
        capsys,
        "--size",
        "full",
        "--split",
        "test",
        analyze=analyze,
        monkeypatch=monkeypatch,
    )
    assert code == 0
    assert "Did not pass licence_note (2): gap-020, gap-027" in out
