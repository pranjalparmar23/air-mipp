"""Tests for evals.conventions: experiment names, tags, metadata, project and trace estimate."""

import dataclasses

import pytest

from app.observability import tracing
from evals import conventions as cv
from evals.conventions import (
    COUNT_KEYS,
    EVAL_PROJECT,
    EVAL_TRACES_PER_MONTH,
    EXPERIMENT_METADATA_KEYS,
    LABEL_KEYS,
    MAX_PREFIX_CHARS,
    SIZES,
    SUITES,
    ConventionError,
    TraceEstimate,
    budget_problems,
    estimate_traces,
    experiment_metadata,
    experiment_prefix,
    experiment_tags,
    require_eval_project,
    slugify,
)

MODEL = "openai/gpt-oss-120b"
LEAK = "jane.doe@gmail.com 98765 43210"


# ── The vocabulary ───────────────────────────────────────────


def test_the_label_shape_is_the_one_the_app_uses():
    assert cv._LABEL.pattern == tracing._SLUG.pattern


def test_suites_are_unique_labels():
    assert len(set(SUITES)) == len(SUITES)
    assert all(cv._LABEL.match(name) for name in SUITES)


def test_suites_cover_every_task_of_the_strategy_table():
    assert set(SUITES) == {
        "resume_parser",
        "ats",
        "skill_gap",
        "jd_analyzer",
        "retrieval",
        "answers",
        "roadmap",
        "interview",
        "evaluator",
        "recruiter",
        "fairness",
        "judge",
        "skills",
        "voice",
        "qa",
    }


def test_sizes_are_the_three_sizes_of_a_run():
    assert SIZES == ("offline", "smoke", "full")


def test_the_eval_share_of_the_month_is_the_one_in_the_split():
    assert EVAL_TRACES_PER_MONTH == 2_000


def test_metadata_keys_are_the_count_keys_and_the_label_keys():
    assert EXPERIMENT_METADATA_KEYS == frozenset(COUNT_KEYS + LABEL_KEYS)
    assert not set(COUNT_KEYS) & set(LABEL_KEYS)
    assert set(COUNT_KEYS) == {"set_version", "cases", "repeats"}


@pytest.mark.parametrize("key", ["dataset_version", "dataset_splits", "git"])
def test_the_keys_the_sdk_writes_itself_are_not_allowed(key):
    assert key not in EXPERIMENT_METADATA_KEYS
    with pytest.raises(ConventionError, match="is not allowed"):
        experiment_metadata({key: "x"})


def test_the_error_is_a_value_error():
    assert issubclass(ConventionError, ValueError)


# ── The project ──────────────────────────────────────────────


def test_experiments_go_to_staging():
    assert EVAL_PROJECT == "air-mipp-staging"
    assert cv.PRODUCTION_PROJECT == "air-mipp-production"
    assert EVAL_PROJECT != cv.PRODUCTION_PROJECT


@pytest.mark.parametrize("project", [None, "air-mipp-staging"])
def test_the_staging_project_is_accepted(project):
    assert require_eval_project(project) == "air-mipp-staging"


def test_the_default_is_staging():
    assert require_eval_project() == "air-mipp-staging"


def test_the_production_project_is_refused_by_name():
    with pytest.raises(ConventionError, match="never go to the production project"):
        require_eval_project("air-mipp-production")


@pytest.mark.parametrize(
    "project", ["air-mipp-development", "", "AIR-MIPP-STAGING", "something-else"]
)
def test_any_other_project_is_refused_and_staging_is_named(project):
    with pytest.raises(ConventionError, match="air-mipp-staging") as error:
        require_eval_project(project)
    assert "production" not in str(error.value)


# ── slugify ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, expected",
    [
        ("openai/gpt-oss-120b", "openai-gpt-oss-120b"),
        ("llama-3.3-70b-versatile", "llama-3.3-70b-versatile"),
        ("  Mixed CASE  ", "mixed-case"),
        ("a//b__c  d", "a-b-c-d"),
        ("-lead-and-trail-", "lead-and-trail"),
        (".dot.", "dot"),
        ("///", ""),
        ("", ""),
        ("v1.2", "v1.2"),
        ("a_b", "a-b"),
    ],
)
def test_slugify(text, expected):
    assert slugify(text) == expected


# ── experiment_prefix ────────────────────────────────────────


def test_a_prefix_has_suite_version_size_and_model():
    assert (
        experiment_prefix("fairness", size="smoke", set_version=1, model=MODEL)
        == "fairness-v1-smoke-openai-gpt-oss-120b"
    )


def test_a_prefix_without_a_model():
    assert (
        experiment_prefix("skills", size="offline", set_version=3)
        == "skills-v3-offline"
    )


def test_the_size_changes_the_prefix():
    smoke = experiment_prefix("roadmap", size="smoke", set_version=1)
    full = experiment_prefix("roadmap", size="full", set_version=1)
    assert smoke != full


def test_the_set_version_changes_the_prefix():
    one = experiment_prefix("roadmap", size="full", set_version=1)
    two = experiment_prefix("roadmap", size="full", set_version=2)
    assert (one, two) == ("roadmap-v1-full", "roadmap-v2-full")


@pytest.mark.parametrize("suite", SUITES)
def test_every_suite_makes_a_prefix_that_is_a_label(suite):
    name = experiment_prefix(suite, size="full", set_version=1, model=MODEL)
    assert cv._LABEL.match(name)
    assert name.startswith(f"{suite}-v1-full-")


def test_an_unknown_suite_is_refused_and_the_suites_are_listed():
    with pytest.raises(ConventionError, match="suite must be one of: resume_parser"):
        experiment_prefix("nope", size="full", set_version=1)


def test_an_unknown_size_is_refused_and_the_sizes_are_listed():
    with pytest.raises(
        ConventionError, match="size must be one of: offline, smoke, full"
    ):
        experiment_prefix("ats", size="huge", set_version=1)


@pytest.mark.parametrize("version", [0, -1, True, False, "1", 1.0, None])
def test_a_bad_set_version_is_refused(version):
    with pytest.raises(
        ConventionError, match="set_version must be a whole number of at least 1"
    ):
        experiment_prefix("ats", size="full", set_version=version)


@pytest.mark.parametrize("model", ["///", "  ", ""])
def test_a_model_with_nothing_to_put_in_a_name_is_refused(model):
    with pytest.raises(ConventionError, match="no letters or digits"):
        experiment_prefix("ats", size="full", set_version=1, model=model)


def test_a_name_of_exactly_the_limit_is_accepted():
    start = "fairness-v1-smoke-"
    model = "a" * (MAX_PREFIX_CHARS - len(start))
    name = experiment_prefix("fairness", size="smoke", set_version=1, model=model)
    assert len(name) == MAX_PREFIX_CHARS


def test_a_name_one_over_the_limit_is_refused_with_its_length():
    start = "fairness-v1-smoke-"
    model = "a" * (MAX_PREFIX_CHARS - len(start) + 1)
    with pytest.raises(ConventionError, match=r"is 65 characters; the limit is 64"):
        experiment_prefix("fairness", size="smoke", set_version=1, model=model)


def test_the_limit_is_64_characters():
    assert MAX_PREFIX_CHARS == 64


# ── experiment_tags ──────────────────────────────────────────


def test_the_tags_of_a_full_description():
    assert experiment_tags(
        "fairness",
        size="smoke",
        split="dev",
        model=MODEL,
        prompt_version="rubric-v1",
    ) == [
        "eval",
        "suite:fairness",
        "size:smoke",
        "split:dev",
        f"model:{MODEL}",
        "prompt:rubric-v1",
    ]


def test_the_tags_of_the_least_description():
    assert experiment_tags("skills", size="offline") == [
        "eval",
        "suite:skills",
        "size:offline",
    ]


@pytest.mark.parametrize("split", ["dev", "test"])
def test_a_split_tag_is_written_for_each_split(split):
    assert f"split:{split}" in experiment_tags("ats", size="full", split=split)


def test_an_empty_split_is_refused_not_skipped():
    with pytest.raises(ConventionError, match="split must be one of"):
        experiment_tags("ats", size="full", split="")


def test_an_unknown_split_is_refused():
    with pytest.raises(ConventionError, match="split must be one of: dev, test"):
        experiment_tags("ats", size="full", split="train")


def test_a_model_is_lower_cased_and_trimmed():
    tags = experiment_tags("ats", size="full", model="  OpenAI/GPT-OSS-120B ")
    assert f"model:{MODEL}" in tags


@pytest.mark.parametrize("model", ["has space", "", "a" * 65, "tab\there", 5, "x@y.z"])
def test_a_model_that_is_not_a_label_is_refused(model):
    with pytest.raises(ConventionError, match="model must be a short lower-case label"):
        experiment_tags("ats", size="full", model=model)


@pytest.mark.parametrize("prompt", ["two words", "", "a" * 65, 3])
def test_a_prompt_version_that_is_not_a_label_is_refused(prompt):
    with pytest.raises(ConventionError, match="prompt_version must be a short"):
        experiment_tags("ats", size="full", prompt_version=prompt)


def test_an_unknown_suite_or_size_is_refused_in_tags():
    with pytest.raises(ConventionError, match="suite"):
        experiment_tags("nope", size="full")
    with pytest.raises(ConventionError, match="size"):
        experiment_tags("ats", size="nope")


def test_the_model_and_prompt_tags_read_like_the_apps_own():
    config = tracing.build_run_config(
        "candidate",
        "ats",
        model=MODEL,
        prompt_version="rubric-v1",
        eval_run=True,
        environ={},
    )
    ours = experiment_tags("ats", size="full", model=MODEL, prompt_version="rubric-v1")
    shared = {"eval", f"model:{MODEL}", "prompt:rubric-v1"}
    assert shared <= set(config["tags"])
    assert shared <= set(ours)


def test_every_tag_is_short_and_has_no_spaces():
    tags = experiment_tags(
        "judge", size="smoke", split="test", model=MODEL, prompt_version="judge-v1"
    )
    assert all(" " not in tag and len(tag) <= 80 for tag in tags)


# ── experiment_metadata ──────────────────────────────────────


def test_every_allowed_key_is_accepted_with_a_good_value():
    items = {
        "suite": "fairness",
        "size": "smoke",
        "split": "dev",
        "dataset": "air-mipp-fairness-v1",
        "set_version": 1,
        "model": MODEL,
        "judge_model": "other/judge-model",
        "prompt_version": "rubric-v1",
        "rubric_version": "rubric-v1",
        "judge_prompt_version": "judge-v1",
        "git_sha": "3ece755",
        "cases": 20,
        "repeats": 2,
    }
    assert set(items) == EXPERIMENT_METADATA_KEYS
    assert experiment_metadata(items) == items


def test_an_empty_mapping_gives_an_empty_dict():
    assert experiment_metadata({}) == {}


def test_a_value_of_none_is_left_out():
    assert experiment_metadata({"model": None, "cases": 3, "split": None}) == {
        "cases": 3
    }


def test_a_label_value_is_lower_cased_and_trimmed():
    assert experiment_metadata({"model": " OpenAI/GPT "}) == {"model": "openai/gpt"}


def test_a_count_of_zero_is_kept():
    assert experiment_metadata({"cases": 0}) == {"cases": 0}


def test_the_result_is_a_new_dict():
    items = {"cases": 1}
    assert experiment_metadata(items) is not items


@pytest.mark.parametrize(
    "key", ["user", "name", "email", "resume", "notes", "Suite", ""]
)
def test_an_unknown_key_is_refused_and_named(key):
    with pytest.raises(ConventionError, match="is not allowed") as error:
        experiment_metadata({key: "ats"})
    assert repr(key) in str(error.value)


def test_an_unknown_key_refusal_never_repeats_the_value():
    with pytest.raises(ConventionError) as error:
        experiment_metadata({"user": LEAK})
    assert "jane" not in str(error.value) and "98765" not in str(error.value)


def test_an_unknown_key_is_refused_even_when_its_value_is_none():
    with pytest.raises(ConventionError, match="is not allowed"):
        experiment_metadata({"user": None})


@pytest.mark.parametrize("key", COUNT_KEYS)
@pytest.mark.parametrize("value", [-1, True, False, "3", 2.5, [1]])
def test_a_bad_count_is_refused(key, value):
    with pytest.raises(
        ConventionError, match=f"{key} must be a whole number of at least 0"
    ):
        experiment_metadata({key: value})


@pytest.mark.parametrize(
    "key", [key for key in LABEL_KEYS if key not in ("suite", "size", "split")]
)
@pytest.mark.parametrize("value", ["two words", "", 5, True, ["a"], LEAK, "a" * 65])
def test_a_label_key_refuses_free_text_and_other_types(key, value):
    with pytest.raises(
        ConventionError, match=f"{key} must be a short lower-case label"
    ):
        experiment_metadata({key: value})


@pytest.mark.parametrize(
    "key, value, text",
    [
        ("suite", "nope", "suite must be one of"),
        ("size", "huge", "size must be one of"),
        ("split", "train", "split must be one of: dev, test"),
    ],
)
def test_suite_size_and_split_must_come_from_their_lists(key, value, text):
    with pytest.raises(ConventionError, match=text):
        experiment_metadata({key: value})


def test_a_split_in_metadata_is_one_of_the_splits():
    assert experiment_metadata({"split": "test"}) == {"split": "test"}


@pytest.mark.parametrize("key", sorted(LABEL_KEYS))
def test_a_refusal_never_repeats_the_value(key):
    with pytest.raises(ConventionError) as error:
        experiment_metadata({key: LEAK})
    message = str(error.value)
    assert "jane" not in message and "98765" not in message and "@" not in message


def test_a_refusal_in_a_name_or_tag_never_repeats_the_value():
    for call in (
        lambda: experiment_tags("ats", size="full", model=LEAK),
        lambda: experiment_tags("ats", size="full", prompt_version=LEAK),
        lambda: experiment_prefix("ats", size="full", set_version=1, model="x" * 80),
    ):
        with pytest.raises(ConventionError) as error:
            call()
        assert "jane" not in str(error.value) and "xxxx" not in str(error.value)


# ── estimate_traces ──────────────────────────────────────────


def test_a_plain_run_costs_a_trace_for_each_case():
    assert estimate_traces(20) == TraceEstimate(lower=20, upper=20)


def test_repeats_multiply_both_figures():
    assert estimate_traces(10, repeats=3) == TraceEstimate(lower=30, upper=30)


def test_each_evaluator_may_add_a_trace_for_each_case():
    assert estimate_traces(10, evaluators=2) == TraceEstimate(lower=10, upper=30)


def test_repeats_and_evaluators_together():
    assert estimate_traces(10, repeats=2, evaluators=3) == TraceEstimate(
        lower=20, upper=80
    )


def test_no_cases_cost_nothing():
    assert estimate_traces(0, repeats=5, evaluators=5) == TraceEstimate(0, 0)


def test_the_estimate_is_frozen():
    estimate = estimate_traces(1)
    with pytest.raises(dataclasses.FrozenInstanceError):
        estimate.lower = 5


@pytest.mark.parametrize("cases", [-1, True, 2.0, "3", None])
def test_bad_cases_are_refused(cases):
    with pytest.raises(
        ConventionError, match="cases must be a whole number of at least 0"
    ):
        estimate_traces(cases)


@pytest.mark.parametrize("repeats", [0, -1, True, 1.5, None])
def test_bad_repeats_are_refused(repeats):
    with pytest.raises(
        ConventionError, match="repeats must be a whole number of at least 1"
    ):
        estimate_traces(5, repeats=repeats)


@pytest.mark.parametrize("evaluators", [-1, True, 1.5, None])
def test_bad_evaluators_are_refused(evaluators):
    with pytest.raises(
        ConventionError, match="evaluators must be a whole number of at least 0"
    ):
        estimate_traces(5, evaluators=evaluators)


def test_the_lower_figure_is_never_above_the_upper_one():
    for cases in (0, 1, 7):
        for repeats in (1, 2):
            for evaluators in (0, 1, 4):
                estimate = estimate_traces(
                    cases, repeats=repeats, evaluators=evaluators
                )
                assert estimate.lower <= estimate.upper


# ── budget_problems ──────────────────────────────────────────


def test_a_run_that_fits_has_no_problem():
    assert budget_problems(estimate_traces(100)) == []


def test_a_run_that_uses_the_whole_month_exactly_fits():
    assert budget_problems(TraceEstimate(0, EVAL_TRACES_PER_MONTH)) == []


def test_a_run_one_over_the_month_does_not_fit():
    assert budget_problems(TraceEstimate(0, EVAL_TRACES_PER_MONTH + 1)) != []


def test_what_is_already_used_is_taken_away():
    estimate = TraceEstimate(10, 100)
    assert budget_problems(estimate, used_this_month=1_900) == []
    assert budget_problems(estimate, used_this_month=1_901) != []


def test_the_problem_gives_both_figures_and_what_is_left():
    problems = budget_problems(TraceEstimate(lower=30, upper=90), used_this_month=1_950)
    assert problems == [
        "this run may use up to 90 traces (at least 30); "
        "50 of the 2000 traces set aside for eval runs this month are left"
    ]


def test_when_the_month_is_already_over_nothing_is_left():
    problems = budget_problems(estimate_traces(1), used_this_month=2_500)
    assert len(problems) == 1
    assert "0 of the 2000 traces" in problems[0]


def test_an_empty_run_fits_even_in_a_month_that_is_used_up():
    assert budget_problems(estimate_traces(0), used_this_month=2_500) == []


def test_the_run_is_checked_at_its_upper_figure():
    estimate = estimate_traces(1_000, evaluators=1)  # 1,000 to 2,000
    assert budget_problems(estimate, used_this_month=0) == []
    assert budget_problems(estimate, used_this_month=1) != []


def test_a_different_budget_can_be_given():
    estimate = estimate_traces(60)
    assert budget_problems(estimate, per_month=50) != []
    assert budget_problems(estimate, per_month=60) == []


def test_the_message_uses_the_budget_it_was_given():
    (message,) = budget_problems(estimate_traces(60), per_month=50)
    assert "of the 50 traces" in message


@pytest.mark.parametrize("used", [-1, True, 1.5, "0", None])
def test_a_bad_used_figure_is_refused(used):
    with pytest.raises(ConventionError, match="used_this_month must be a whole number"):
        budget_problems(estimate_traces(1), used_this_month=used)


@pytest.mark.parametrize("budget", [-1, True, 1.5, None])
def test_a_bad_budget_is_refused(budget):
    with pytest.raises(ConventionError, match="per_month must be a whole number"):
        budget_problems(estimate_traces(1), per_month=budget)
