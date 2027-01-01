"""Tests for evals.harness: choosing cases by size, the paced loop, partial runs and reports.

Nothing here touches a network or a model: the targets are scripted.
"""

import dataclasses
from dataclasses import dataclass

import pytest

from evals import harness as hs
from evals.harness import (
    LISTED,
    STOP_AFTER_FAILURES,
    CaseOutcome,
    Evaluator,
    HarnessError,
    RunReport,
    Score,
    ScriptedTarget,
    StopRun,
    Suite,
    exit_code,
    format_report,
    make_plan,
    plan_text,
    run_suite,
    select_cases,
    slices,
    smoke_slice,
    summarise,
)


@dataclass(frozen=True)
class FakeCase:
    id: str
    tags: tuple[str, ...] = ("technical",)
    split: str = "dev"


def cases_of(count: int, **kwargs) -> list[FakeCase]:
    return [FakeCase(f"ret-{n:03d}", **kwargs) for n in range(1, count + 1)]


def passes(case, output) -> Score:
    return Score(value=1.0, passed=True)


def make_suite(**kwargs) -> Suite:
    defaults = dict(
        name="retrieval",
        cases=lambda: [],
        target=lambda case: case.id,
        evaluators=(Evaluator("rule", passes, hard=True),),
    )
    defaults.update(kwargs)
    return Suite(**defaults)


def model_suite(**kwargs) -> Suite:
    return make_suite(
        name="fairness", model_calls_per_case=1, gap_seconds=2.0, **kwargs
    )


def ids(items) -> list[str]:
    return [item.id for item in items]


# ── Suite ────────────────────────────────────────────────────


def test_a_suite_has_defaults_for_an_offline_run():
    suite = make_suite()
    assert suite.model_calls_per_case == 0
    assert suite.gap_seconds == 0.0
    assert suite.smoke_cases == 5
    assert not suite.calls_model


def test_a_suite_that_makes_model_calls_calls_a_model():
    assert model_suite().calls_model


def test_a_suite_name_must_be_one_of_the_known_suites():
    with pytest.raises(HarnessError, match="suite must be one of: resume_parser"):
        make_suite(name="nope")


@pytest.mark.parametrize(
    "field, value, text",
    [
        ("model_calls_per_case", -1, "model_calls_per_case cannot be negative"),
        ("gap_seconds", -0.1, "gap_seconds cannot be negative"),
        ("smoke_cases", 0, "smoke_cases must be at least 1"),
    ],
)
def test_a_suite_refuses_a_bad_number(field, value, text):
    with pytest.raises(HarnessError, match=text):
        make_suite(**{field: value})


def test_a_suite_accepts_the_edge_values():
    suite = make_suite(model_calls_per_case=0, gap_seconds=0, smoke_cases=1)
    assert suite.smoke_cases == 1


def test_two_evaluators_cannot_share_a_name():
    with pytest.raises(HarnessError, match="no two may share one"):
        make_suite(evaluators=(Evaluator("a", passes), Evaluator("a", passes)))


def test_an_evaluator_needs_a_name():
    with pytest.raises(HarnessError, match="need names"):
        make_suite(evaluators=(Evaluator("", passes),))


def test_a_suite_may_have_no_evaluators():
    assert make_suite(evaluators=()).evaluators == ()


def test_an_evaluator_is_not_hard_unless_it_says_so():
    assert Evaluator("x", passes).hard is False


def test_a_score_has_no_verdict_by_default():
    assert Score() == Score(value=None, passed=None, note="")


def test_the_harness_error_is_a_value_error():
    assert issubclass(HarnessError, ValueError)


# ── smoke_slice ──────────────────────────────────────────────


def test_a_slice_keeps_a_case_that_brings_a_new_tag():
    cases = [
        FakeCase("ret-001", ("technical", "clear")),
        FakeCase("ret-002", ("technical", "clear")),
        FakeCase("ret-003", ("non-technical", "messy")),
        FakeCase("ret-004", ("technical", "clear")),
    ]
    assert ids(smoke_slice(cases, 2)) == ["ret-001", "ret-003"]


def test_a_slice_is_filled_up_in_id_order_when_the_tags_run_out():
    cases = [
        FakeCase("ret-001", ("technical",)),
        FakeCase("ret-002", ("technical",)),
        FakeCase("ret-003", ("technical",)),
        FakeCase("ret-004", ("technical", "messy")),
    ]
    assert ids(smoke_slice(cases, 3)) == ["ret-001", "ret-002", "ret-004"]


def test_a_slice_stops_at_the_count_even_when_more_tags_are_left():
    cases = [FakeCase(f"ret-{n:03d}", (f"tag{n}",)) for n in range(1, 8)]
    assert ids(smoke_slice(cases, 3)) == ["ret-001", "ret-002", "ret-003"]


def test_a_slice_of_fewer_cases_than_the_count_is_all_of_them():
    cases = cases_of(3)
    assert ids(smoke_slice(cases, 5)) == ["ret-001", "ret-002", "ret-003"]


def test_a_slice_of_exactly_the_count_is_all_of_them():
    assert ids(smoke_slice(cases_of(3), 3)) == ["ret-001", "ret-002", "ret-003"]


def test_a_slice_does_not_depend_on_the_order_of_the_input():
    cases = [
        FakeCase("ret-001", ("technical", "a")),
        FakeCase("ret-002", ("non-technical", "b")),
        FakeCase("ret-003", ("technical", "c")),
        FakeCase("ret-004", ("technical", "a")),
        FakeCase("ret-005", ("non-technical", "b")),
    ]
    forward = smoke_slice(cases, 3)
    backward = smoke_slice(list(reversed(cases)), 3)
    assert ids(forward) == ids(backward)


def test_a_slice_comes_back_in_id_order():
    cases = [
        FakeCase("ret-009", ("technical", "x")),
        FakeCase("ret-002", ("non-technical", "y")),
        FakeCase("ret-005", ("technical", "z")),
    ]
    assert ids(smoke_slice(cases, 2)) == sorted(ids(smoke_slice(cases, 2)))


def test_a_slice_never_repeats_a_case():
    cases = cases_of(6)
    chosen = ids(smoke_slice(cases, 4))
    assert len(chosen) == len(set(chosen)) == 4


def test_a_slice_of_no_cases_is_empty():
    assert smoke_slice([], 3) == []


# ── select_cases ─────────────────────────────────────────────


def mixed() -> list[FakeCase]:
    return [
        FakeCase("ret-003", ("technical",), "test"),
        FakeCase("ret-001", ("technical",), "dev"),
        FakeCase("ret-004", ("non-technical",), "dev"),
        FakeCase("ret-002", ("non-technical",), "test"),
    ]


def test_an_offline_run_takes_every_case_in_id_order():
    chosen = select_cases(make_suite(), mixed(), size="offline")
    assert ids(chosen) == ["ret-001", "ret-002", "ret-003", "ret-004"]


def test_a_full_run_takes_every_case_in_id_order():
    chosen = select_cases(model_suite(), mixed(), size="full")
    assert ids(chosen) == ["ret-001", "ret-002", "ret-003", "ret-004"]


@pytest.mark.parametrize(
    "split, expected",
    [("dev", ["ret-001", "ret-004"]), ("test", ["ret-002", "ret-003"])],
)
def test_a_split_narrows_an_offline_or_full_run(split, expected):
    assert (
        ids(select_cases(make_suite(), mixed(), size="offline", split=split))
        == expected
    )
    assert (
        ids(select_cases(model_suite(), mixed(), size="full", split=split)) == expected
    )


def test_a_suite_that_calls_a_model_cannot_run_offline():
    with pytest.raises(HarnessError, match="calls a model, so it cannot run offline"):
        select_cases(model_suite(), mixed(), size="offline")


def test_a_smoke_run_uses_the_dev_cases_only():
    chosen = select_cases(model_suite(), mixed(), size="smoke")
    assert ids(chosen) == ["ret-001", "ret-004"]


def test_a_smoke_run_is_the_size_of_the_suites_slice():
    cases = [FakeCase(f"ret-{n:03d}", (f"t{n}",)) for n in range(1, 21)]
    assert len(select_cases(model_suite(smoke_cases=4), cases, size="smoke")) == 4
    assert len(select_cases(model_suite(smoke_cases=7), cases, size="smoke")) == 7


def test_a_smoke_run_may_name_the_dev_split():
    chosen = select_cases(model_suite(), mixed(), size="smoke", split="dev")
    assert ids(chosen) == ["ret-001", "ret-004"]


def test_a_smoke_run_refuses_the_test_split():
    with pytest.raises(HarnessError, match="smoke run uses the dev split only"):
        select_cases(model_suite(), mixed(), size="smoke", split="test")


def test_an_offline_suite_can_be_run_as_a_smoke_slice():
    cases = [FakeCase(f"ret-{n:03d}", (f"t{n}",)) for n in range(1, 21)]
    assert len(select_cases(make_suite(smoke_cases=3), cases, size="smoke")) == 3


def test_an_unknown_size_is_refused_and_the_sizes_are_listed():
    with pytest.raises(HarnessError, match="size must be one of: offline, smoke, full"):
        select_cases(make_suite(), mixed(), size="huge")


def test_an_unknown_split_is_refused_and_the_splits_are_listed():
    with pytest.raises(HarnessError, match="split must be one of: dev, test"):
        select_cases(make_suite(), mixed(), size="full", split="train")


def test_a_choice_that_matches_nothing_is_an_error():
    only_test = [FakeCase("ret-001", ("technical",), "test")]
    with pytest.raises(HarnessError, match="no case matches"):
        select_cases(model_suite(), only_test, size="smoke")
    with pytest.raises(HarnessError, match="no case matches"):
        select_cases(make_suite(), only_test, size="offline", split="dev")
    with pytest.raises(HarnessError, match="no case matches"):
        select_cases(make_suite(), [], size="offline")


def test_the_size_is_checked_before_the_cases():
    with pytest.raises(HarnessError, match="size must be one of"):
        select_cases(make_suite(), [], size="huge")


# ── Plan ─────────────────────────────────────────────────────


def test_a_plan_counts_cases_calls_and_traces():
    suite = model_suite(
        evaluators=(Evaluator("a", passes), Evaluator("b", passes)),
    )
    plan = make_plan(suite, cases_of(10), size="smoke", split="dev")
    assert plan.suite == "fairness"
    assert plan.size == "smoke"
    assert plan.split == "dev"
    assert plan.cases == 10
    assert plan.model_calls == 10
    assert plan.traces.lower == 10
    assert plan.traces.upper == 30


def test_the_pauses_are_one_fewer_than_the_cases():
    plan = make_plan(model_suite(), cases_of(10), size="full")
    assert plan.seconds == 18.0


def test_a_suite_with_two_calls_for_each_case_counts_them_all():
    suite = make_suite(name="evaluator", model_calls_per_case=2, gap_seconds=1.0)
    plan = make_plan(suite, cases_of(5), size="full")
    assert plan.model_calls == 10
    assert plan.seconds == 4.0


def varying_suite(**kwargs) -> Suite:
    """A suite whose case `ret-002` makes three calls and the others one."""
    return make_suite(
        name="ats",
        gap_seconds=2.0,
        calls_for=lambda case: 3 if case.id == "ret-002" else 1,
        **kwargs,
    )


def test_a_plan_adds_up_the_calls_each_case_says_it_makes():
    plan = make_plan(varying_suite(), cases_of(4), size="full")
    assert plan.model_calls == 6


def test_the_pauses_of_varying_calls_are_one_fewer_than_the_calls():
    plan = make_plan(varying_suite(), cases_of(4), size="full")
    assert plan.seconds == 10.0  # five gaps of two seconds between six calls


def test_one_call_in_all_has_no_pause():
    suite = make_suite(name="ats", gap_seconds=2.0, calls_for=lambda case: 1)
    plan = make_plan(suite, cases_of(1), size="full")
    assert plan.model_calls == 1 and plan.seconds == 0


def test_a_case_that_makes_no_call_is_counted_as_none():
    suite = make_suite(name="ats", gap_seconds=2.0, calls_for=lambda case: 0)
    plan = make_plan(suite, cases_of(3), size="full")
    assert plan.model_calls == 0 and plan.seconds == 0


def test_a_negative_number_of_calls_is_refused():
    suite = make_suite(name="ats", calls_for=lambda case: -1)
    with pytest.raises(HarnessError, match="cannot give a negative number"):
        make_plan(suite, cases_of(2), size="full")


def test_one_negative_number_among_good_ones_is_refused():
    suite = make_suite(
        name="ats", calls_for=lambda case: -1 if case.id == "ret-002" else 2
    )
    with pytest.raises(HarnessError, match="cannot give a negative number"):
        make_plan(suite, cases_of(3), size="full")


def test_a_suite_with_calls_for_calls_a_model_and_cannot_run_offline():
    suite = varying_suite()
    assert suite.calls_model
    with pytest.raises(HarnessError, match="cannot run offline"):
        select_cases(suite, cases_of(3), size="offline")


def test_a_suite_cannot_give_both_a_fixed_number_of_calls_and_calls_for():
    with pytest.raises(HarnessError, match="not both"):
        make_suite(name="ats", model_calls_per_case=1, calls_for=lambda case: 1)


def test_a_suite_with_no_calls_for_keeps_the_fixed_count():
    assert model_suite().calls_for is None
    assert make_plan(model_suite(), cases_of(3), size="full").model_calls == 3


def test_a_run_pauses_between_the_cases_of_a_suite_with_calls_for():
    sleeps: list[float] = []
    cases = cases_of(3)
    run_suite(varying_suite(), cases, size="full", sleep=sleeps.append)
    assert sleeps == [2.0, 2.0]


def test_an_offline_plan_has_no_calls_and_no_pauses():
    plan = make_plan(make_suite(gap_seconds=5.0), cases_of(10), size="offline")
    assert plan.model_calls == 0
    assert plan.seconds == 0


def test_a_plan_of_no_cases_has_no_pauses():
    plan = make_plan(model_suite(), [], size="full")
    assert plan.seconds == 0 and plan.traces.upper == 0


def test_the_plan_text_for_a_model_suite():
    text = plan_text(make_plan(model_suite(), cases_of(31), size="smoke", split="dev"))
    assert text.splitlines() == [
        "fairness (smoke, split dev): 31 case(s)",
        "  model calls: 31, about 1.0 minutes of pauses",
        "  traces if sent to LangSmith: at least 31, at most 62",
    ]


def test_the_plan_text_for_an_offline_suite_has_no_pauses():
    text = plan_text(make_plan(make_suite(), cases_of(3), size="offline"))
    assert text.splitlines() == [
        "retrieval (offline): 3 case(s)",
        "  model calls: 0",
        "  traces if sent to LangSmith: at least 3, at most 6",
    ]


# ── ScriptedTarget ───────────────────────────────────────────


def test_a_scripted_target_answers_from_its_table_and_remembers_the_calls():
    target = ScriptedTarget({"ret-001": "a", "ret-002": {"x": 1}})
    cases = cases_of(2)
    assert target(cases[0]) == "a"
    assert target(cases[1]) == {"x": 1}
    assert target.calls == ["ret-001", "ret-002"]


def test_a_scripted_target_raises_an_exception_it_was_given():
    target = ScriptedTarget({"ret-001": StopRun("429")})
    with pytest.raises(StopRun, match="429"):
        target(cases_of(1)[0])


def test_a_scripted_target_names_the_case_it_has_no_answer_for():
    with pytest.raises(HarnessError, match="no scripted output for ret-001"):
        ScriptedTarget({})(cases_of(1)[0])


def test_a_scripted_target_copies_its_table():
    table = {"ret-001": "a"}
    target = ScriptedTarget(table)
    table["ret-001"] = "changed"
    assert target(cases_of(1)[0]) == "a"


# ── run_suite: the normal run ────────────────────────────────


def run(suite, cases, outputs=None, *, size="full", split=None, sleeps=None):
    target = ScriptedTarget(outputs or {case.id: case.id for case in cases})
    suite = dataclasses.replace(suite, target=target)
    pauses = [] if sleeps is None else sleeps
    return run_suite(suite, cases, size=size, split=split, sleep=pauses.append)


def test_a_full_pass_is_scored_and_ok():
    cases = cases_of(3)
    report = run(make_suite(), cases)
    assert [o.case_id for o in report.outcomes] == ["ret-001", "ret-002", "ret-003"]
    assert all(o.status == "scored" for o in report.outcomes)
    assert report.outcomes[0].output == "ret-001"
    assert report.outcomes[0].scores == {"rule": Score(value=1.0, passed=True)}
    assert not report.partial
    assert report.ok
    assert exit_code(report) == 0


def test_an_outcome_keeps_the_split_and_tags_of_its_case():
    case = FakeCase("ret-001", ("non-technical", "messy"), "test")
    report = run(make_suite(), [case])
    outcome = report.outcomes[0]
    assert outcome.split == "test"
    assert outcome.tags == ("non-technical", "messy")


def test_the_report_names_the_suite_size_split_and_hard_rules():
    suite = make_suite(
        evaluators=(Evaluator("hardone", passes, hard=True), Evaluator("soft", passes))
    )
    report = run(suite, cases_of(1), size="smoke", split="dev")
    assert (report.suite, report.size, report.split) == ("retrieval", "smoke", "dev")
    assert report.hard == ("hardone",)


def test_a_run_of_no_cases_is_complete_and_has_no_outcomes():
    report = run(make_suite(), [])
    assert report.outcomes == () and report.ok


def test_the_report_is_frozen():
    report = run(make_suite(), cases_of(1))
    with pytest.raises(dataclasses.FrozenInstanceError):
        report.suite = "x"


# ── run_suite: pacing ────────────────────────────────────────


def test_a_model_suite_pauses_between_cases_but_not_before_the_first():
    sleeps: list[float] = []
    run(model_suite(), cases_of(4), sleeps=sleeps)
    assert sleeps == [2.0, 2.0, 2.0]


def test_an_offline_suite_never_pauses():
    sleeps: list[float] = []
    run(make_suite(gap_seconds=5.0), cases_of(4), sleeps=sleeps)
    assert sleeps == []


def test_a_gap_of_zero_never_pauses():
    sleeps: list[float] = []
    run(
        make_suite(name="fairness", model_calls_per_case=1, gap_seconds=0),
        cases_of(3),
        sleeps=sleeps,
    )
    assert sleeps == []


def test_one_case_needs_no_pause():
    sleeps: list[float] = []
    run(model_suite(), cases_of(1), sleeps=sleeps)
    assert sleeps == []


def test_the_default_sleep_is_the_real_one():
    import inspect
    import time

    assert inspect.signature(run_suite).parameters["sleep"].default is time.sleep


# ── run_suite: stopping ──────────────────────────────────────


def test_a_stop_in_the_target_ends_the_run_and_lists_the_rest():
    cases = cases_of(5)
    outputs = {"ret-001": "a", "ret-002": "b", "ret-003": StopRun("429 from the model")}
    report = run(model_suite(), cases, outputs)
    assert [o.case_id for o in report.outcomes] == ["ret-001", "ret-002"]
    assert report.not_run == ("ret-003", "ret-004", "ret-005")
    assert report.stopped == "429 from the model"
    assert report.partial and not report.ok
    assert exit_code(report) == 1


def test_a_stop_with_no_message_still_says_why():
    report = run(model_suite(), cases_of(2), {"ret-001": StopRun(), "ret-002": "b"})
    assert report.stopped == "the run was stopped"


def test_a_stop_on_the_first_case_runs_nothing():
    report = run(model_suite(), cases_of(3), {"ret-001": StopRun("no key")})
    assert report.outcomes == ()
    assert report.not_run == ("ret-001", "ret-002", "ret-003")


def test_a_stop_in_an_evaluator_ends_the_run_and_the_case_is_not_run():
    def judge(case, output):
        if case.id == "ret-002":
            raise StopRun("the judge hit its limit")
        return Score(value=1.0, passed=True)

    suite = model_suite(evaluators=(Evaluator("judge", judge),))
    report = run(suite, cases_of(3))
    assert [o.case_id for o in report.outcomes] == ["ret-001"]
    assert report.not_run == ("ret-002", "ret-003")
    assert report.stopped == "the judge hit its limit"


def test_no_pause_is_taken_after_a_stop():
    sleeps: list[float] = []
    run(
        model_suite(),
        cases_of(4),
        {"ret-001": "a", "ret-002": StopRun("429")},
        sleeps=sleeps,
    )
    assert sleeps == [2.0]


def test_a_stop_is_not_counted_as_an_error():
    report = run(
        model_suite(), cases_of(2), {"ret-001": "a", "ret-002": StopRun("429")}
    )
    assert report.errors == []


# ── run_suite: errors ────────────────────────────────────────


def test_a_target_error_is_recorded_and_the_run_goes_on():
    outputs = {"ret-001": "a", "ret-002": ValueError("bad answer"), "ret-003": "c"}
    report = run(make_suite(), cases_of(3), outputs)
    assert [o.status for o in report.outcomes] == ["scored", "error", "scored"]
    errored = report.outcomes[1]
    assert errored.error == "ValueError: bad answer"
    assert errored.scores is None and errored.output is None
    assert not report.partial
    assert not report.ok
    assert exit_code(report) == 1


def test_an_error_message_is_cut_at_200_characters():
    report = run(make_suite(), cases_of(1), {"ret-001": ValueError("x" * 500)})
    assert report.outcomes[0].error == "ValueError: " + "x" * 200


def test_failures_in_a_row_end_the_run():
    cases = cases_of(6)
    outputs = {c.id: RuntimeError("no") for c in cases[:3]} | {
        c.id: "ok" for c in cases[3:]
    }
    report = run(make_suite(), cases, outputs)
    assert STOP_AFTER_FAILURES == 3
    assert [o.status for o in report.outcomes] == ["error"] * 3
    assert report.not_run == ("ret-004", "ret-005", "ret-006")
    assert report.stopped == "3 unusable answers in a row"
    assert report.partial


def test_a_good_case_resets_the_count_of_failures_in_a_row():
    cases = cases_of(6)
    bad = RuntimeError("no")
    outputs = {
        "ret-001": bad,
        "ret-002": bad,
        "ret-003": "ok",
        "ret-004": bad,
        "ret-005": bad,
        "ret-006": "ok",
    }
    report = run(make_suite(), cases, outputs)
    assert report.not_run == ()
    assert len(report.outcomes) == 6
    assert report.stopped == ""


def test_two_failures_in_a_row_do_not_end_the_run():
    outputs = {
        "ret-001": RuntimeError("a"),
        "ret-002": RuntimeError("b"),
        "ret-003": "c",
    }
    report = run(make_suite(), cases_of(3), outputs)
    assert len(report.outcomes) == 3 and not report.partial


def test_failures_in_a_row_on_the_last_cases_leave_nothing_to_list():
    outputs = {c.id: RuntimeError("no") for c in cases_of(3)}
    report = run(make_suite(), cases_of(3), outputs)
    assert report.not_run == ()
    assert not report.partial
    assert len(report.errors) == 3
    assert not report.ok


def test_a_missing_scripted_answer_is_an_error_not_a_crash():
    report = run(make_suite(), cases_of(2), {"ret-001": "a"})
    assert [o.status for o in report.outcomes] == ["scored", "error"]
    assert "no scripted output for ret-002" in report.outcomes[1].error


def test_an_interrupt_is_not_swallowed():
    with pytest.raises(KeyboardInterrupt):
        run(make_suite(), cases_of(1), {"ret-001": KeyboardInterrupt()})


# ── Evaluators ───────────────────────────────────────────────


def test_an_evaluator_gets_the_case_and_the_output():
    seen = []

    def spy(case, output):
        seen.append((case.id, output))
        return Score(passed=True)

    run(
        make_suite(evaluators=(Evaluator("spy", spy),)),
        cases_of(2),
        {"ret-001": "A", "ret-002": "B"},
    )
    assert seen == [("ret-001", "A"), ("ret-002", "B")]


def test_every_evaluator_scores_every_case():
    suite = make_suite(evaluators=(Evaluator("a", passes), Evaluator("b", passes)))
    report = run(suite, cases_of(2))
    assert [set(o.scores) for o in report.outcomes] == [{"a", "b"}] * 2


def test_an_evaluator_that_raises_gives_no_verdict_and_a_note():
    def broken(case, output):
        raise KeyError("missing")

    suite = make_suite(evaluators=(Evaluator("broken", broken, hard=True),))
    report = run(suite, cases_of(2))
    score = report.outcomes[0].scores["broken"]
    assert score.passed is None and score.value is None
    assert score.note.startswith("evaluator raised KeyError")
    assert len(report.outcomes) == 2
    assert [name for _, name in report.hard_failures] == ["broken", "broken"]


def test_an_evaluator_error_is_not_a_target_error():
    def broken(case, output):
        raise ValueError("x")

    report = run(make_suite(evaluators=(Evaluator("broken", broken),)), cases_of(4))
    assert report.errors == [] and not report.partial


# ── Hard rules ───────────────────────────────────────────────


def verdict(passed):
    return lambda case, output: Score(passed=passed)


@pytest.mark.parametrize("passed, broken", [(True, False), (False, True), (None, True)])
def test_a_hard_rule_needs_an_explicit_pass(passed, broken):
    suite = make_suite(evaluators=(Evaluator("rule", verdict(passed), hard=True),))
    report = run(suite, cases_of(1))
    assert bool(report.hard_failures) is broken
    assert report.ok is (not broken)


def test_a_soft_evaluator_never_breaks_the_run():
    suite = make_suite(evaluators=(Evaluator("soft", verdict(False)),))
    assert run(suite, cases_of(2)).ok


def test_hard_failures_name_the_case_and_the_rule():
    def rule(case, output):
        return Score(passed=case.id != "ret-002")

    suite = make_suite(evaluators=(Evaluator("rule", rule, hard=True),))
    assert run(suite, cases_of(3)).hard_failures == [("ret-002", "rule")]


def test_a_case_in_error_is_not_listed_as_a_hard_failure():
    report = run(make_suite(), cases_of(1), {"ret-001": RuntimeError("x")})
    assert report.hard_failures == []
    assert not report.ok


def test_a_hard_rule_with_no_score_on_a_case_counts_as_broken():
    outcome = CaseOutcome("ret-001", "dev", (), "scored", scores={})
    report = RunReport("retrieval", "full", None, (outcome,), hard=("rule",))
    assert report.hard_failures == [("ret-001", "rule")]


# ── Summing up ───────────────────────────────────────────────


def graded(case, output):
    number = int(case.id[-3:])
    return Score(value=float(number), passed=number % 2 == 1)


def graded_report() -> RunReport:
    cases = [
        FakeCase("ret-001", ("technical", "clear"), "dev"),
        FakeCase("ret-002", ("non-technical", "messy"), "dev"),
        FakeCase("ret-003", ("technical", "messy"), "test"),
        FakeCase("ret-004", ("non-technical", "clear"), "test"),
    ]
    suite = make_suite(evaluators=(Evaluator("grade", graded),))
    return run(suite, cases)


def test_the_slices_are_all_each_split_and_each_tag():
    keys = set(slices(graded_report()))
    assert keys == {
        "all",
        "split:dev",
        "split:test",
        "tag:technical",
        "tag:non-technical",
        "tag:clear",
        "tag:messy",
    }


def test_each_slice_holds_the_right_cases():
    by_slice = slices(graded_report())
    assert [o.case_id for o in by_slice["all"]] == [
        "ret-001",
        "ret-002",
        "ret-003",
        "ret-004",
    ]
    assert [o.case_id for o in by_slice["split:test"]] == ["ret-003", "ret-004"]
    assert [o.case_id for o in by_slice["tag:messy"]] == ["ret-002", "ret-003"]


def test_cases_in_error_are_in_no_slice():
    report = run(
        make_suite(), cases_of(2), {"ret-001": "a", "ret-002": RuntimeError("x")}
    )
    assert [o.case_id for o in slices(report)["all"]] == ["ret-001"]
    assert [o.case_id for o in slices(report)["tag:technical"]] == ["ret-001"]


def test_an_evaluator_is_summed_for_every_slice():
    summary = summarise(graded_report())["grade"]
    assert summary["all"].cases == 4
    assert summary["all"].passed == 2 and summary["all"].failed == 2
    assert summary["all"].no_verdict == 0
    assert summary["all"].mean == 2.5
    assert summary["split:dev"].mean == 1.5
    assert summary["tag:messy"].passed == 1 and summary["tag:messy"].failed == 1
    assert summary["tag:clear"].mean == 2.5


def test_a_score_with_no_verdict_is_counted_apart():
    suite = make_suite(evaluators=(Evaluator("v", lambda c, o: Score(value=0.5)),))
    entry = summarise(run(suite, cases_of(3)))["v"]["all"]
    assert (entry.passed, entry.failed, entry.no_verdict) == (0, 0, 3)
    assert entry.mean == 0.5


def test_a_mean_needs_at_least_one_value():
    suite = make_suite(evaluators=(Evaluator("v", verdict(True)),))
    assert summarise(run(suite, cases_of(2)))["v"]["all"].mean is None


def test_a_mean_ignores_scores_with_no_value():
    def sometimes(case, output):
        return Score(value=4.0) if case.id == "ret-001" else Score(passed=True)

    suite = make_suite(evaluators=(Evaluator("s", sometimes),))
    assert summarise(run(suite, cases_of(2)))["s"]["all"].mean == 4.0


def test_a_mean_is_rounded_to_four_places():
    suite = make_suite(evaluators=(Evaluator("t", lambda c, o: Score(value=1 / 3)),))
    assert summarise(run(suite, cases_of(3)))["t"]["all"].mean == 0.3333


def test_the_evaluators_come_in_the_order_they_first_appear():
    suite = make_suite(
        evaluators=(Evaluator("zed", passes), Evaluator("alpha", passes))
    )
    assert list(summarise(run(suite, cases_of(1)))) == ["zed", "alpha"]


def test_a_run_with_no_scored_case_has_nothing_to_sum():
    report = run(make_suite(), cases_of(1), {"ret-001": RuntimeError("x")})
    assert summarise(report) == {}


# ── format_report ────────────────────────────────────────────


def test_a_clean_report_says_complete_and_shows_each_slice():
    text = format_report(run(make_suite(), cases_of(2), size="offline"))
    lines = text.splitlines()
    assert lines[0] == "retrieval (offline): 2 of 2 case(s) run"
    assert lines[1] == "Complete: no error and no hard rule broken."
    assert "rule (hard rule)" in text
    assert (
        "  all                         2 cases  2 passed  0 failed  0 no verdict  mean 1"
        in text
    )


def test_the_header_names_the_split():
    text = format_report(run(make_suite(), cases_of(1), split="dev"))
    assert text.splitlines()[0] == "retrieval (full, split dev): 1 of 1 case(s) run"


def test_a_partial_report_says_it_is_not_a_pass():
    outputs = {"ret-001": "a", "ret-002": StopRun("429")}
    text = format_report(run(model_suite(), cases_of(3), outputs))
    lines = text.splitlines()
    assert lines[0] == "fairness (full): 1 of 3 case(s) run"
    assert lines[1] == "PARTIAL: 429. This is not a pass."
    assert "Not run (2): ret-002, ret-003" in text


def test_a_complete_run_with_a_broken_rule_is_not_called_a_pass():
    suite = make_suite(evaluators=(Evaluator("rule", verdict(False), hard=True),))
    text = format_report(run(suite, cases_of(1)))
    assert "Complete, but not a pass: see below." in text
    assert "Hard rule broken (1): ret-001 (rule)" in text


def test_errors_are_listed_with_their_reason():
    text = format_report(
        run(make_suite(), cases_of(2), {"ret-001": "a", "ret-002": ValueError("boom")})
    )
    assert "Errors (1): ret-002 (ValueError: boom)" in text
    assert "Complete, but not a pass" in text


def test_a_mean_with_no_value_is_a_dash():
    suite = make_suite(evaluators=(Evaluator("v", verdict(True)),))
    assert "mean -" in format_report(run(suite, cases_of(1)))


def test_a_long_list_is_cut_after_ten_and_says_how_many_more():
    cases = cases_of(15)
    outputs = {"ret-001": StopRun("429")}
    text = format_report(run(model_suite(), cases, outputs))
    assert LISTED == 10
    assert (
        "Not run (15): "
        + ", ".join(f"ret-{n:03d}" for n in range(1, 11))
        + " and 5 more"
        in text
    )


def test_a_list_of_exactly_ten_is_not_cut():
    text = format_report(run(model_suite(), cases_of(10), {"ret-001": StopRun("429")}))
    assert "and" not in text.split("Not run (10): ")[1]


def test_a_report_of_nothing_run_still_reads():
    text = format_report(
        run(model_suite(), cases_of(2), {"ret-001": StopRun("no key")})
    )
    assert text.splitlines()[0] == "fairness (full): 0 of 2 case(s) run"
    assert "PARTIAL: no key. This is not a pass." in text


# ── exit_code ────────────────────────────────────────────────


def test_the_exit_code_is_zero_only_for_a_clean_complete_run():
    assert exit_code(run(make_suite(), cases_of(2))) == 0
    assert exit_code(run(model_suite(), cases_of(2), {"ret-001": StopRun("x")})) == 1
    assert exit_code(run(make_suite(), cases_of(1), {"ret-001": ValueError("x")})) == 1
    broken = make_suite(evaluators=(Evaluator("r", verdict(False), hard=True),))
    assert exit_code(run(broken, cases_of(1))) == 1


# ── Cases that the first tests did not reach ─────────────────


def test_an_outcome_in_error_keeps_the_split_and_tags_of_its_case():
    case = FakeCase("ret-001", ("non-technical", "messy"), "test")
    report = run(make_suite(), [case], {"ret-001": RuntimeError("x")})
    outcome = report.outcomes[0]
    assert outcome.split == "test"
    assert outcome.tags == ("non-technical", "messy")


def test_a_value_of_zero_counts_in_a_mean():
    def zero_then_one(case, output):
        return Score(value=0.0 if case.id == "ret-001" else 1.0)

    suite = make_suite(evaluators=(Evaluator("z", zero_then_one),))
    assert summarise(run(suite, cases_of(2)))["z"]["all"].mean == 0.5


def test_a_mean_of_only_zeros_is_zero_and_not_missing():
    suite = make_suite(evaluators=(Evaluator("z", lambda c, o: Score(value=0.0)),))
    assert summarise(run(suite, cases_of(2)))["z"]["all"].mean == 0.0


def test_failures_on_the_last_cases_are_a_complete_run_that_is_not_a_pass():
    outputs = {c.id: RuntimeError("no") for c in cases_of(3)}
    text = format_report(run(make_suite(), cases_of(3), outputs))
    assert "PARTIAL" not in text
    assert "Complete, but not a pass: see below." in text


def test_a_model_suite_with_one_case_has_no_pauses_to_report():
    text = plan_text(make_plan(model_suite(), cases_of(1), size="smoke"))
    assert "pauses" not in text
    assert text.splitlines()[1] == "  model calls: 1"


def test_a_model_suite_with_no_gap_has_no_pauses_to_report():
    suite = make_suite(name="fairness", model_calls_per_case=1, gap_seconds=0)
    assert "pauses" not in plan_text(make_plan(suite, cases_of(4), size="full"))


def test_the_same_evaluator_is_summed_once_however_many_cases_there_are():
    assert list(summarise(run(make_suite(), cases_of(5)))) == ["rule"]


# ── Run: one case at a time ──────────────────────────────────


def new_run(suite=None, outputs=None, *, cases=None, sleeps=None):
    cases = cases or cases_of(4)
    target = ScriptedTarget(outputs or {case.id: case.id for case in cases})
    suite = dataclasses.replace(suite or model_suite(), target=target)
    pauses = [] if sleeps is None else sleeps
    return hs.Run(suite, size="full", sleep=pauses.append), target, cases


def test_a_step_returns_the_outcome_and_keeps_it():
    run_, _, cases = new_run()
    outcome = run_.step(cases[0])
    assert outcome.status == "scored" and outcome.case_id == "ret-001"
    assert run_.outcomes == {"ret-001": outcome}


def test_a_step_after_a_stop_returns_none_and_calls_nothing():
    run_, target, cases = new_run(outputs={"ret-001": StopRun("429")})
    assert run_.step(cases[0]) is None
    assert run_.stopped == "429"
    assert run_.step(cases[1]) is None
    assert target.calls == ["ret-001"]
    assert run_.outcomes == {}


def test_the_first_attempt_does_not_pause_and_the_next_one_does():
    sleeps: list[float] = []
    run_, _, cases = new_run(sleeps=sleeps)
    run_.step(cases[0])
    assert sleeps == []
    run_.step(cases[1])
    assert sleeps == [2.0]


def test_a_case_that_was_stopped_still_counts_as_an_attempt_for_pausing():
    sleeps: list[float] = []
    outputs = {"ret-001": ValueError("x"), "ret-002": "b"}
    run_, _, cases = new_run(outputs=outputs, sleeps=sleeps)
    run_.step(cases[0])
    run_.step(cases[1])
    assert sleeps == [2.0]


def test_the_third_failure_in_a_row_returns_its_outcome_and_sets_the_stop():
    bad = RuntimeError("no")
    run_, _, cases = new_run(outputs={f"ret-00{n}": bad for n in range(1, 5)})
    assert run_.step(cases[0]).status == "error" and not run_.stopped
    assert run_.step(cases[1]).status == "error" and not run_.stopped
    last = run_.step(cases[2])
    assert last.status == "error"
    assert run_.stopped == "3 unusable answers in a row"
    assert run_.step(cases[3]) is None


def test_a_stop_while_scoring_returns_none_and_the_case_has_no_outcome():
    def judge(case, output):
        raise StopRun("judge limit")

    suite = model_suite(evaluators=(Evaluator("judge", judge),))
    run_, _, cases = new_run(suite)
    assert run_.step(cases[0]) is None
    assert run_.stopped == "judge limit"
    assert run_.outcomes == {}


def test_the_report_puts_the_outcomes_in_the_order_of_the_cases():
    run_, _, cases = new_run()
    run_.step(cases[2])
    run_.step(cases[0])
    report = run_.report(cases)
    assert [o.case_id for o in report.outcomes] == ["ret-001", "ret-003"]
    assert report.not_run == ("ret-002", "ret-004")


def test_a_report_before_any_step_has_everything_not_run_and_no_stop():
    run_, _, cases = new_run()
    report = run_.report(cases)
    assert report.outcomes == ()
    assert report.not_run == ("ret-001", "ret-002", "ret-003", "ret-004")
    assert report.stopped == ""


def test_the_report_of_a_run_names_the_suite_size_split_and_hard_rules():
    suite = model_suite(
        evaluators=(Evaluator("h", passes, hard=True), Evaluator("s", passes))
    )
    run_, _, cases = new_run(suite)
    run_.split = "dev"
    report = run_.report(cases)
    assert (report.suite, report.size, report.split) == ("fairness", "full", "dev")
    assert report.hard == ("h",)


def test_a_run_has_nothing_stopped_or_scored_at_the_start():
    run_, _, _ = new_run()
    assert run_.stopped == "" and run_.outcomes == {}


def test_a_run_pauses_with_the_real_sleep_unless_told_otherwise():
    import time

    assert hs.Run(model_suite(), size="full")._sleep is time.sleep
