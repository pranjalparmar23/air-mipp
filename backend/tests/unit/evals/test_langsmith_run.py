"""Tests for evals.langsmith_run: the client, the git information, matching examples, the
target, the feedback and `send_experiment`.

Nothing here contacts LangSmith. A fake client and a fake `evaluate` stand in for them, and the
fake `evaluate` behaves the way the pinned SDK does: one case at a time, an error in the target
is caught and the next example goes on. The last tests read the real SDK and are skipped when
it is not installed.
"""

import dataclasses
import importlib.util
import inspect
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import pytest

from evals import langsmith_run as lr
from evals.conventions import ConventionError
from evals.harness import Evaluator, Score, ScriptedTarget, StopRun, Suite
from evals.langsmith_run import (
    KEEP_GIT,
    SendError,
    api_key,
    build_eval_client,
    canonical,
    describe_send,
    feedback_for,
    jsonable,
    limited_git_info,
    make_evaluators,
    make_target,
    match_examples,
    reduced_git_info,
    require_anonymizer,
    send_experiment,
)
from tests.unit.evals._builders import retrieval_case

MODEL = "openai/gpt-oss-120b"


# ── Fakes ────────────────────────────────────────────────────


@dataclass(frozen=True)
class FakeCase:
    id: str
    query: str
    tags: tuple[str, ...] = ("technical",)
    split: str = "dev"


def inputs_of(case: FakeCase) -> dict[str, Any]:
    return {"query": case.query}


def cases_of(count: int) -> list[FakeCase]:
    return [FakeCase(f"ret-{n:03d}", f"question {n}") for n in range(1, count + 1)]


@dataclass
class FakeExample:
    id: str
    inputs: dict[str, Any]
    metadata: dict[str, Any] | None = None


def remote_of(cases: list[FakeCase]) -> list[FakeExample]:
    return [FakeExample(f"ex-{c.id}", inputs_of(c), {"case_id": c.id}) for c in cases]


class FakeClient:
    def __init__(self, remote, *, has=True, anonymizer=lambda value: value):
        self.remote = remote
        self.has = has
        self._anonymizer = anonymizer
        self.asked: list[tuple[str, str]] = []

    def has_dataset(self, *, dataset_name):
        self.asked.append(("has", dataset_name))
        return self.has

    def list_examples(self, *, dataset_name):
        self.asked.append(("list", dataset_name))
        return iter(self.remote)


@dataclass
class FakeResults:
    experiment_name: str


@dataclass
class FakeEnv:
    calls: list[Any] = field(default_factory=list)

    def get_git_info(self, remote="origin"):
        self.calls.append(remote)
        return {
            "remote_url": "https://example.test/repo.git",
            "commit": "abc123",
            "branch": "feature/x",
            "dirty": False,
            "author_name": "A Person",
            "author_email": "a.person@example.com",
            "repo_name": "air-mipp",
        }


class FakeEvaluate:
    """The part of the SDK's `evaluate` that matters here: one example at a time, an error in
    the target is caught and the next example goes on, then the evaluators are asked."""

    def __init__(self, env=None, name="fairness-v1-smoke-openai-gpt-oss-120b-1a2b3c4d"):
        self.env = env
        self.name = name
        self.kwargs: dict[str, Any] = {}
        self.errors: list[BaseException] = []
        self.feedback: list[tuple[str, list[dict]]] = []
        self.git_seen: Any = None

    def __call__(self, target, **kwargs):
        self.kwargs = kwargs
        if self.env is not None:
            self.git_seen = self.env.get_git_info()
        for example in kwargs["data"]:
            try:
                target(example.inputs)
            except Exception as error:  # the SDK logs it and goes on
                self.errors.append(error)
        for example in kwargs["data"]:
            for evaluator in kwargs["evaluators"]:
                result = evaluator(None, example)
                self.feedback.append((example.id, result["results"]))
        return FakeResults(self.name)


class FakeTraceable:
    def __init__(self):
        self.options: dict[str, Any] = {}

    def __call__(self, **options):
        self.options = options
        return lambda function: function


def passes(case, output):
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


def send(suite=None, cases=None, **overrides):
    """A send with every part faked. Returns the result and the fakes."""
    cases = cases if cases is not None else cases_of(3)
    env = FakeEnv()
    fake_evaluate = FakeEvaluate(env)
    fake_traceable = FakeTraceable()
    client = overrides.pop("client", FakeClient(remote_of(cases)))
    sleeps: list[float] = []
    arguments = dict(
        area="retrieval",
        set_version=1,
        size="smoke",
        split="dev",
        model=MODEL,
        traces_used=0,
        client=client,
        evaluate=fake_evaluate,
        traceable=fake_traceable,
        inputs_of=inputs_of,
        sleep=sleeps.append,
        env_module=env,
    )
    arguments.update(overrides)
    result = send_experiment(suite or make_suite(), cases, **arguments)
    return result, fake_evaluate, fake_traceable, client, env, sleeps


# ── The key and the client ───────────────────────────────────


def test_the_key_is_read_from_langsmith_api_key_first():
    env = {"LANGSMITH_API_KEY": "one", "LANGCHAIN_API_KEY": "two"}
    assert api_key(env) == "one"


def test_the_key_falls_back_to_langchain_api_key():
    assert api_key({"LANGCHAIN_API_KEY": "two"}) == "two"


def test_an_empty_key_is_skipped():
    assert api_key({"LANGSMITH_API_KEY": "", "LANGCHAIN_API_KEY": "two"}) == "two"


def test_no_key_is_a_refusal_that_names_the_variable():
    with pytest.raises(SendError, match="no LangSmith key: set LANGSMITH_API_KEY"):
        api_key({})


def test_the_key_is_read_from_the_real_environment_by_default(monkeypatch):
    monkeypatch.setenv("LANGSMITH_API_KEY", "from-env")
    assert api_key() == "from-env"


def test_the_refusal_never_contains_a_key():
    with pytest.raises(SendError) as error:
        api_key({"OTHER": "secret-value"})
    assert "secret-value" not in str(error.value)


def test_the_client_is_built_with_the_key_and_the_anonymizer(monkeypatch):
    masker = lambda value: value  # noqa: E731
    monkeypatch.setattr(lr, "build_anonymizer", lambda: masker)
    seen: dict[str, Any] = {}

    class Recorder:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    client = build_eval_client({"LANGSMITH_API_KEY": "k"}, client_class=Recorder)
    assert isinstance(client, Recorder)
    assert seen == {"api_key": "k", "anonymizer": masker}


def test_no_client_is_built_without_the_anonymizer(monkeypatch):
    monkeypatch.setattr(lr, "build_anonymizer", lambda: None)
    with pytest.raises(SendError, match="anonymizer is not available"):
        build_eval_client({"LANGSMITH_API_KEY": "k"}, client_class=object)


def test_the_key_is_checked_before_the_anonymizer(monkeypatch):
    monkeypatch.setattr(lr, "build_anonymizer", lambda: None)
    with pytest.raises(SendError, match="no LangSmith key"):
        build_eval_client({}, client_class=object)


def test_a_missing_package_is_a_refusal(monkeypatch):
    monkeypatch.setattr(lr, "build_anonymizer", lambda: (lambda value: value))
    monkeypatch.setitem(sys.modules, "langsmith", None)
    with pytest.raises(SendError, match="langsmith package is not installed"):
        build_eval_client({"LANGSMITH_API_KEY": "k"})


def test_a_client_with_an_anonymizer_is_accepted():
    require_anonymizer(FakeClient([]))


@pytest.mark.parametrize("client", [object(), FakeClient([], anonymizer=None)])
def test_a_client_without_an_anonymizer_is_refused(client):
    with pytest.raises(SendError, match="no anonymizer"):
        require_anonymizer(client)


# ── The git information ──────────────────────────────────────


def test_only_the_commit_the_branch_and_the_dirty_flag_are_kept():
    info = FakeEnv().get_git_info()
    assert reduced_git_info(info) == {
        "commit": "abc123",
        "branch": "feature/x",
        "dirty": False,
    }
    assert KEEP_GIT == ("commit", "branch", "dirty")


def test_no_author_and_no_remote_survive_the_reduction():
    kept = reduced_git_info(FakeEnv().get_git_info())
    assert not {"author_name", "author_email", "remote_url", "repo_name"} & set(kept)


@pytest.mark.parametrize("info", [None, {}])
def test_nothing_in_gives_nothing_out(info):
    assert reduced_git_info(info) == {}


def test_a_missing_key_is_left_out_not_filled_in():
    assert reduced_git_info({"commit": "abc"}) == {"commit": "abc"}


def test_a_value_of_none_is_kept_as_it_was_given():
    assert reduced_git_info({"commit": None, "branch": "x"}) == {
        "commit": None,
        "branch": "x",
    }


def test_the_sdk_function_is_replaced_inside_the_block_and_put_back_after():
    env = FakeEnv()
    original = env.get_git_info
    with limited_git_info(env):
        inside = env.get_git_info("upstream")
        assert env.get_git_info != original
    assert inside == {"commit": "abc123", "branch": "feature/x", "dirty": False}
    assert env.calls == ["upstream"]
    assert env.get_git_info == original


def test_the_function_is_put_back_when_the_block_raises():
    env = FakeEnv()
    original = env.get_git_info
    with pytest.raises(RuntimeError):
        with limited_git_info(env):
            raise RuntimeError("boom")
    assert env.get_git_info == original


# ── Matching the cases with LangSmith's examples ─────────────


def test_the_examples_come_back_in_the_order_of_the_cases_with_a_table_of_inputs():
    cases = cases_of(3)
    remote = list(reversed(remote_of(cases)))
    examples, table = match_examples(cases, remote, inputs_of)
    assert [e.id for e in examples] == ["ex-ret-001", "ex-ret-002", "ex-ret-003"]
    assert table[canonical({"query": "question 2"})] is cases[1]
    assert len(table) == 3


def test_examples_that_were_not_selected_are_ignored():
    cases = cases_of(3)
    examples, _ = match_examples(cases[:1], remote_of(cases), inputs_of)
    assert [e.id for e in examples] == ["ex-ret-001"]


def test_an_example_without_metadata_is_ignored():
    cases = cases_of(1)
    remote = remote_of(cases) + [FakeExample("stray", {"query": "x"}, None)]
    examples, _ = match_examples(cases, remote, inputs_of)
    assert len(examples) == 1


def test_two_cases_with_the_same_inputs_are_refused_and_named():
    cases = [FakeCase("ret-001", "same"), FakeCase("ret-002", "same")]
    with pytest.raises(SendError, match="same inputs as an earlier case: ret-002"):
        match_examples(cases, remote_of(cases), inputs_of)


def test_a_case_that_is_not_in_langsmith_is_refused_with_the_upload_hint():
    cases = cases_of(3)
    with pytest.raises(SendError, match="not in LangSmith: ret-003.*langsmith_upload"):
        match_examples(cases, remote_of(cases[:2]), inputs_of)


def test_a_case_that_is_in_langsmith_twice_is_refused():
    cases = cases_of(2)
    remote = remote_of(cases) + remote_of(cases[:1])
    with pytest.raises(SendError, match="in LangSmith twice: ret-001"):
        match_examples(cases, remote, inputs_of)


def test_a_case_whose_inputs_changed_is_refused_with_the_upload_hint():
    cases = cases_of(2)
    remote = remote_of(cases)
    remote[1].inputs = {"query": "an older wording"}
    with pytest.raises(SendError, match="inputs in LangSmith differ.*ret-002.*upload"):
        match_examples(cases, remote, inputs_of)


def test_a_long_list_of_ids_is_cut_after_five():
    cases = cases_of(8)
    with pytest.raises(SendError) as error:
        match_examples(cases, [], inputs_of)
    assert "ret-001, ret-002, ret-003, ret-004, ret-005 and 3 more" in str(error.value)


def test_a_list_of_exactly_five_ids_is_not_cut():
    cases = cases_of(5)
    with pytest.raises(SendError) as error:
        match_examples(cases, [], inputs_of)
    assert "and" not in str(error.value).split("LangSmith: ")[1].split(".")[0]


def test_inputs_are_compared_whatever_the_order_of_their_keys():
    assert canonical({"b": 1, "a": 2}) == canonical({"a": 2, "b": 1})


def test_different_inputs_have_different_keys():
    assert canonical({"a": 1}) != canonical({"a": 2})


def test_inputs_that_differ_only_in_case_are_different():
    assert canonical({"a": "X"}) != canonical({"a": "x"})


def test_the_key_keeps_non_ascii_text_as_it_is():
    assert "é" in canonical({"a": "é"})


def test_the_default_inputs_are_the_ones_the_upload_writes():
    from evals.langsmith_upload import build_example

    case = retrieval_case("ret-001")
    assert lr.default_inputs_of(case) == build_example(case)["inputs"]
    assert lr.default_inputs_of(case)["query"] == "dynamic programming"


# ── What goes to LangSmith ───────────────────────────────────


@dataclass
class Box:
    value: int
    names: list[str]


def test_jsonable_turns_a_dataclass_into_a_dict():
    assert jsonable(Box(1, ["a"])) == {"value": 1, "names": ["a"]}


def test_jsonable_turns_a_model_into_a_dict():
    case = retrieval_case("ret-001")
    out = jsonable(case)
    assert out["id"] == "ret-001" and out["added"] == "2026-11-23"


def test_jsonable_keeps_plain_values_and_nests():
    assert jsonable({"a": [1, 2.5, None, True], "b": {"c": "d"}}) == {
        "a": [1, 2.5, None, True],
        "b": {"c": "d"},
    }


def test_jsonable_gives_an_unknown_object_as_text():
    class Odd:
        def __repr__(self):
            return "<odd>"

        def __str__(self):
            return "odd-as-str"

    assert jsonable({"x": Odd()}) == {"x": "<odd>"}


def test_a_dataclass_class_is_not_turned_into_a_dict():
    assert jsonable({"x": Box}) == {"x": repr(Box)}


def test_a_value_and_a_verdict_are_two_results():
    assert feedback_for("grade", Score(value=0.5, passed=True)) == [
        {"key": "grade", "score": 0.5},
        {"key": "grade.passed", "score": 1.0},
    ]


def test_a_failed_verdict_is_zero():
    assert feedback_for("grade", Score(value=0.5, passed=False))[1]["score"] == 0.0


def test_a_value_alone_is_one_result():
    assert feedback_for("grade", Score(value=0.0)) == [{"key": "grade", "score": 0.0}]


@pytest.mark.parametrize("passed, score", [(True, 1.0), (False, 0.0)])
def test_a_verdict_alone_is_one_result_under_the_name(passed, score):
    assert feedback_for("rule", Score(passed=passed)) == [
        {"key": "rule", "score": score}
    ]


def test_a_note_alone_is_no_verdict_with_the_note_as_the_comment():
    assert feedback_for("rule", Score(note="evaluator raised KeyError")) == [
        {"key": "rule", "value": "no verdict", "comment": "evaluator raised KeyError"}
    ]


def test_a_score_with_nothing_gives_no_feedback():
    assert feedback_for("rule", Score()) == []


def test_a_note_becomes_the_comment_of_the_first_result():
    results = feedback_for("grade", Score(value=1.0, passed=True, note="why"))
    assert results[0]["comment"] == "why"
    assert "comment" not in results[1]


def test_no_comment_is_written_without_a_note():
    assert "comment" not in feedback_for("grade", Score(value=1.0))[0]


# ── The target and the evaluators ────────────────────────────


def runner_for(suite=None, cases=None, outputs=None):
    cases = cases or cases_of(4)
    target = ScriptedTarget(outputs or {c.id: f"out {c.id}" for c in cases})
    suite = dataclasses.replace(suite or model_suite(), target=target)
    sleeps: list[float] = []
    run = lr.Run(suite, size="smoke", split="dev", sleep=sleeps.append)
    _, table = match_examples(cases, remote_of(cases), inputs_of)
    return run, table, cases, target, suite


def test_the_target_runs_the_case_for_its_inputs_and_returns_the_output():
    run, table, cases, target, _ = runner_for()
    traceable = FakeTraceable()
    fn = make_target(run, table, tags=["eval", "suite:fairness"], traceable=traceable)
    assert fn({"query": "question 2"}) == {"output": "out ret-002"}
    assert target.calls == ["ret-002"]
    assert "ret-002" in run.outcomes


def test_the_target_is_traced_under_its_name_with_the_tags():
    run, table, *_ = runner_for()
    traceable = FakeTraceable()
    make_target(run, table, tags=("eval", "size:smoke"), traceable=traceable)
    assert traceable.options == {"name": "target", "tags": ["eval", "size:smoke"]}


def test_the_output_is_made_into_plain_values():
    run, table, cases, *_ = runner_for(outputs={"ret-001": Box(1, ["a"])})
    fn = make_target(run, table, tags=[], traceable=FakeTraceable())
    assert fn({"query": "question 1"}) == {"output": {"value": 1, "names": ["a"]}}


def test_inputs_that_were_not_selected_are_an_error():
    run, table, *_ = runner_for()
    fn = make_target(run, table, tags=[], traceable=FakeTraceable())
    with pytest.raises(RuntimeError, match="not selected"):
        fn({"query": "something else"})


def test_a_stop_is_raised_for_the_case_that_stopped_the_run_and_for_every_later_one():
    run, table, cases, target, _ = runner_for(outputs={"ret-001": StopRun("429")})
    fn = make_target(run, table, tags=[], traceable=FakeTraceable())
    with pytest.raises(StopRun, match="429"):
        fn({"query": "question 1"})
    with pytest.raises(StopRun, match="429"):
        fn({"query": "question 2"})
    assert target.calls == ["ret-001"]


def test_a_target_error_is_raised_with_its_reason():
    run, table, *_ = runner_for(outputs={"ret-001": ValueError("bad answer")})
    fn = make_target(run, table, tags=[], traceable=FakeTraceable())
    with pytest.raises(RuntimeError, match="ValueError: bad answer"):
        fn({"query": "question 1"})


def test_one_evaluator_is_made_for_each_evaluator_of_the_suite():
    suite = model_suite(evaluators=(Evaluator("a", passes), Evaluator("b", passes)))
    run, table, *_ = runner_for(suite)
    functions = make_evaluators(suite, run, table)
    assert [f.__name__ for f in functions] == ["a", "b"]


def test_an_evaluator_reports_the_score_the_run_already_has():
    def grade(case, output):
        return Score(value=0.5, passed=True, note="ok")

    suite = model_suite(evaluators=(Evaluator("grade", grade),))
    run, table, cases, *_ = runner_for(suite)
    fn = make_target(run, table, tags=[], traceable=FakeTraceable())
    fn({"query": "question 1"})
    (report_score,) = make_evaluators(suite, run, table)
    result = report_score(None, FakeExample("x", {"query": "question 1"}))
    assert result == {
        "results": [
            {"key": "grade", "score": 0.5, "comment": "ok"},
            {"key": "grade.passed", "score": 1.0},
        ]
    }


def test_an_evaluator_does_not_score_again():
    calls = []

    def counted(case, output):
        calls.append(case.id)
        return Score(passed=True)

    suite = model_suite(evaluators=(Evaluator("c", counted),))
    run, table, *_ = runner_for(suite)
    make_target(run, table, tags=[], traceable=FakeTraceable())({"query": "question 1"})
    (report_score,) = make_evaluators(suite, run, table)
    for _ in range(3):
        report_score(None, FakeExample("x", {"query": "question 1"}))
    assert calls == ["ret-001"]


@pytest.mark.parametrize("query", ["question 3", "unknown"])
def test_an_evaluator_has_nothing_to_say_for_a_case_that_was_not_run(query):
    suite = model_suite()
    run, table, *_ = runner_for(suite)
    (report_score,) = make_evaluators(suite, run, table)
    assert report_score(None, FakeExample("x", {"query": query})) == {"results": []}


def test_an_evaluator_has_nothing_to_say_for_a_case_in_error():
    suite = model_suite()
    run, table, *_ = runner_for(suite, outputs={"ret-001": ValueError("x")})
    fn = make_target(run, table, tags=[], traceable=FakeTraceable())
    with pytest.raises(RuntimeError):
        fn({"query": "question 1"})
    (report_score,) = make_evaluators(suite, run, table)
    assert report_score(None, FakeExample("x", {"query": "question 1"})) == {
        "results": []
    }


# ── send_experiment ──────────────────────────────────────────


def test_a_run_is_sent_with_the_conventions_and_comes_back_as_a_report():
    result, fake_evaluate, traceable, client, env, _ = send()
    kwargs = fake_evaluate.kwargs
    assert kwargs["experiment_prefix"] == "retrieval-v1-smoke-openai-gpt-oss-120b"
    assert kwargs["metadata"] == {
        "suite": "retrieval",
        "size": "smoke",
        "split": "dev",
        "dataset": "air-mipp-retrieval-v1",
        "set_version": 1,
        "model": MODEL,
        "cases": 3,
        "repeats": 1,
    }
    assert kwargs["max_concurrency"] == 0
    assert kwargs["client"] is client
    assert [e.id for e in kwargs["data"]] == ["ex-ret-001", "ex-ret-002", "ex-ret-003"]
    assert len(kwargs["evaluators"]) == 1
    assert traceable.options["tags"] == [
        "eval",
        "suite:retrieval",
        "size:smoke",
        "split:dev",
        f"model:{MODEL}",
    ]
    assert result.report.ok
    assert result.experiment == fake_evaluate.name
    assert result.dataset == "air-mipp-retrieval-v1"
    assert (result.estimate.lower, result.estimate.upper) == (3, 6)
    assert client.asked == [
        ("has", "air-mipp-retrieval-v1"),
        ("list", "air-mipp-retrieval-v1"),
    ]


def test_the_prompt_version_goes_into_the_tags_and_the_metadata():
    _, fake_evaluate, traceable, *_ = send(prompt_version="rubric-v1")
    assert "prompt:rubric-v1" in traceable.options["tags"]
    assert fake_evaluate.kwargs["metadata"]["prompt_version"] == "rubric-v1"


def test_a_run_with_no_split_or_model_leaves_them_out():
    _, fake_evaluate, traceable, *_ = send(split=None, model=None, size="offline")
    assert fake_evaluate.kwargs["experiment_prefix"] == "retrieval-v1-offline"
    assert "split" not in fake_evaluate.kwargs["metadata"]
    assert "model" not in fake_evaluate.kwargs["metadata"]
    assert traceable.options["tags"] == ["eval", "suite:retrieval", "size:offline"]


def test_the_git_information_is_reduced_while_the_experiment_runs_and_put_back_after():
    _, fake_evaluate, _, _, env, _ = send()
    assert fake_evaluate.git_seen == {
        "commit": "abc123",
        "branch": "feature/x",
        "dirty": False,
    }
    assert "author_email" in env.get_git_info()


def test_the_git_information_is_put_back_when_the_experiment_fails():
    env = FakeEnv()

    def failing(target, **kwargs):
        raise RuntimeError("network down")

    with pytest.raises(RuntimeError, match="network down"):
        send(evaluate=failing, env_module=env)
    assert "author_email" in env.get_git_info()


def test_the_experiment_name_falls_back_to_the_prefix():
    class Bare:
        pass

    result, *_ = send(evaluate=lambda target, **kwargs: Bare())
    assert result.experiment == "retrieval-v1-smoke-openai-gpt-oss-120b"


def test_a_suite_with_no_evaluators_can_be_sent():
    result, fake_evaluate, *_ = send(make_suite(evaluators=()))
    assert fake_evaluate.kwargs["evaluators"] == []
    assert result.estimate.upper == 3


def test_every_evaluator_adds_to_the_upper_estimate():
    suite = make_suite(evaluators=(Evaluator("a", passes), Evaluator("b", passes)))
    result, *_ = send(suite)
    assert (result.estimate.lower, result.estimate.upper) == (3, 9)


def test_feedback_is_sent_for_each_scored_case():
    _, fake_evaluate, *_ = send()
    assert [example for example, _ in fake_evaluate.feedback] == [
        "ex-ret-001",
        "ex-ret-002",
        "ex-ret-003",
    ]
    assert fake_evaluate.feedback[0][1] == [
        {"key": "rule", "score": 1.0},
        {"key": "rule.passed", "score": 1.0},
    ]


def test_a_stop_ends_the_run_and_later_cases_do_not_call_the_target():
    target = ScriptedTarget({"ret-001": "a", "ret-002": StopRun("429 from the model")})
    suite = dataclasses.replace(model_suite(), target=target)
    result, fake_evaluate, *_ = send(suite, cases_of(5))
    assert target.calls == ["ret-001", "ret-002"]
    assert result.report.partial and not result.report.ok
    assert result.report.stopped == "429 from the model"
    assert result.report.not_run == ("ret-002", "ret-003", "ret-004", "ret-005")
    assert len(fake_evaluate.errors) == 4
    assert all(isinstance(e, StopRun) for e in fake_evaluate.errors)


def test_failures_in_a_row_end_the_run_here_too():
    bad = RuntimeError("no")
    target = ScriptedTarget({f"ret-00{n}": bad for n in range(1, 6)})
    suite = dataclasses.replace(model_suite(), target=target)
    result, *_ = send(suite, cases_of(5))
    assert target.calls == ["ret-001", "ret-002", "ret-003"]
    assert result.report.stopped == "3 unusable answers in a row"
    assert result.report.not_run == ("ret-004", "ret-005")


def test_the_cases_are_paced_with_the_given_sleep():
    suite = dataclasses.replace(
        model_suite(), target=ScriptedTarget({c.id: "x" for c in cases_of(3)})
    )
    *_, sleeps = send(suite, cases_of(3))
    assert sleeps == [2.0, 2.0]


def test_the_budget_is_checked_before_anything_else_is_touched(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("no client may be built")

    monkeypatch.setattr(lr, "build_eval_client", forbidden)
    with pytest.raises(SendError, match="may use up to 6 traces.*0 of the 2000"):
        send(client=None, traces_used=2_000)


def test_a_run_that_just_fits_is_sent():
    result, *_ = send(traces_used=2_000 - 6)
    assert result.report.ok


def test_a_run_one_trace_over_is_refused():
    with pytest.raises(SendError, match="may use up to 6 traces"):
        send(traces_used=2_000 - 5)


def test_a_bad_label_is_refused_before_the_budget_is_looked_at():
    with pytest.raises(ConventionError, match="model must be a short lower-case label"):
        send(model="has space", traces_used=10**6)


def test_a_bad_size_is_refused():
    with pytest.raises(ConventionError, match="size must be one of"):
        send(size="huge")


def test_a_client_without_an_anonymizer_is_refused_and_nothing_is_sent():
    client = FakeClient(remote_of(cases_of(3)), anonymizer=None)
    fake_evaluate = FakeEvaluate()
    with pytest.raises(SendError, match="no anonymizer"):
        send(client=client, evaluate=fake_evaluate)
    assert fake_evaluate.kwargs == {} and client.asked == []


def test_a_dataset_that_is_not_in_langsmith_is_refused_with_the_upload_hint():
    client = FakeClient([], has=False)
    with pytest.raises(
        SendError, match="air-mipp-retrieval-v1 is not in LangSmith.*upload"
    ):
        send(client=client)
    assert client.asked == [("has", "air-mipp-retrieval-v1")]


def test_an_out_of_date_dataset_is_refused_and_nothing_is_sent():
    cases = cases_of(3)
    remote = remote_of(cases)
    remote[0].inputs = {"query": "old"}
    fake_evaluate = FakeEvaluate()
    with pytest.raises(SendError, match="differ from the file"):
        send(client=FakeClient(remote), evaluate=fake_evaluate)
    assert fake_evaluate.kwargs == {}


def test_without_a_client_one_is_built_from_the_environment(monkeypatch):
    built = FakeClient(remote_of(cases_of(3)))
    seen = []
    monkeypatch.setattr(
        lr, "build_eval_client", lambda environ=None: seen.append(environ) or built
    )
    environ = {"LANGSMITH_API_KEY": "k"}
    result, _, _, client, *_ = send(client=None, environ=environ)
    assert seen == [environ]
    assert result.report.ok


def test_the_number_of_traces_used_has_no_default():
    parameter = inspect.signature(send_experiment).parameters["traces_used"]
    assert parameter.default is inspect.Parameter.empty
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY


def test_the_sdk_defaults_are_the_real_ones():
    parameters = inspect.signature(send_experiment).parameters
    assert parameters["evaluate"].default is None
    assert parameters["traceable"].default is None
    assert parameters["client"].default is None


def test_the_message_after_a_send_says_to_read_the_usage_page():
    result, *_ = send()
    text = describe_send(result)
    assert (
        "Experiment " + result.experiment + " on the dataset air-mipp-retrieval-v1."
        in text
    )
    assert "should have cost between 3 and 6 traces" in text
    assert "Usage page" in text


# ── The real SDK (skipped when it is not installed) ──────────

needs_sdk = pytest.mark.skipif(
    importlib.util.find_spec("langsmith") is None,
    reason="the langsmith package is not installed",
)


@needs_sdk
def test_the_pinned_evaluate_takes_what_we_pass_and_has_no_tags():
    from langsmith.evaluation import evaluate

    parameters = set(inspect.signature(evaluate).parameters)
    assert {
        "target",
        "data",
        "evaluators",
        "metadata",
        "experiment_prefix",
        "max_concurrency",
        "client",
    } <= parameters
    # P10-18: if a newer SDK adds `tags`, read Decision 2 again before using it.
    assert "tags" not in parameters


@needs_sdk
def test_the_sdk_reads_git_information_through_the_module_we_replace():
    from langsmith import env
    from langsmith.evaluation import _runner

    assert _runner.ls_env is env
    assert callable(env.get_git_info)


@needs_sdk
def test_the_real_git_function_is_reduced_and_put_back():
    from langsmith import env

    real = env.get_git_info
    with limited_git_info():
        inside = env.get_git_info()
    assert set(inside) <= set(KEEP_GIT)
    assert env.get_git_info is real


@needs_sdk
def test_the_real_client_keeps_its_anonymizer_where_we_look():
    from langsmith import Client

    masker = lambda value: value  # noqa: E731
    client = Client(
        api_key="test-key",
        anonymizer=masker,
        auto_batch_tracing=False,
        api_url="http://127.0.0.1:9",
    )
    require_anonymizer(client)
    bare = Client(
        api_key="test-key", auto_batch_tracing=False, api_url="http://127.0.0.1:9"
    )
    with pytest.raises(SendError):
        require_anonymizer(bare)


@needs_sdk
def test_the_real_anonymizer_masks_an_email_and_a_phone_number():
    from app.observability.tracing import build_anonymizer

    masked = build_anonymizer()({"text": "write to jane.doe@gmail.com or 98765 43210"})
    assert "jane.doe" not in str(masked) and "98765" not in str(masked)


@needs_sdk
def test_our_target_is_a_traceable_function_for_the_sdk():
    from langsmith import run_helpers
    from langsmith import traceable as real_traceable

    run, table, *_ = runner_for()
    fn = make_target(run, table, tags=["eval"], traceable=real_traceable)
    assert run_helpers.is_traceable_function(fn)


def _real_run_and_example(inputs, outputs):
    from langsmith import schemas

    now = datetime.now(timezone.utc)
    run = schemas.Run(
        id=uuid.uuid4(),
        name="target",
        start_time=now,
        run_type="chain",
        trace_id=uuid.uuid4(),
        dotted_order="x",
        inputs=inputs,
        outputs=outputs,
    )
    example = schemas.Example(
        id=uuid.uuid4(), dataset_id=uuid.uuid4(), inputs=inputs, created_at=now
    )
    return run, example


@needs_sdk
def test_the_sdk_accepts_the_feedback_shapes_we_return():
    from langsmith.evaluation import run_evaluator

    suite = model_suite(
        evaluators=(
            Evaluator("both", lambda c, o: Score(value=0.5, passed=True, note="n")),
            Evaluator("verdict", lambda c, o: Score(passed=False)),
            Evaluator("note", lambda c, o: Score(note="why")),
            Evaluator("nothing", lambda c, o: Score()),
        )
    )
    run, table, *_ = runner_for(suite)
    make_target(run, table, tags=[], traceable=FakeTraceable())({"query": "question 1"})
    sdk_run, example = _real_run_and_example({"query": "question 1"}, {"output": "o"})
    seen = {}
    for function in make_evaluators(suite, run, table):
        result = run_evaluator(function).evaluate_run(sdk_run, example)
        seen[function.__name__] = [
            (r.key, r.score, r.value, r.comment) for r in result["results"]
        ]
    assert seen == {
        "both": [("both", 0.5, None, "n"), ("both.passed", 1.0, None, None)],
        "verdict": [("verdict", 0.0, None, None)],
        "note": [("note", None, "no verdict", "why")],
        "nothing": [],
    }
