"""Tests for evals.run: the retrieval suite, the registry, the report of failures and the command
line. Nothing here needs ChromaDB, a model or LangSmith: searches and the send are faked."""

from dataclasses import dataclass
from typing import Any

import pytest

from evals import run as rn
from evals import run_retrieval
from evals.cases import DATASETS, DatasetError, load_dataset
from evals.conventions import SUITES, ConventionError, TraceEstimate
from evals.harness import (
    LISTED,
    CaseOutcome,
    Evaluator,
    HarnessError,
    RunReport,
    Score,
    ScriptedTarget,
    StopRun,
    Suite,
)
from evals.langsmith_run import SendError, SendResult
from evals.metrics import Hit
from evals.run import (
    REGISTRY,
    Entry,
    dataset_version,
    fake_search,
    false_empty_evaluator,
    hit_evaluator,
    main,
    mrr_evaluator,
    ndcg_evaluator,
    not_passed_text,
    precision_evaluator,
    recall_at_3_evaluator,
    retrieval_suite,
)
from evals.run_retrieval import Outcome
from tests.unit.evals._builders import retrieval_case

# ── The retrieval suite ──────────────────────────────────────


def expecting(**expected):
    return retrieval_case("ret-001", expected=expected)


def test_a_fake_search_finds_the_keyword_the_case_expects():
    case = expecting(relevant_keywords=["graph traversal", "bfs"])
    outcome = fake_search(case)
    assert [h.title for h in outcome.hits] == ["graph traversal"]
    assert outcome.route == "fake" and outcome.reason == "fake"
    assert outcome.similarities == (1.0,) and outcome.error == ""


def test_a_fake_search_finds_the_source_the_case_expects():
    outcome = fake_search(expecting(relevant_source_ids=["guide-7"]))
    assert outcome.hits == (Hit(title="", source_id="guide-7", domain=""),)


def test_a_fake_search_finds_the_domain_the_case_expects():
    outcome = fake_search(expecting(relevant_domains=["backend"]))
    assert outcome.hits[0].domain == "backend"


def test_a_fake_search_finds_nothing_when_the_case_expects_nothing():
    outcome = fake_search(expecting(expect_empty=True))
    assert outcome.hits == ()
    assert (outcome.route, outcome.reason) == ("fake", "fake")


def test_a_fake_search_passes_every_case_of_the_real_dataset():
    for case in load_dataset("retrieval"):
        outcome = fake_search(case)
        assert hit_evaluator(case, outcome).passed is True, case.id


def test_the_hit_rule_passes_when_something_relevant_came_back():
    case = expecting(relevant_keywords=["dynamic programming"])
    outcome = Outcome(hits=(Hit(title="Dynamic Programming basics"),))
    score = hit_evaluator(case, outcome)
    assert score.passed is True and score.value is None
    assert score.note == "returned 1, relevant 1"


def test_the_hit_rule_fails_when_nothing_relevant_came_back():
    outcome = Outcome(hits=(Hit(title="Cooking"), Hit(title="Sailing")))
    score = hit_evaluator(expecting(relevant_keywords=["graphs"]), outcome)
    assert score.passed is False
    assert score.note == "returned 2, relevant 0"


def test_the_hit_rule_fails_when_nothing_came_back_for_a_case_that_expects_results():
    assert hit_evaluator(expecting(relevant_keywords=["x"]), Outcome()).passed is False


def test_the_hit_rule_passes_an_empty_search_for_a_case_that_expects_nothing():
    assert hit_evaluator(expecting(expect_empty=True), Outcome()).passed is True


def test_the_hit_rule_fails_a_search_that_found_something_when_nothing_was_expected():
    outcome = Outcome(hits=(Hit(title="Anything"),))
    assert hit_evaluator(expecting(expect_empty=True), outcome).passed is False


def test_precision_is_the_share_of_relevant_results():
    outcome = Outcome(hits=(Hit(title="graphs 1"), Hit(title="cooking")))
    score = precision_evaluator(expecting(relevant_keywords=["graphs"]), outcome)
    assert score.value == 0.5 and score.passed is None


def test_precision_counts_only_the_first_top_k_results():
    case = retrieval_case(
        "ret-001", expected={"relevant_keywords": ["graphs"]}, top_k=1
    )
    outcome = Outcome(hits=(Hit(title="graphs"), Hit(title="cooking")))
    assert precision_evaluator(case, outcome).value == 1.0


def test_precision_is_zero_when_nothing_came_back_for_a_case_that_expects_results():
    assert (
        precision_evaluator(expecting(relevant_keywords=["x"]), Outcome()).value == 0.0
    )


def test_precision_has_no_value_for_a_case_that_expects_nothing():
    assert precision_evaluator(expecting(expect_empty=True), Outcome()).value is None


def found(pattern: str) -> Outcome:
    """'NR' is a result that is not relevant, then one that is (for the keyword `graphs`)."""
    return Outcome(
        hits=tuple(Hit(title="graphs" if c == "R" else "cooking") for c in pattern)
    )


GRAPHS = expecting(relevant_keywords=["graphs"])


@pytest.mark.parametrize(
    "pattern, expected",
    [
        ("R", 1.0),
        ("NR", 0.5),
        ("NNR", 1 / 3),
        ("NRR", 0.5),
        ("RNR", 1.0),
        ("NNN", 0.0),
        ("", 0.0),
    ],
)
def test_the_mrr_value_is_the_reciprocal_rank_of_the_first_relevant_result(
    pattern, expected
):
    score = mrr_evaluator(GRAPHS, found(pattern))
    assert score.value == pytest.approx(expected) and score.passed is None


def test_the_mrr_value_is_none_for_a_case_that_expects_nothing():
    assert mrr_evaluator(expecting(expect_empty=True), found("R")).value is None


@pytest.mark.parametrize(
    "pattern, expected",
    [
        ("R", 1.0),
        ("RN", 1.0),
        ("NR", 0.6309297535714575),
        ("NNNNR", 0.38685280723454163),
        ("NNN", 0.0),
        ("", 0.0),
    ],
)
def test_the_ndcg_value_is_the_ndcg_of_the_first_five(pattern, expected):
    score = ndcg_evaluator(GRAPHS, found(pattern))
    assert score.value == pytest.approx(expected) and score.passed is None


def test_the_ndcg_value_is_none_for_a_case_that_expects_nothing():
    assert ndcg_evaluator(expecting(expect_empty=True), found("R")).value is None


@pytest.mark.parametrize(
    "pattern, expected",
    [("R", 1.0), ("NNR", 1.0), ("NNNR", 0.0), ("NNN", 0.0), ("", 0.0)],
)
def test_the_recall_value_is_one_when_a_relevant_result_is_in_the_first_three(
    pattern, expected
):
    score = recall_at_3_evaluator(GRAPHS, found(pattern))
    assert score.value == expected and score.passed is None


def test_the_recall_value_is_none_for_a_case_that_expects_nothing():
    assert recall_at_3_evaluator(expecting(expect_empty=True), found("R")).value is None


def test_the_false_empty_value_is_one_only_when_nothing_at_all_came_back():
    assert false_empty_evaluator(GRAPHS, found("")).value == 1.0
    assert false_empty_evaluator(GRAPHS, found("NNN")).value == 0.0
    assert false_empty_evaluator(GRAPHS, found("R")).value == 0.0


def test_the_false_empty_value_is_none_for_a_case_that_expects_nothing():
    assert false_empty_evaluator(expecting(expect_empty=True), found("")).value is None


def test_the_retrieval_suite_calls_no_model_and_none_of_its_rules_is_hard():
    suite = retrieval_suite(live=False)
    assert suite.name == "retrieval" and not suite.calls_model
    assert [e.name for e in suite.evaluators] == [
        "hit",
        "precision",
        "mrr",
        "ndcg",
        "recall_at_3",
        "false_empty",
    ]
    assert not any(e.hard for e in suite.evaluators)


def test_the_retrieval_suite_loads_the_dataset_of_the_version_asked_for():
    assert len(retrieval_suite(version=1, live=False).cases()) == 37
    with pytest.raises(DatasetError, match="no v99"):
        retrieval_suite(version=99, live=False).cases()


def test_a_suite_built_for_its_plan_does_not_connect_and_cannot_run():
    calls = []
    suite = retrieval_suite(live=False, search_factory=lambda o: calls.append(o))
    assert calls == []
    with pytest.raises(HarnessError, match="only to read its plan"):
        suite.target(retrieval_case())


def test_a_live_suite_connects_when_it_is_built_and_searches_through_the_factory():
    seen: list[Any] = []

    def search(case):
        return Outcome(hits=(Hit(title="dynamic programming"),))

    def factory(overrides):
        seen.append(overrides)
        return search, {}, {}

    suite = retrieval_suite(search_factory=factory)
    assert seen == [{}]
    case = retrieval_case()
    assert suite.target(case) == Outcome(hits=(Hit(title="dynamic programming"),))
    assert seen == [{}]


def test_a_search_that_could_not_be_done_is_an_error_not_an_empty_answer():
    suite = retrieval_suite(
        search_factory=lambda o: (lambda case: Outcome(error="chroma is down"), {}, {})
    )
    with pytest.raises(RuntimeError, match="chroma is down"):
        suite.target(retrieval_case())


def test_a_factory_that_fails_stops_the_build():
    def factory(overrides):
        raise ConnectionError("no chroma")

    with pytest.raises(ConnectionError):
        retrieval_suite(search_factory=factory)


def test_a_fake_suite_does_not_touch_the_factory():
    def factory(overrides):
        raise AssertionError("must not be called")

    suite = retrieval_suite(fake=True, search_factory=factory)
    case = expecting(relevant_keywords=["graphs"])
    assert suite.target(case).hits[0].title == "graphs"


def test_the_real_search_is_the_default(monkeypatch):
    calls = []

    def build_search(overrides=None):
        calls.append(overrides)
        return fake_search, {}, {}

    monkeypatch.setattr(run_retrieval, "build_search", build_search)
    retrieval_suite()
    assert calls == [{}]


# ── The registry ─────────────────────────────────────────────


def test_every_registered_suite_is_a_known_suite_with_a_dataset():
    for name, entry in REGISTRY.items():
        assert name in SUITES
        assert entry.area in DATASETS


def test_retrieval_is_registered():
    assert REGISTRY["retrieval"] == Entry("retrieval", retrieval_suite)


def test_the_dataset_version_is_the_latest_by_default_and_can_be_asked_for():
    assert dataset_version("retrieval", None) == 1
    assert dataset_version("retrieval", 1) == 1


@pytest.mark.parametrize(
    "name, number", [("retrieval.v3.jsonl", 3), ("retrieval.v12.jsonl", 12)]
)
def test_the_version_is_read_from_the_file_name(monkeypatch, name, number):
    from pathlib import Path

    monkeypatch.setattr(rn, "dataset_path", lambda area, version=None: Path("x") / name)
    assert dataset_version("retrieval", None) == number


def test_a_version_that_does_not_exist_is_refused():
    with pytest.raises(DatasetError, match="no v7"):
        dataset_version("retrieval", 7)


# ── The cases that did not pass ──────────────────────────────


def outcome_of(case_id: str, **passed: bool | None) -> CaseOutcome:
    return CaseOutcome(
        case_id=case_id,
        split="dev",
        tags=("technical",),
        status="scored",
        scores={name: Score(passed=value) for name, value in passed.items()},
    )


def report_of(*outcomes: CaseOutcome) -> RunReport:
    return RunReport("retrieval", "offline", None, tuple(outcomes))


def test_no_failure_gives_no_text():
    assert not_passed_text(report_of(outcome_of("a", hit=True, precision=None))) == ""


def test_the_cases_that_failed_are_named_for_each_rule():
    report = report_of(
        outcome_of("ret-001", hit=True, other=False),
        outcome_of("ret-002", hit=False, other=False),
        outcome_of("ret-003", hit=False, other=None),
    )
    assert not_passed_text(report).splitlines() == [
        "Did not pass hit (2): ret-002, ret-003",
        "Did not pass other (2): ret-001, ret-002",
    ]


def test_a_long_list_is_cut_after_the_listed_number():
    outcomes = [outcome_of(f"ret-{n:03d}", hit=False) for n in range(LISTED + 3)]
    text = not_passed_text(report_of(*outcomes))
    assert text.endswith("and 3 more")
    assert f"({LISTED + 3})" in text
    assert f"ret-{LISTED:03d}" not in text


def test_exactly_the_listed_number_is_not_cut():
    outcomes = [outcome_of(f"ret-{n:03d}", hit=False) for n in range(LISTED)]
    assert "more" not in not_passed_text(report_of(*outcomes))


def test_a_case_in_error_is_not_listed_as_not_passed():
    broken = CaseOutcome("ret-009", "dev", (), "error", error="RuntimeError: x")
    assert not_passed_text(report_of(broken, outcome_of("a", hit=True))) == ""


# ── The command line ─────────────────────────────────────────


@dataclass(frozen=True)
class Case:
    id: str
    split: str = "dev"
    tags: tuple[str, ...] = ("technical",)
    source: str = "hand-written"


CASES = [Case(f"ret-{n:03d}", "dev" if n <= 6 else "test") for n in range(1, 9)]


class Setup:
    """A registry with one suite whose target is scripted, and a record of what was built."""

    def __init__(
        self,
        outputs=None,
        *,
        cases=CASES,
        evaluators=None,
        model_calls=0,
        gap=0.0,
        build_error=None,
    ):
        self.target = ScriptedTarget(outputs or {c.id: "answer" for c in cases})
        self.cases = cases
        self.evaluators = (
            evaluators
            if evaluators is not None
            else (
                Evaluator("rule", lambda case, output: Score(passed=True), hard=True),
            )
        )
        self.model_calls = model_calls
        self.gap = gap
        self.build_error = build_error
        self.builds: list[dict[str, Any]] = []
        self.events: list[str] = []
        self.sleeps: list[float] = []
        self.sent: list[dict[str, Any]] = []
        self.registry = {"retrieval": Entry("retrieval", self.build)}

    def build(self, *, version, fake, live):
        self.builds.append({"version": version, "fake": fake, "live": live})
        self.events.append(f"build live={live}")
        if live and self.build_error:
            raise self.build_error
        return Suite(
            name="retrieval",
            cases=lambda: self.cases,
            target=self.target,
            evaluators=self.evaluators,
            model_calls_per_case=self.model_calls,
            gap_seconds=self.gap,
        )

    def prepare(self):
        self.events.append("prepare")

    def run(self, *argv, send=None):
        return main(
            ["--suite", "retrieval", *argv],
            registry=self.registry,
            sleep=self.sleeps.append,
            prepare_environment=self.prepare,
            send=send or self.send,
        )

    def send(self, suite, selected, **kwargs):
        self.sent.append({"suite": suite, "selected": selected, **kwargs})
        report = RunReport("retrieval", kwargs["size"], kwargs["split"], ())
        return SendResult(
            report,
            "retrieval-v1-full-x-1a2b3c4d",
            "air-mipp-retrieval-v1",
            TraceEstimate(3, 6),
        )


# options that are wrong


def test_help_is_not_an_error(capsys):
    assert main(["--help"]) == 0
    assert "--suite" in capsys.readouterr().out


def test_a_missing_suite_is_a_usage_error(capsys):
    assert main([]) == 2
    assert "--suite" in capsys.readouterr().err


def test_an_unknown_size_is_a_usage_error(capsys):
    assert Setup().run("--size", "huge") == 2
    assert "invalid choice" in capsys.readouterr().err


def test_an_unknown_suite_is_refused_and_the_known_ones_are_named(capsys):
    code = main(["--suite", "nonsense"], registry=Setup().registry)
    assert code == 2
    err = capsys.readouterr().err
    assert "unknown suite 'nonsense'" in err and "resume_parser" in err


def test_a_known_suite_that_cannot_be_run_yet_says_what_can(capsys):
    assert main(["--suite", "skills"], registry=Setup().registry) == 2
    assert "skills cannot be run from here yet (available: retrieval)" in (
        capsys.readouterr().err
    )


def test_langsmith_needs_the_traces_used(capsys):
    setup = Setup()
    assert setup.run("--langsmith") == 2
    assert "--langsmith needs --traces-used" in capsys.readouterr().err
    assert setup.builds == []


def test_the_traces_used_cannot_be_negative(capsys):
    assert Setup().run("--langsmith", "--traces-used", "-1") == 2
    assert "cannot be negative" in capsys.readouterr().err


def test_zero_traces_used_is_allowed():
    setup = Setup()
    assert setup.run("--langsmith", "--traces-used", "0", "--dry-run") == 0


def test_a_fake_run_is_never_sent(capsys):
    assert Setup().run("--fake", "--langsmith", "--traces-used", "0") == 2
    assert "a fake result is not a measurement" in capsys.readouterr().err


@pytest.mark.parametrize(
    "flag, value",
    [
        ("--traces-used", "5"),
        ("--traces-used", "0"),
        ("--model", "gpt"),
        ("--prompt-version", "v1"),
    ],
)
def test_the_options_for_a_send_are_refused_without_langsmith(flag, value, capsys):
    assert Setup().run(flag, value) == 2
    assert f"{flag} is only used with --langsmith" in capsys.readouterr().err


def test_a_size_that_does_not_fit_the_suite_is_refused(capsys):
    setup = Setup(model_calls=1)
    assert setup.run("--size", "offline") == 2
    assert "calls a model, so it cannot run offline" in capsys.readouterr().err


def test_a_smoke_run_of_the_test_split_is_refused(capsys):
    assert Setup().run("--size", "smoke", "--split", "test") == 2
    assert "dev split only" in capsys.readouterr().err


def test_a_dataset_that_does_not_exist_is_refused(capsys):
    assert Setup().run("--set-version", "9") == 2
    assert "The dataset has problems:" in capsys.readouterr().err


def test_a_bad_dataset_is_listed_problem_by_problem(capsys):
    def build(**kwargs):
        raise DatasetError(["first problem", "second problem"])

    code = main(
        ["--suite", "retrieval"], registry={"retrieval": Entry("retrieval", build)}
    )
    assert code == 2
    err = capsys.readouterr().err
    assert "  first problem" in err and "  second problem" in err


# the plan


def test_a_dry_run_prints_the_plan_and_runs_nothing(capsys):
    setup = Setup()
    assert setup.run("--size", "full", "--dry-run") == 0
    out = capsys.readouterr().out
    assert "retrieval (full): 8 case(s)" in out
    assert "traces if sent to LangSmith: at least 8, at most 16" in out
    assert setup.target.calls == []
    assert setup.events == ["build live=False"]


def test_the_plan_for_a_model_suite_shows_the_calls_and_the_pauses(capsys):
    setup = Setup(model_calls=2, gap=30.0)
    setup.run("--size", "smoke", "--dry-run")
    out = capsys.readouterr().out
    assert "model calls: 10, about 2.0 minutes of pauses" in out


def test_a_dry_run_says_whether_the_month_can_pay(capsys):
    setup = Setup()
    assert (
        setup.run("--size", "full", "--dry-run", "--langsmith", "--traces-used", "100")
        == 0
    )
    assert "The month can pay for this run." in capsys.readouterr().out


def test_a_dry_run_that_would_be_refused_says_why_and_fails(capsys):
    setup = Setup()
    code = setup.run(
        "--size", "full", "--dry-run", "--langsmith", "--traces-used", "1990"
    )
    captured = capsys.readouterr()
    assert code == 2
    assert "may use up to 16 traces" in captured.err
    assert "can pay" not in captured.out
    assert setup.sent == []


def test_a_dry_run_that_just_fits_passes():
    setup = Setup()
    assert (
        setup.run("--size", "full", "--dry-run", "--langsmith", "--traces-used", "1984")
        == 0
    )


def test_model_drafts_are_mentioned(capsys):
    cases = [Case("ret-001", source="model-draft"), Case("ret-002")]
    Setup(cases=cases).run("--size", "full", "--dry-run")
    assert "1 case(s) are model-drafts" in capsys.readouterr().out


def test_no_draft_line_when_every_case_was_checked(capsys):
    Setup().run("--size", "full", "--dry-run")
    assert "model-drafts" not in capsys.readouterr().out


def test_the_dataset_version_is_given_to_the_suite():
    setup = Setup()
    setup.run("--dry-run")
    assert setup.builds == [{"version": 1, "fake": False, "live": False}]


# running on this computer


def test_a_full_run_prepares_the_environment_then_connects_then_runs(capsys):
    setup = Setup()
    assert setup.run("--size", "full") == 0
    assert setup.events == ["build live=False", "prepare", "build live=True"]
    assert setup.target.calls == [c.id for c in CASES]
    out = capsys.readouterr().out
    assert "retrieval (full): 8 of 8 case(s) run" in out
    assert "Complete: no error and no hard rule broken." in out


def test_a_smoke_run_uses_only_the_dev_cases():
    setup = Setup()
    assert setup.run() == 0
    assert set(setup.target.calls) <= {c.id for c in CASES if c.split == "dev"}
    assert len(setup.target.calls) == 5


def test_a_run_of_one_split_uses_only_that_split():
    setup = Setup()
    setup.run("--size", "offline", "--split", "test")
    assert setup.target.calls == ["ret-007", "ret-008"]


def test_the_default_size_is_smoke(capsys):
    Setup().run("--dry-run")
    assert "retrieval (smoke)" in capsys.readouterr().out


def test_a_fake_run_does_not_connect_or_read_the_environment(capsys):
    setup = Setup()
    assert setup.run("--size", "offline", "--fake") == 0
    assert setup.builds == [{"version": 1, "fake": True, "live": False}]
    assert "prepare" not in setup.events
    out = capsys.readouterr().out
    assert "FAKE: the answers come from the cases themselves." in out


def test_the_fake_line_is_not_printed_for_a_real_run(capsys):
    Setup().run("--size", "offline")
    assert "FAKE" not in capsys.readouterr().out


def test_the_report_is_set_apart_from_the_plan(capsys):
    Setup().run("--size", "full")
    assert "\n\nretrieval (full): 8 of 8 case(s) run" in capsys.readouterr().out


def test_a_start_that_fails_is_reported_and_runs_nothing(capsys):
    setup = Setup(build_error=ConnectionError("no chroma"))
    assert setup.run("--size", "offline") == 2
    assert "Cannot start the run: ConnectionError: no chroma" in capsys.readouterr().err
    assert setup.target.calls == []


def test_a_hard_rule_that_is_broken_is_not_a_pass(capsys):
    broken = Evaluator("rule", lambda case, output: Score(passed=False), hard=True)
    setup = Setup(evaluators=(broken,))
    assert setup.run("--size", "offline") == 1
    out = capsys.readouterr().out
    assert "Hard rule broken (8)" in out
    assert "Did not pass rule (8)" in out


def test_a_rule_that_is_not_hard_is_a_finding_and_not_a_failure(capsys):
    soft = Evaluator("rule", lambda case, output: Score(passed=False))
    setup = Setup(evaluators=(soft,))
    assert setup.run("--size", "offline") == 0
    out = capsys.readouterr().out
    assert "Did not pass rule (8): ret-001, ret-002" in out


def test_a_run_that_stops_early_is_partial_and_not_a_pass(capsys):
    outputs = {c.id: "answer" for c in CASES}
    outputs["ret-003"] = StopRun("429 from the model")
    setup = Setup(outputs)
    assert setup.run("--size", "offline") == 1
    out = capsys.readouterr().out
    assert "PARTIAL: 429 from the model. This is not a pass." in out
    assert "Not run (6)" in out
    assert setup.target.calls == ["ret-001", "ret-002", "ret-003"]


def test_a_case_in_error_is_not_a_pass(capsys):
    outputs = {c.id: "answer" for c in CASES}
    outputs["ret-002"] = ValueError("bad")
    assert Setup(outputs).run("--size", "offline") == 1
    assert "Errors (1): ret-002 (ValueError: bad)" in capsys.readouterr().out


def test_a_model_suite_is_paced_with_the_given_sleep():
    setup = Setup(model_calls=1, gap=7.0)
    setup.run("--size", "full")
    assert setup.sleeps == [7.0] * 7


# sending to LangSmith


def test_a_send_gets_everything_the_run_chose():
    setup = Setup()
    code = setup.run(
        "--size",
        "full",
        "--split",
        "dev",
        "--langsmith",
        "--traces-used",
        "120",
        "--model",
        "gpt-oss",
        "--prompt-version",
        "rubric-v2",
    )
    assert code == 0
    (call,) = setup.sent
    assert call["area"] == "retrieval" and call["set_version"] == 1
    assert call["size"] == "full" and call["split"] == "dev"
    assert call["model"] == "gpt-oss" and call["prompt_version"] == "rubric-v2"
    assert call["traces_used"] == 120
    assert [c.id for c in call["selected"]] == [c.id for c in CASES if c.split == "dev"]
    assert call["sleep"] == setup.sleeps.append
    assert setup.events == ["build live=False", "prepare", "build live=True"]
    assert setup.target.calls == []


def test_a_send_prints_the_report_and_what_it_cost(capsys):
    setup = Setup()
    setup.run("--size", "full", "--langsmith", "--traces-used", "0")
    out = capsys.readouterr().out
    assert (
        "Experiment retrieval-v1-full-x-1a2b3c4d on the dataset air-mipp-retrieval-v1."
        in out
    )
    assert "should have cost between 3 and 6 traces" in out


def test_a_send_without_model_or_prompt_gives_none():
    setup = Setup()
    setup.run("--size", "full", "--langsmith", "--traces-used", "0")
    assert setup.sent[0]["model"] is None and setup.sent[0]["prompt_version"] is None


@pytest.mark.parametrize("error", [SendError("no key"), ConventionError("bad label")])
def test_a_send_that_is_refused_is_reported_and_exits_2(error, capsys):
    def refuse(*args, **kwargs):
        raise error

    code = Setup().run(
        "--size", "full", "--langsmith", "--traces-used", "0", send=refuse
    )
    assert code == 2
    assert str(error) in capsys.readouterr().err


def test_a_send_that_stopped_early_is_not_a_pass(capsys):
    partial = RunReport(
        "retrieval", "full", None, (), not_run=("ret-001",), stopped="429"
    )

    def send(suite, selected, **kwargs):
        return SendResult(partial, "x", "air-mipp-retrieval-v1", TraceEstimate(1, 2))

    code = Setup().run("--size", "full", "--langsmith", "--traces-used", "0", send=send)
    assert code == 1
    assert "PARTIAL: 429" in capsys.readouterr().out


def test_a_send_that_fails_in_the_start_does_not_send(capsys):
    setup = Setup(build_error=ConnectionError("no chroma"))
    assert setup.run("--size", "full", "--langsmith", "--traces-used", "0") == 2
    assert setup.sent == []


# the real suite


def test_the_retrieval_suite_runs_offline_with_the_fake_search(capsys):
    assert main(["--suite", "retrieval", "--size", "offline", "--fake"]) == 0
    out = capsys.readouterr().out
    assert "retrieval (offline): 37 of 37 case(s) run" in out
    assert "Did not pass" not in out


def test_the_report_has_every_measure_and_the_fake_search_is_perfect(capsys):
    main(["--suite", "retrieval", "--size", "offline", "--fake"])
    out = capsys.readouterr().out
    for name in ("precision", "mrr", "ndcg", "recall_at_3"):
        assert f"\n{name}\n  all" in out
        assert out.split(f"\n{name}\n")[1].splitlines()[0].endswith("mean 1")
    assert out.split("\nfalse_empty\n")[1].splitlines()[0].endswith("mean 0")


def test_a_search_that_finds_nothing_has_zero_recall_and_every_empty_answer_is_false(
    monkeypatch, capsys
):
    monkeypatch.setattr(
        run_retrieval,
        "build_search",
        lambda overrides=None: (lambda case: Outcome(), {}, {}),
    )
    main(
        ["--suite", "retrieval", "--size", "offline"], prepare_environment=lambda: None
    )
    out = capsys.readouterr().out

    def first_line(name):
        return out.split(f"\n{name}\n")[1].splitlines()[0]

    assert first_line("false_empty").endswith("mean 1")
    for name in ("mrr", "ndcg", "recall_at_3"):
        assert first_line(name).endswith("mean 0"), name


def test_a_search_that_finds_only_the_wrong_pages_is_a_miss_and_not_an_empty_answer(
    monkeypatch, capsys
):
    wrong = Outcome(hits=(Hit(title="zzz unrelated"),), similarities=(0.5,))
    monkeypatch.setattr(
        run_retrieval,
        "build_search",
        lambda overrides=None: (lambda case: wrong, {}, {}),
    )
    main(
        ["--suite", "retrieval", "--size", "offline"], prepare_environment=lambda: None
    )
    out = capsys.readouterr().out
    assert out.split("\nfalse_empty\n")[1].splitlines()[0].endswith("mean 0")
    assert out.split("\nrecall_at_3\n")[1].splitlines()[0].endswith("mean 0")


def test_the_plan_of_the_retrieval_suite_counts_all_six_evaluators(capsys):
    main(["--suite", "retrieval", "--size", "smoke", "--dry-run"])
    assert "at least 5, at most 35" in capsys.readouterr().out
    main(["--suite", "retrieval", "--size", "full", "--dry-run"])
    assert "at least 37, at most 259" in capsys.readouterr().out


def test_the_test_split_alone_can_be_run_with_the_fake_search(capsys):
    main(["--suite", "retrieval", "--size", "offline", "--split", "test", "--fake"])
    assert (
        "retrieval (offline, split test): 9 of 9 case(s) run" in capsys.readouterr().out
    )


def test_the_real_suite_reads_the_environment_and_goes_through_the_search_it_builds(
    monkeypatch, capsys
):
    monkeypatch.setattr(
        run_retrieval, "build_search", lambda overrides=None: (fake_search, {}, {})
    )
    prepared = []
    code = main(
        ["--suite", "retrieval", "--size", "offline"],
        prepare_environment=lambda: prepared.append(True),
    )
    assert code == 0 and prepared == [True]
    assert "37 of 37 case(s) run" in capsys.readouterr().out


def test_a_search_that_finds_nothing_is_a_finding_and_not_a_failure(
    monkeypatch, capsys
):
    monkeypatch.setattr(
        run_retrieval,
        "build_search",
        lambda overrides=None: (lambda case: Outcome(), {}, {}),
    )
    code = main(
        ["--suite", "retrieval", "--size", "offline"], prepare_environment=lambda: None
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "Did not pass hit (" in out and "ret-001" in out


def test_a_knowledge_base_that_is_down_stops_the_run_before_the_first_case(
    monkeypatch, capsys
):
    def down(overrides=None):
        raise ConnectionError("chroma is not running")

    monkeypatch.setattr(run_retrieval, "build_search", down)
    code = main(
        ["--suite", "retrieval", "--size", "offline"], prepare_environment=lambda: None
    )
    assert code == 2
    assert "Cannot start the run: ConnectionError: chroma is not running" in (
        capsys.readouterr().err
    )


def test_the_environment_reader_is_the_one_the_retrieval_runner_uses():
    import inspect

    default = inspect.signature(main).parameters["prepare_environment"].default
    assert default is run_retrieval._prepare_environment


def test_the_default_send_is_the_real_one():
    import inspect

    from evals.langsmith_run import send_experiment

    assert inspect.signature(main).parameters["send"].default is send_experiment
