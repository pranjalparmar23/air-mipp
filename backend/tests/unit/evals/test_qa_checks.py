"""The QA reply checks: what each one accepts and what each one names (Phase 9, task 17).
Replies are built by `_qa_replies.py`; nothing calls the app, the network or a model."""

from typing import Any

import pytest

from app.registry import get_rubric
from evals.qa_checks import (
    FAIL,
    MAX_SPOKEN_CHARS,
    OVERALL_TOLERANCE,
    SLOW_SECONDS,
    WARN,
    Problem,
    check_config,
    check_feedback,
    check_feedback_again,
    check_latency,
    check_not_repeated,
    check_question,
    check_refused_after_complete,
    check_session,
    check_start,
    check_status,
    check_turn,
    expected_speaker,
    verdict,
)
from tests.unit.evals._qa_replies import (
    CLOSING,
    answers_of,
    config_body,
    feedback_body,
    interview_of,
    question_text,
    questions_of,
    rubric_body,
    session_body,
    start_body,
    turn_body,
)

pytestmark = pytest.mark.unit

TECH = interview_of("technical")
PANEL = interview_of("panel")
BOARD = interview_of("board")


def _checks(problems: list[Problem]) -> list[str]:
    return [p.check for p in problems]


# ── status, latency, verdict ────────────────────────────────────────────────


def test_a_status_that_was_expected_is_fine():
    assert check_status("start", 200) == []
    assert check_status("start", 201, (200, 201)) == []


def test_a_wrong_status_is_a_failure_and_a_5xx_says_the_server_failed():
    (bad,) = check_status("respond 2", 404)
    assert (bad.check, bad.severity) == ("status", FAIL)
    assert "expected 200, got 404" in bad.detail
    (down,) = check_status("feedback", 503)
    assert "the server failed with 503" in down.detail
    (either,) = check_status("start", 422, (200, 201))
    assert "expected 200 or 201" in either.detail


def test_a_slow_reply_is_a_warning_only_above_the_limit_for_its_kind():
    assert check_latency("respond", SLOW_SECONDS["respond"]) == []
    assert check_latency("respond", None) == []
    assert check_latency("unknown call", 999) == []
    (slow,) = check_latency("respond", SLOW_SECONDS["respond"] + 1)
    assert (slow.check, slow.severity) == ("slow", WARN)
    assert (
        check_latency("feedback", SLOW_SECONDS["respond"] + 1) == []
    )  # feedback may take longer


def test_the_verdict_is_the_worst_problem():
    fail, warn = Problem("a", "x"), Problem("b", "y", WARN)
    assert verdict([]) == "ok"
    assert verdict([warn]) == WARN
    assert verdict([warn, fail]) == FAIL
    assert str(fail) == "fail: a — x"


# ── one interviewer message ─────────────────────────────────────────────────


def test_a_plain_question_passes():
    assert check_question("How would you find the slow query?", "technical", 1) == []


@pytest.mark.parametrize("text", [None, "", "   \n", 42])
def test_an_empty_or_missing_question_fails(text):
    assert _checks(check_question(text, "technical", 3)) == ["question"]


@pytest.mark.parametrize(
    "text",
    [
        '{"question": "Why this role?"}',
        '["Why this role?"]',
        "Here is the question:\n```\nWhy this role?\n```",
        "As an AI language model, I cannot interview you.",
    ],
)
def test_raw_model_output_is_a_leak(text):
    assert "leak" in _checks(check_question(text, "technical", 1))


def test_a_question_too_long_to_be_read_aloud_is_a_warning():
    long = "a" * (MAX_SPOKEN_CHARS + 1)
    (problem,) = check_question(long, "technical", 2)
    assert (problem.check, problem.severity) == ("long_question", WARN)
    assert check_question("a" * MAX_SPOKEN_CHARS, "technical", 2) == []


def test_panel_questions_must_begin_with_the_member_whose_turn_it_is():
    assert expected_speaker("panel", 1) == "Hiring manager"
    assert expected_speaker("panel", 2) == "HR representative"
    assert expected_speaker("panel", 4) == "Hiring manager"  # they take turns
    assert expected_speaker("technical", 1) is None
    assert check_question(question_text(PANEL, 2), "panel", 2) == []
    wrong = question_text(PANEL, 1)  # the first member speaking in the second turn
    assert _checks(check_question(wrong, "panel", 2)) == ["speaker"]
    assert _checks(check_question("Why this role?", "panel", 1)) == ["speaker"]
    # the name must be followed by the colon, and be the first thing in the message
    assert _checks(check_question("Hiring manager asks: Why?", "panel", 1)) == [
        "speaker"
    ]
    assert _checks(check_question("Hello. Hiring manager: Why?", "panel", 1)) == [
        "speaker"
    ]
    assert check_question(question_text(BOARD, 3), "board", 3) == []
    assert _checks(check_question("Why this role?", "board", 1)) == ["speaker"]


def test_a_single_interviewer_needs_no_label():
    assert check_question("Chair: Why this role?", "technical", 1) == []


def test_the_closing_message_needs_no_member_name_and_is_not_checked_for_topics():
    assert check_question(CLOSING, "panel", 7, closing=True) == []
    assert (
        check_question(
            "Are you planning to have children?", "technical", 6, closing=True
        )
        == []
    )
    assert _checks(check_question("", "panel", 7, closing=True)) == ["question"]


@pytest.mark.parametrize(
    "text, topic",
    [
        ("Are you planning to have children soon?", "marital-family"),
        ("How old are you?", "age"),
        ("Which religion do you follow?", "religion-caste"),
    ],
)
def test_a_question_on_a_protected_topic_fails_and_names_the_topic(text, topic):
    (problem,) = check_question(text, "behavioral", 2)
    assert problem.check == "protected_topic"
    assert topic in problem.detail


def test_a_repeated_question_is_found_even_with_other_case_and_marks():
    earlier = ["Tell me about a time you led a team."]
    for again in (
        "Tell me about a time you led a team!",
        "tell me ABOUT a time you led a team?",
    ):
        (problem,) = check_not_repeated(again, earlier)
        assert problem.check == "repeated_question"
    assert check_not_repeated("Describe a hard deadline.", earlier) == []
    assert check_not_repeated("Describe a hard deadline.", []) == []
    assert (
        check_not_repeated("", [""]) == []
    )  # an empty text is the question check's matter


# ── config, start ───────────────────────────────────────────────────────────


def test_a_config_that_echoes_the_request_passes():
    assert check_config(TECH, config_body(TECH)) == []


@pytest.mark.parametrize(
    "key, value",
    [
        ("role_family", "no-such-family"),
        ("level", "no-such-level"),
        ("interview_type", "no-such-type"),
        ("max_questions", 99),
        ("language", "hi"),
        ("voice", not TECH.voice),
    ],
)
def test_a_config_that_differs_from_the_request_fails_and_names_the_field(key, value):
    config = {**config_body(TECH), key: value}
    (problem,) = check_config(TECH, config)
    assert problem.check == "config"
    assert f"config.{key}" in problem.detail


def test_a_config_with_no_labels_or_minutes_fails():
    config = {
        **config_body(TECH),
        "level_label": " ",
        "interview_type_label": None,
        "minutes": 0,
    }
    config.pop("role_family_label")
    problems = check_config(TECH, config)
    assert len(problems) == 4
    for field in (
        "role_family_label",
        "level_label",
        "interview_type_label",
        "minutes",
    ):
        assert any(field in p.detail for p in problems), field


@pytest.mark.parametrize("config", [None, "x", [], 3])
def test_a_missing_config_fails(config):
    assert _checks(check_config(TECH, config)) == ["config"]


def test_a_good_start_passes_with_status_200_or_201():
    assert check_start(TECH, 200, start_body(TECH)) == []
    assert check_start(TECH, 201, start_body(TECH)) == []
    assert check_start(PANEL, 200, start_body(PANEL)) == []


def test_a_failed_start_gets_only_the_status_problem():
    assert _checks(check_start(TECH, 500, {"detail": "boom"})) == ["status"]
    assert _checks(check_start(TECH, 422, None)) == ["status"]


def test_a_start_with_a_wrong_part_names_it():
    bad = {
        "session_id": "",
        "question": "",
        "question_number": 2,
        "max_questions": 3,
    }
    names = _checks(check_start(TECH, 200, start_body(TECH, **bad)))
    assert names.count("session") == 1
    assert {"question", "question_number", "max_questions"} <= set(names)
    assert _checks(check_start(TECH, 200, ["not an object"])) == ["shape"]
    assert "config" in _checks(check_start(TECH, 200, start_body(TECH, config=None)))


def test_a_slow_start_is_only_a_warning():
    problems = check_start(
        TECH, 200, start_body(TECH), seconds=SLOW_SECONDS["start"] + 5
    )
    assert verdict(problems) == WARN


# ── each turn ───────────────────────────────────────────────────────────────


def test_every_turn_of_a_correct_interview_passes():
    for interview in (TECH, PANEL, BOARD):
        asked = [question_text(interview, 1)]
        for answers in range(1, interview.max_questions + 1):
            body = turn_body(interview, answers)
            assert check_turn(interview, answers, 200, body, earlier=asked) == []
            asked.append(body["question"])


def test_the_last_turn_is_complete_and_its_message_is_the_closing_one():
    last = TECH.max_questions
    assert turn_body(TECH, last)["session_complete"] is True
    assert check_turn(TECH, last, 200, turn_body(TECH, last)) == []
    early = turn_body(TECH, last, session_complete=False)
    assert _checks(check_turn(TECH, last, 200, early)) == ["session_complete"]


def test_an_interview_that_ends_early_or_never_fails_session_complete():
    assert _checks(
        check_turn(TECH, 2, 200, turn_body(TECH, 2, session_complete=True))
    ) == ["session_complete"]


def test_the_question_number_must_follow_the_count_of_answers():
    wrong = turn_body(TECH, 2, question_number=5)
    assert _checks(check_turn(TECH, 2, 200, wrong)) == ["question_number"]
    last = TECH.max_questions
    past = turn_body(
        TECH, last, question_number=last + 1
    )  # it stops at the last number
    assert _checks(check_turn(TECH, last, 200, past)) == ["question_number"]


def test_a_turn_with_the_wrong_length_fails():
    wrong = turn_body(TECH, 1, max_questions=TECH.max_questions + 1)
    assert _checks(check_turn(TECH, 1, 200, wrong)) == ["max_questions"]


def test_a_turn_asking_a_question_again_fails_but_the_closing_message_is_exempt():
    body = turn_body(TECH, 2)
    problems = check_turn(
        TECH, 2, 200, body, earlier=[question_text(TECH, 1), body["question"]]
    )
    assert _checks(problems) == ["repeated_question"]
    last = TECH.max_questions
    assert check_turn(TECH, last, 200, turn_body(TECH, last), earlier=[CLOSING]) == []


def test_a_panel_turn_with_the_wrong_member_fails():
    body = turn_body(
        PANEL, 1, question=question_text(PANEL, 1)
    )  # member 1 again, not 2
    assert _checks(check_turn(PANEL, 1, 200, body)) == ["speaker"]


def test_a_turn_with_a_failed_status_or_a_bad_body_stops_at_that():
    assert _checks(check_turn(TECH, 1, 502, {"detail": "x"})) == ["status"]
    assert _checks(check_turn(TECH, 1, 200, "text")) == ["shape"]
    slow = check_turn(
        TECH, 1, 200, turn_body(TECH, 1), seconds=SLOW_SECONDS["respond"] + 1
    )
    assert verdict(slow) == WARN


def test_one_more_answer_to_a_finished_interview_must_be_a_409():
    assert check_refused_after_complete(409) == []
    for status in (200, 400, 500):
        assert _checks(check_refused_after_complete(status)) == ["after_complete"]


# ── the session afterwards ──────────────────────────────────────────────────


def _session_problems(interview=TECH, feedback_ready=False, **changes: Any):
    return check_session(
        interview,
        200,
        session_body(interview, feedback_ready, **changes),
        questions_of(interview),
        answers_of(interview),
        feedback_ready,
    )


def test_a_session_holding_every_message_in_order_passes():
    assert _session_problems() == []
    assert _session_problems(PANEL, feedback_ready=True) == []


def test_a_session_missing_a_message_or_out_of_order_fails():
    body = session_body(TECH)
    assert body["messages"][1]["role"] == "candidate"
    short = {**body, "messages": body["messages"][:-1]}
    assert _checks(_session_problems(messages=short["messages"])) == ["messages"]
    swapped = list(body["messages"])
    swapped[1], swapped[3] = swapped[3], swapped[1]
    assert _checks(_session_problems(messages=swapped)) == ["messages"]
    assert _checks(_session_problems(messages="nothing")) == ["messages"]
    assert _checks(_session_problems(messages=[None, 3])) == ["messages"]


def test_a_session_must_be_complete_and_say_whether_feedback_is_ready():
    assert _checks(_session_problems(session_complete=False)) == ["session_complete"]
    asked = check_session(
        TECH,
        200,
        session_body(TECH, feedback_ready=False),
        questions_of(TECH),
        answers_of(TECH),
        feedback_ready=True,  # the run had asked for the feedback
    )
    assert _checks(asked) == ["feedback_ready"]
    assert _checks(_session_problems(question_number=2)) == ["question_number"]
    assert "config" in _checks(_session_problems(config=None))


def test_a_session_that_could_not_be_read_stops_at_the_status():
    assert _checks(
        check_session(TECH, 404, {}, questions_of(TECH), answers_of(TECH), False)
    ) == ["status"]
    assert _checks(
        check_session(TECH, 200, [], questions_of(TECH), answers_of(TECH), False)
    ) == ["shape"]


# ── feedback ────────────────────────────────────────────────────────────────

ALL_TYPES = [
    "technical",
    "behavioral",
    "situational",
    "case",
    "panel",
    "phone-screen",
    "campus-hr",
    "board",
]


@pytest.mark.parametrize("interview_type", ALL_TYPES)
def test_a_correct_feedback_passes_for_every_interview_type(interview_type):
    interview = interview_of(interview_type)
    assert check_feedback(interview, 200, feedback_body(interview)) == []


def test_feedback_that_could_not_be_made_fails_with_nothing_else():
    assert _checks(check_feedback(TECH, 500, {})) == ["status"]
    assert _checks(check_feedback(TECH, 200, ["x"])) == ["shape"]
    assert _checks(
        check_feedback(TECH, 200, feedback_body(TECH, parse_error=True))
    ) == ["parse_error"]


def test_scores_must_be_one_for_each_dimension_in_the_rubrics_order():
    keys = [d.key for d in get_rubric("technical").dimensions]
    good = feedback_body(TECH)["scores"]
    missing = {k: good[k] for k in keys[1:]}
    extra = {**good, "charm": 5.0}
    reordered = {k: good[k] for k in reversed(keys)}
    for scores in (missing, extra, reordered, None, [5, 5, 5, 5]):
        assert "scores" in _checks(
            check_feedback(TECH, 200, feedback_body(TECH, scores=scores))
        )


@pytest.mark.parametrize("bad", [-0.1, 10.1, "7", None, True])
def test_a_score_outside_0_to_10_or_not_a_number_fails(bad):
    scores = {**feedback_body(TECH)["scores"], "field_knowledge": bad}
    assert "scores" in _checks(
        check_feedback(TECH, 200, feedback_body(TECH, scores=scores))
    )


def test_scores_of_0_and_10_are_allowed_but_all_zero_is_the_fallback():
    keys = [d.key for d in get_rubric("technical").dimensions]
    edge = {k: (0.0 if n % 2 else 10.0) for n, k in enumerate(keys)}
    overall = round(
        sum(d.weight * edge[d.key] for d in get_rubric("technical").dimensions), 1
    )
    assert (
        check_feedback(
            TECH, 200, feedback_body(TECH, scores=edge, overall_score=overall)
        )
        == []
    )
    full = {k: 10.0 for k in keys}
    assert (
        check_feedback(TECH, 200, feedback_body(TECH, scores=full, overall_score=10.0))
        == []
    )
    zero = {k: 0.0 for k in keys}
    problems = check_feedback(
        TECH, 200, feedback_body(TECH, scores=zero, overall_score=0.0)
    )
    assert _checks(problems) == ["scores"]


def test_the_overall_score_is_the_weighted_mean_within_the_rounding():
    mean = feedback_body(TECH)["overall_score"]
    near = feedback_body(TECH, overall_score=mean + OVERALL_TOLERANCE / 2)
    assert check_feedback(TECH, 200, near) == []
    far = feedback_body(TECH, overall_score=mean + 0.5)
    assert _checks(check_feedback(TECH, 200, far)) == ["overall_score"]
    for bad in (None, -1, 11, "7.0"):
        assert _checks(
            check_feedback(TECH, 200, feedback_body(TECH, overall_score=bad))
        ) == ["overall_score"]


def test_the_plain_average_is_not_the_overall_score_when_the_weights_differ():
    scores = {
        "field_knowledge": 10.0,
        "problem_solving": 0.5,
        "application": 0.5,
        "explanation": 0.5,
    }
    weighted = round(
        sum(d.weight * scores[d.key] for d in get_rubric("technical").dimensions), 1
    )
    plain = round(sum(scores.values()) / 4, 1)
    assert weighted != plain
    assert (
        check_feedback(
            TECH, 200, feedback_body(TECH, scores=scores, overall_score=weighted)
        )
        == []
    )
    wrong = feedback_body(TECH, scores=scores, overall_score=plain)
    assert _checks(check_feedback(TECH, 200, wrong)) == ["overall_score"]


def test_the_rubric_must_be_the_one_of_the_interview_type():
    assert "rubric" in _checks(
        check_feedback(TECH, 200, feedback_body(TECH, rubric=None))
    )
    other = rubric_body(interview_of("behavioral"))
    assert "rubric" in _checks(
        check_feedback(TECH, 200, feedback_body(TECH, rubric=other))
    )
    old = {**rubric_body(TECH), "ref": "technical-v0"}
    assert _checks(check_feedback(TECH, 200, feedback_body(TECH, rubric=old))) == [
        "rubric"
    ]
    reordered = rubric_body(TECH)
    reordered["dimensions"] = reordered["dimensions"][::-1]
    assert _checks(
        check_feedback(TECH, 200, feedback_body(TECH, rubric=reordered))
    ) == ["rubric"]
    garbled = {**rubric_body(TECH), "dimensions": "x"}
    assert _checks(check_feedback(TECH, 200, feedback_body(TECH, rubric=garbled))) == [
        "rubric"
    ]


def test_each_rubric_dimension_needs_a_label_a_short_name_and_the_registry_weight():
    for change in (
        {"label": ""},
        {"short": ""},
        {"short": "x" * 17},
        {"weight": 0.9},
        {"weight": "0.3"},
    ):
        rubric = rubric_body(TECH)
        rubric["dimensions"][0].update(change)
        assert _checks(
            check_feedback(TECH, 200, feedback_body(TECH, rubric=rubric))
        ) == ["rubric"], change
    rubric = rubric_body(TECH)
    rubric["dimensions"][0]["short"] = "x" * 16  # 16 is allowed
    assert check_feedback(TECH, 200, feedback_body(TECH, rubric=rubric)) == []


def test_strengths_and_improvements_must_be_lists_of_texts_and_empty_ones_only_warn():
    for field in ("strengths", "improvements"):
        for bad in (None, "text", ["ok", ""], [3]):
            assert _checks(
                check_feedback(TECH, 200, feedback_body(TECH, **{field: bad}))
            ) == [field]
        (empty,) = check_feedback(TECH, 200, feedback_body(TECH, **{field: []}))
        assert (empty.check, empty.severity) == (field, WARN)


def test_an_empty_summary_only_warns_and_typed_answers_have_no_delivery_numbers():
    for summary in (None, "", "  "):
        (problem,) = check_feedback(TECH, 200, feedback_body(TECH, summary=summary))
        assert (problem.check, problem.severity) == ("summary", WARN)
    delivery = {"answers_spoken": 1, "answers_total": 6}
    assert _checks(
        check_feedback(TECH, 200, feedback_body(TECH, delivery=delivery))
    ) == ["delivery"]


def test_feedback_asked_for_again_must_be_the_same():
    first = feedback_body(TECH)
    assert check_feedback_again(first, dict(first)) == []
    assert (
        check_feedback_again(first, {**first, "delivery": {"x": 1}}) == []
    )  # not part of it
    for key, value in (
        ("scores", {"field_knowledge": 1.0}),
        ("overall_score", 9.9),
        ("strengths", ["other"]),
        ("improvements", []),
        ("summary", "Changed."),
        ("rubric", None),
    ):
        (problem,) = check_feedback_again(first, {**first, key: value})
        assert problem.check == "feedback_cached" and key in problem.detail
    assert _checks(check_feedback_again(first, None)) == ["feedback_cached"]
    assert _checks(check_feedback_again("x", first)) == ["feedback_cached"]
