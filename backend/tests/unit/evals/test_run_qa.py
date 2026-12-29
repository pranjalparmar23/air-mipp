"""The QA runner: it plays interviews through a fake app and reports what the checks found
(Phase 9, task 17). The app is `FakeApp`, an httpx transport: no network, no model."""

import csv
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from evals.qa_checks import FAIL, WARN, Problem
from evals.qa_matrix import ANSWER_BANK, build_matrix
from evals.run_qa import (
    CSV_COLUMNS,
    HINDI_ANSWER,
    HINDI_PROBE_ID,
    RATE_LIMIT_REQUESTS,
    RATE_WINDOW_SECONDS,
    STOP_AFTER_BROKEN,
    Api,
    InterviewResult,
    Reply,
    RunResult,
    StopRun,
    format_line,
    format_report,
    hindi_probe,
    main,
    model_calls,
    play_interview,
    plan_text,
    run_all,
    sign_in,
    write_csv,
)
from tests.unit.evals._qa_app import TOKEN, FakeApp
from tests.unit.evals._qa_replies import feedback_body, interview_of

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 30, 9, 0, 0, tzinfo=timezone.utc)


def _api(app: FakeApp, gap: float = 0.0) -> Api:
    client = httpx.Client(base_url="http://app.test", transport=app.transport())
    return Api(client, gap=gap, sleep=app.clock.sleep, clock=app.clock)


def _signed_in(app: FakeApp, gap: float = 0.0) -> tuple[Api, str]:
    api = _api(app, gap)
    return api, sign_in(api)[1]


def _play(app: FakeApp, interview, gap: float = 0.0) -> InterviewResult:
    api, token = _signed_in(app, gap)
    app.calls.clear()
    return play_interview(api, token, interview)


def _names(result: InterviewResult) -> list[str]:
    return [p.check for p in result.problems]


def _main(app: FakeApp, tmp_path: Path, *argv: str) -> int:
    return main(
        [*argv],
        transport=app.transport(),
        now=lambda: NOW,
        results_dir=tmp_path,
        sleep=app.clock.sleep,
        clock=app.clock,
    )


TECH = interview_of("technical")
PANEL = interview_of("panel")


# ── the client ──────────────────────────────────────────────────────────────


def test_calls_that_use_the_model_are_spaced_by_the_gap_and_the_first_is_not_delayed():
    app = FakeApp()
    api, token = _signed_in(app, gap=2.5)
    assert app.clock.sleeps == []
    for _ in range(3):
        api.request("GET", "/api/candidate/interview/none", token=token, model=True)
    api.request("GET", "/api/candidate/interview/none", token=token)  # not a model call
    assert app.clock.sleeps == [2.5, 2.5]


def test_no_gap_means_no_sleeping():
    app = FakeApp()
    api, token = _signed_in(app, gap=0.0)
    for _ in range(3):
        api.request("GET", "/api/candidate/interview/none", token=token, model=True)
    assert app.clock.sleeps == []


def test_the_runner_keeps_under_the_apps_rate_limit():
    app = FakeApp()
    api, token = _signed_in(app)
    stamps: list[float] = []
    for _ in range(RATE_LIMIT_REQUESTS * 3):
        stamps.append(app.clock.now)
        api.request("GET", "/api/candidate/interview/none", token=token)
    assert app.clock.sleeps  # it had to wait
    for i, first in enumerate(stamps):
        in_window = [t for t in stamps[i:] if t - first < RATE_WINDOW_SECONDS]
        assert len(in_window) <= RATE_LIMIT_REQUESTS


def test_requests_that_are_spread_out_are_never_made_to_wait():
    app = FakeApp()
    api, token = _signed_in(app)
    for _ in range(RATE_LIMIT_REQUESTS * 2):
        app.clock.now += 1.0  # 60 requests in a window, under the limit
        api.request("GET", "/api/candidate/interview/none", token=token)
    assert app.clock.sleeps == []


def test_the_runner_waits_once_for_each_full_window_of_requests():
    app = FakeApp()
    api, token = _signed_in(app)
    for _ in range(RATE_LIMIT_REQUESTS * 3):
        api.request("GET", "/api/candidate/interview/none", token=token)
    total = 2 + RATE_LIMIT_REQUESTS * 3  # the two sign-in calls count too
    assert len(app.clock.sleeps) == (total - 1) // RATE_LIMIT_REQUESTS == 3
    assert all(
        RATE_WINDOW_SECONDS - 5 < s < RATE_WINDOW_SECONDS + 1 for s in app.clock.sleeps
    )


def test_a_call_with_a_token_sends_it_and_one_without_sends_none():
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("authorization"))
        return httpx.Response(200, json={})

    api = Api(
        httpx.Client(base_url="http://app.test", transport=httpx.MockTransport(handler))
    )
    api.request("GET", "/a", token="abc")
    api.request("GET", "/b")
    assert seen == ["Bearer abc", None]


def test_a_connection_failure_is_a_reply_with_status_0_and_the_error_name():
    app = FakeApp()
    app.down = True
    reply = _api(app).request("GET", "/x")
    assert (reply.status, reply.body, reply.error) == (0, None, "ConnectError")


def test_a_reply_that_is_not_json_has_no_body_and_the_time_is_measured():
    app = FakeApp()
    api, token = _signed_in(app)
    app.change("session", lambda s, b: (200, "<html>oops</html>"))
    app.delays["session"] = 1.5
    reply = api.request("GET", "/api/candidate/interview/s1", token=token)
    assert reply == Reply(
        404, {"detail": "Interview session not found."}, 0.0
    )  # no session yet
    session = api.request(
        "POST", "/api/candidate/interview/start", token=token, json=_payload()
    )
    assert session.status == 200
    reply = api.request("GET", "/api/candidate/interview/s1", token=token)
    assert (reply.status, reply.body, reply.seconds) == (200, None, 1.5)


def _payload():
    return TECH.start_payload()


# ── signing in ──────────────────────────────────────────────────────────────


def test_sign_in_registers_a_candidate_and_returns_the_token():
    app = FakeApp()
    email, token = sign_in(_api(app))
    assert token == TOKEN
    assert email.startswith("qa-") and email.endswith("@example.com")
    (sent,) = app.bodies
    assert sent["role"] == "candidate" and sent["email"] == email
    assert len(sent["password"]) >= 8  # the API wants at least 8 characters
    assert app.calls == ["register", "login"]


def test_every_run_registers_a_new_candidate_with_a_new_password():
    app = FakeApp()
    sign_in(_api(app))
    sign_in(_api(app))
    assert len(app.registered) == 2
    assert len(set(app.registered.values())) == 2


def test_sign_in_says_so_when_the_app_cannot_be_reached():
    app = FakeApp()
    app.down = True
    with pytest.raises(StopRun, match="Is the backend running"):
        sign_in(_api(app))


@pytest.mark.parametrize("route", ["register", "login"])
def test_sign_in_stops_when_the_app_refuses(route):
    app = FakeApp()
    app.fail(route, 500)
    with pytest.raises(StopRun, match="500"):
        sign_in(_api(app))


def test_sign_in_stops_when_the_login_has_no_token():
    app = FakeApp()
    app.change("login", lambda s, b: (200, {"role": "candidate"}))
    with pytest.raises(StopRun, match="cannot sign in"):
        sign_in(_api(app))


# ── one interview ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "interview_type",
    ["technical", "panel", "board", "case", "phone-screen", "situational"],
)
def test_a_correct_interview_has_no_problems_for_every_kind(interview_type):
    interview = interview_of(interview_type)
    app = FakeApp()
    result = _play(app, interview)
    assert result.problems == []
    assert result.verdict == "ok"
    assert result.stopped_at == ""
    assert result.answers_sent == interview.max_questions
    assert result.session_id == "s1"
    assert result.rubric_ref == f"{interview_type}-v1"
    assert result.overall_score == feedback_body(interview)["overall_score"]
    assert result.first_question.endswith("question 1 for you?")


def test_the_calls_are_made_in_the_order_the_app_expects():
    app = FakeApp()
    result = _play(app, TECH)
    n = TECH.max_questions
    assert app.calls == (
        ["start"]
        + ["respond"] * n
        + ["respond"]  # one answer too many
        + ["session", "feedback", "feedback", "session"]
    )
    assert result.answers_sent == n
    assert app.count("respond") == n + 1


def test_the_answers_are_typed_in_order_and_the_start_asks_for_the_interviews_setup():
    app = FakeApp()
    _play(app, PANEL)
    assert app.answers == list(PANEL.answers[: PANEL.max_questions])
    assert (
        app.bodies[-1] == PANEL.start_payload() or PANEL.start_payload() in app.bodies
    )


def test_only_the_calls_that_use_the_model_are_spaced():
    app = FakeApp()
    _play(app, TECH, gap=3.0)
    # the opening question, each answer and the feedback use the model: the first of them
    # is not delayed, and sign-in and the free calls are not spaced at all
    assert app.clock.sleeps == [3.0] * (TECH.max_questions + 1)


def test_timings_are_taken_from_the_clock():
    app = FakeApp()
    app.delays.update(start=2.0, respond=3.0, feedback=8.0)
    result = _play(app, TECH)
    assert result.start_seconds == 2.0
    assert result.respond_seconds == [3.0] * TECH.max_questions
    assert result.feedback_seconds == 8.0


def test_a_failed_start_ends_the_interview_with_the_status_problem():
    app = FakeApp()
    app.fail("start", 500)
    result = _play(app, TECH)
    assert (result.stopped_at, _names(result)) == ("start", ["status"])
    assert app.calls == ["start"]
    assert result.answers_sent == 0 and result.session_id == ""


def test_a_start_without_a_session_id_ends_the_interview():
    app = FakeApp()
    app.change("start", lambda s, b: (s, {**b, "session_id": ""}))
    result = _play(app, TECH)
    assert result.stopped_at == "start"
    assert "session" in _names(result)
    assert app.calls == ["start"]


def test_a_failed_answer_ends_the_interview_there_and_sends_nothing_more():
    app = FakeApp()
    app.fail("respond", 429, when=lambda n: n == 3)
    result = _play(app, TECH)
    assert (result.stopped_at, result.answers_sent) == ("respond 3", 2)
    assert _names(result) == ["status"]
    assert app.calls == ["start", "respond", "respond", "respond"]


def test_a_lost_connection_is_reported_as_no_reply_not_as_status_0():
    app = FakeApp()
    api, token = _signed_in(app)
    app.down = True
    result = play_interview(api, token, TECH)
    (problem,) = result.problems
    assert "no reply (ConnectError)" in problem.detail
    assert result.stopped_at == "start"


def test_a_wrong_reply_is_a_finding_but_the_interview_goes_on():
    app = FakeApp()
    # the second answer gets the first question again
    app.change(
        "respond",
        lambda s, b: (s, {**b, "question": app._sessions["s1"]["messages"][0][1]}),
        when=lambda n: n == 2,
    )
    result = _play(app, TECH)
    assert "repeated_question" in _names(result)
    assert result.verdict == FAIL
    assert result.stopped_at == "" and result.answers_sent == TECH.max_questions


def test_an_app_that_takes_an_answer_after_the_end_is_a_finding():
    app = FakeApp()
    n = TECH.max_questions
    app.change(
        "respond",
        lambda s, b: (200, {"question": "more", "session_complete": True}),
        when=lambda k: k == n + 1,
    )
    assert _names(_play(app, TECH)) == ["after_complete"]


def test_a_session_that_lost_a_message_is_a_finding_and_feedback_is_still_read():
    app = FakeApp()

    def lose(status, body):
        return status, {**body, "messages": body["messages"][:-1]}

    app.change("session", lose, when=lambda n: n == 1)
    result = _play(app, TECH)
    assert _names(result) == ["messages"]
    assert result.stopped_at == "" and app.calls[-3:] == [
        "feedback",
        "feedback",
        "session",
    ]


def test_a_session_that_cannot_be_read_ends_the_interview_before_the_feedback():
    app = FakeApp()
    app.fail("session", 500)
    result = _play(app, TECH)
    assert result.stopped_at == "session"
    assert "feedback" not in app.calls


def test_a_failed_feedback_ends_the_interview():
    app = FakeApp()
    app.fail("feedback", 500)
    result = _play(app, TECH)
    assert (result.stopped_at, _names(result)) == ("feedback", ["status"])
    assert app.count("feedback") == 1


def test_bad_feedback_is_a_finding_and_is_not_asked_for_again():
    app = FakeApp()
    app.change("feedback", lambda s, b: (s, {**b, "overall_score": 1.0}))
    result = _play(app, TECH)
    assert _names(result) == ["overall_score"]
    assert result.overall_score == 1.0
    assert app.count("feedback") == 1 and app.calls[-1] == "feedback"


def test_feedback_that_changes_when_asked_again_is_a_finding():
    app = FakeApp()
    app.change(
        "feedback", lambda s, b: (s, {**b, "summary": "Other."}), when=lambda n: n == 2
    )
    assert _names(_play(app, TECH)) == ["feedback_cached"]


def test_feedback_that_fails_the_second_time_is_a_finding():
    app = FakeApp()
    app.fail("feedback", 500, when=lambda n: n == 2)
    assert _names(_play(app, TECH)) == ["status"]


def test_a_session_that_does_not_know_about_the_feedback_afterwards_is_a_finding():
    app = FakeApp()
    app.change(
        "session",
        lambda s, b: (s, {**b, "feedback_ready": False}),
        when=lambda n: n == 2,
    )
    assert _names(_play(app, TECH)) == ["feedback_ready"]


def test_a_slow_start_and_a_slow_feedback_are_warnings_too():
    app = FakeApp()
    app.delays.update(start=50.0, feedback=100.0)
    result = _play(app, TECH)
    assert result.verdict == WARN
    assert _names(result) == ["slow", "slow"]


def test_a_slow_answer_is_only_a_warning():
    app = FakeApp()
    app.delays["respond"] = 60.0
    result = _play(app, TECH)
    assert result.verdict == WARN
    assert set(_names(result)) == {"slow"}


# ── many interviews ─────────────────────────────────────────────────────────


def test_every_interview_is_played_and_reported_in_order():
    app = FakeApp()
    api, token = _signed_in(app)
    lines: list[str] = []
    interviews = build_matrix(per_family=1)
    run = run_all(api, token, interviews, progress=lines.append)
    assert [r.interview.id for r in run.results] == [i.id for i in interviews]
    assert all(r.verdict == "ok" for r in run.results)
    assert run.not_run == [] and run.stopped == ""
    assert len(lines) == 12 and lines[0].startswith("qa-01")


def test_three_interviews_in_a_row_that_could_not_be_played_stop_the_run():
    app = FakeApp()
    api, token = _signed_in(app)
    app.fail("start", 429, when=lambda n: n > 2)
    interviews = build_matrix(per_family=1)
    run = run_all(api, token, interviews)
    assert [r.verdict for r in run.results[:2]] == ["ok", "ok"]
    assert len(run.results) == 2 + STOP_AFTER_BROKEN
    assert "3 interviews in a row" in run.stopped
    assert [name for name, _ in run.not_run] == [
        i.id for i in interviews[2 + STOP_AFTER_BROKEN :]
    ]
    assert all(interviews[4].id in why for _, why in run.not_run)


def test_a_good_interview_between_broken_ones_starts_the_count_again():
    app = FakeApp()
    api, token = _signed_in(app)
    bad = {1, 2, 4, 5}
    app.fail("start", 500, when=lambda n: n in bad)
    run = run_all(api, token, build_matrix(per_family=1)[:6])
    assert len(run.results) == 6 and run.stopped == ""


def test_a_finding_does_not_stop_the_run():
    app = FakeApp()
    api, token = _signed_in(app)
    app.change("feedback", lambda s, b: (s, {**b, "overall_score": 0.1}))
    run = run_all(api, token, build_matrix(per_family=1))
    assert len(run.results) == 12 and run.stopped == ""
    assert {r.verdict for r in run.results} == {FAIL}


# ── the plan and the report ─────────────────────────────────────────────────


def test_the_plan_counts_interviews_answers_and_model_calls():
    full = build_matrix()
    assert model_calls(full) == sum(i.max_questions for i in full) + 36
    text = plan_text(full, gap=2.0)
    assert "36 interviews, 208 answers, about 244 model calls" in text
    assert "roughly 24 minutes at a gap of 2 s" in text
    assert text.splitlines()[0].split()[:3] == ["id", "family", "type"]


def test_the_hindi_probe_is_a_short_technical_interview_with_one_hindi_answer():
    probe = hindi_probe()
    assert probe.id == HINDI_PROBE_ID and probe.interview_type == "technical"
    assert probe.max_questions == 3 and not probe.voice
    assert probe.answers[1] == HINDI_ANSWER
    assert probe.answers[0] in ANSWER_BANK and probe.answers[2] in ANSWER_BANK
    assert hindi_probe(5).max_questions == 5
    assert any("\u0900" <= ch <= "\u097f" for ch in HINDI_ANSWER)  # it is Devanagari


def _result(interview, *problems: Problem, **fields) -> InterviewResult:
    return InterviewResult(interview, list(problems), **fields)


def test_a_line_shows_the_interview_and_its_verdict_and_score():
    interview = build_matrix()[24]
    line = format_line(_result(interview, overall_score=6.5))
    assert line.split()[0] == "qa-25"
    assert (
        "panel" in line and "OK" in line and "voice on" in line and "score 6.5" in line
    )
    assert "WARN" in format_line(_result(interview, Problem("slow", "x", WARN)))
    assert "score" not in format_line(_result(interview))


def test_the_report_gives_totals_timings_then_failures_before_warnings_then_not_run():
    a, b, c = build_matrix(per_family=1)[:3]
    run = RunResult(
        results=[
            _result(a, respond_seconds=[2.0, 4.0], feedback_seconds=6.0),
            _result(b, Problem("slow", "took long", WARN)),
            _result(c, Problem("scores", "bad scores")),
        ],
        not_run=[("qa-99", "not run: the run stopped")],
    )
    text = format_report(run)
    assert text.startswith("3 interviews played: 1 ok, 1 with warnings, 1 failed.")
    assert "Answers: 3.0 s on average, slowest 4.0 s." in text
    assert "Feedback: 6.0 s on average, slowest 6.0 s." in text
    assert text.index("FAIL:") < text.index("WARN:") < text.index("Not run:")
    assert f"  {c.id} scores: bad scores" in text
    assert "  qa-99: not run: the run stopped" in text
    assert "FAIL:" not in format_report(RunResult(results=[_result(a)]))


def test_the_csv_has_a_row_for_each_interview_with_the_columns_in_order(tmp_path):
    app = FakeApp()
    app.delays.update(start=1.0, respond=2.0, feedback=4.0)
    ok = _play(app, TECH)
    broken = _result(
        PANEL,
        Problem("status", "start: the server failed with 500"),
        Problem("slow", "start took 99 s", WARN),
        stopped_at="start",
        first_question="Line one\n" + "Q " * 200,
    )
    path = write_csv([ok, broken], tmp_path / "deep" / "qa.csv")
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert tuple(rows[0]) == CSV_COLUMNS
    first, second = rows
    assert (first["id"], first["verdict"], first["problems"]) == (TECH.id, "ok", "")
    assert (first["start_s"], first["respond_mean_s"], first["respond_max_s"]) == (
        "1.0",
        "2.0",
        "2.0",
    )
    assert first["feedback_s"] == "4.0" and first["voice"] == (
        "on" if TECH.voice else "off"
    )
    assert first["questions"] == str(TECH.max_questions) and first[
        "answers_sent"
    ] == str(TECH.max_questions)
    assert first["rubric_ref"] == "technical-v1" and first["session_id"] == "s1"
    assert (second["verdict"], second["stopped_at"], second["respond_mean_s"]) == (
        "fail",
        "start",
        "",
    )
    assert second["problems"] == (
        "fail: status — start: the server failed with 500 | warn: slow — start took 99 s"
    )
    assert first["first_question"] == ok.first_question
    assert second["first_question"] == ("Line one " + "Q " * 200)[:160]  # one line, cut
    assert second["overall_score"] == "" and second["feedback_s"] == ""


# ── the command line ────────────────────────────────────────────────────────


def test_a_dry_run_prints_the_plan_and_calls_nothing(tmp_path, capsys):
    app = FakeApp()
    app.down = True  # any call would fail
    assert _main(app, tmp_path, "--dry-run", "--per-family", "1", "--hindi-probe") == 0
    out = capsys.readouterr().out
    assert "13 interviews" in out and "qa-hi" in out and "Dry run" in out
    assert app.calls == [] and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "argv, message",
    [
        (["--gap", "-1"], "--gap must be"),
        (["--gap", "61"], "--gap must be"),
        (["--timeout", "0"], "--timeout must be"),
        (["--per-family", "0"], "per_family"),
        (["--per-family", "4"], "per_family"),
        (["--family", "sailing"], "unknown role family: sailing"),
        (["--case", "qa-99"], "No such interview in this plan: qa-99"),
        (
            ["--per-family", "1", "--case", "qa-02"],
            "No such interview in this plan: qa-02",
        ),
        (["--max-questions", "3"], "questions, not 3"),
        (["--skip-first", "-1"], "--skip-first must be from 0 to 2"),
        (["--skip-first", "3"], "--skip-first must be from 0 to 2"),
        (["--per-family", "1", "--skip-first", "1"], "No interview matches"),
    ],
)
def test_bad_options_are_refused_before_anything_is_called(
    argv, message, tmp_path, capsys
):
    app = FakeApp()
    assert _main(app, tmp_path, *argv) == 1
    assert message in capsys.readouterr().err
    assert app.calls == []


def test_a_first_run_plays_one_interview_for_each_family(tmp_path, capsys):
    app = FakeApp()
    assert _main(app, tmp_path, "--per-family", "1") == 0
    out = capsys.readouterr().out
    assert "12 interviews played: 12 ok, 0 with warnings, 0 failed." in out
    assert app.count("start") == 12
    (written,) = tmp_path.iterdir()
    assert written.name == "qa_20261230T090000Z.csv"
    with written.open(encoding="utf-8", newline="") as handle:
        assert len(list(csv.DictReader(handle))) == 12
    assert f"Results: {written}" in out


def test_the_full_run_plays_all_36_interviews(tmp_path):
    app = FakeApp()
    assert _main(app, tmp_path) == 0
    assert app.count("start") == 36


def test_a_first_run_and_a_run_that_skips_the_first_play_every_interview_once(tmp_path):
    first, second = FakeApp(), FakeApp()
    assert _main(first, tmp_path / "a", "--per-family", "1") == 0
    assert _main(second, tmp_path / "b", "--skip-first", "1") == 0
    assert (first.count("start"), second.count("start")) == (12, 24)

    def ids(folder):
        path = next((tmp_path / folder).iterdir())
        return [r["id"] for r in csv.DictReader(path.open(encoding="utf-8"))]

    played = ids("a") + ids("b")
    assert sorted(played) == [f"qa-{n:02d}" for n in range(1, 37)]
    assert not set(ids("a")) & set(ids("b"))


def test_skip_first_two_plays_only_the_third_interview_of_each_family(tmp_path, capsys):
    app = FakeApp()
    assert _main(app, tmp_path, "--skip-first", "2", "--dry-run") == 0
    out = capsys.readouterr().out
    assert "12 interviews" in out and "qa-03" in out and "qa-02 " not in out


def test_only_the_chosen_families_and_interviews_are_played(tmp_path):
    app = FakeApp()
    assert _main(app, tmp_path, "--family", "sales", "--family", "hr") == 0
    assert app.count("start") == 6
    app = FakeApp()
    assert _main(app, tmp_path, "--case", "qa-07", "--case", "qa-25") == 0
    assert [b["interview_type"] for b in app.bodies if "interview_type" in b] == [
        "campus-hr",
        "panel",
    ]


def test_max_questions_changes_the_length_of_every_interview(tmp_path):
    app = FakeApp()
    assert _main(app, tmp_path, "--per-family", "1", "--max-questions", "4") == 0
    assert {b["max_questions"] for b in app.bodies if "max_questions" in b} == {4}
    assert app.count("respond") == 12 * 5  # four answers and one too many


def test_the_hindi_probe_sends_its_hindi_answer_second_and_goes_on(tmp_path):
    app = FakeApp()
    assert _main(app, tmp_path, "--case", "qa-01", "--hindi-probe") == 0
    probe_answers = app.answers[-3:]
    assert probe_answers[1] == HINDI_ANSWER
    assert app.count("start") == 2
    rows = list(csv.DictReader((next(tmp_path.iterdir())).open(encoding="utf-8")))
    assert [r["id"] for r in rows] == ["qa-01", "qa-hi"]
    assert rows[1]["questions"] == "3" and rows[1]["verdict"] == "ok"


def test_the_gap_option_spaces_the_model_calls(tmp_path):
    app = FakeApp()
    assert _main(app, tmp_path, "--case", "qa-01", "--gap", "7") == 0
    assert app.clock.sleeps == [7.0] * (TECH.max_questions + 1)


def test_out_chooses_where_the_csv_goes(tmp_path):
    app = FakeApp()
    target = tmp_path / "mine" / "run.csv"
    assert _main(app, tmp_path, "--case", "qa-01", "--out", str(target)) == 0
    assert target.exists() and [p.name for p in tmp_path.iterdir()] == ["mine"]


def test_a_failed_check_gives_exit_3_and_the_problem_is_printed_and_saved(
    tmp_path, capsys
):
    app = FakeApp()
    app.change("feedback", lambda s, b: (s, {**b, "overall_score": 0.1}))
    assert _main(app, tmp_path, "--case", "qa-01") == 3
    out = capsys.readouterr().out
    assert "1 failed" in out and "qa-01 overall_score" in out
    row = next(csv.DictReader(next(tmp_path.iterdir()).open(encoding="utf-8")))
    assert row["verdict"] == "fail" and "overall_score" in row["problems"]


def test_warnings_alone_still_exit_0(tmp_path):
    app = FakeApp()
    app.delays["respond"] = 60.0
    assert _main(app, tmp_path, "--case", "qa-01") == 0


def test_a_run_that_is_stopped_exits_2_and_still_saves_what_was_played(
    tmp_path, capsys
):
    app = FakeApp()
    app.fail("start", 503, when=lambda n: n > 1)
    assert _main(app, tmp_path, "--per-family", "1") == 2
    captured = capsys.readouterr()
    assert "The run stopped: 3 interviews in a row" in captured.err
    assert "Not run:" in captured.out
    rows = list(csv.DictReader(next(tmp_path.iterdir()).open(encoding="utf-8")))
    assert len(rows) == 1 + STOP_AFTER_BROKEN


def test_an_app_that_is_not_running_exits_2_with_no_csv(tmp_path, capsys):
    app = FakeApp()
    app.down = True
    assert _main(app, tmp_path) == 2
    assert "Is the backend running" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_the_password_is_never_printed_or_saved(tmp_path, capsys):
    app = FakeApp()
    assert _main(app, tmp_path, "--case", "qa-01") == 0
    captured = capsys.readouterr()
    ((email, password),) = app.registered.items()
    assert email in captured.out
    saved = next(tmp_path.iterdir()).read_text(encoding="utf-8")
    for text in (captured.out, captured.err, saved):
        assert password not in text and TOKEN not in text


def test_a_slow_clock_does_not_change_the_verdict_of_a_good_run(tmp_path):
    app = FakeApp()
    app.delays.update(start=10.0, respond=10.0, feedback=30.0)
    assert _main(app, tmp_path, "--case", "qa-01") == 0
