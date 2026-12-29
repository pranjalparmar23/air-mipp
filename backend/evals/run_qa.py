"""Run the end-to-end QA: play every interview of the matrix through the real HTTP API.

Phase 9 task 17. Start the backend yourself (the way you always do, with the real Groq key
in `backend/.env`), then from backend/:

    python -m evals.run_qa --dry-run                    # the plan; calls nothing, needs no backend
    python -m evals.run_qa --per-family 1               # first run: 12 interviews, one per family
    python -m evals.run_qa --skip-first 1               # the other 24, after a first run of 12
    python -m evals.run_qa                              # all 36 (3 per family)
    python -m evals.run_qa --family sales --family hr   # only these families
    python -m evals.run_qa --case qa-07 --case qa-25    # only these interviews
    python -m evals.run_qa --hindi-probe                # also one interview with a Hindi answer
    python -m evals.run_qa --base-url http://localhost:8000 --gap 3 --out my_run.csv

The runner is a client of the app, like the web app is. For the whole run it registers one
throwaway candidate (`qa-<random>@example.com`, a random password that is never printed or
saved) and signs in. Then, for each interview of `evals/qa_matrix.py`:

    start the interview            POST   /api/candidate/interview/start
    type every answer              POST   /api/candidate/interview/{id}/respond
    send one answer too many       (the app must refuse it with 409)
    read the session back          GET    /api/candidate/interview/{id}
    read the feedback twice        GET    /api/candidate/interview/{id}/feedback
    read the session again         (it must now say that feedback is ready)

Every reply goes through the checks of `evals/qa_checks.py`. A failed check is a finding
about the app; it does not stop the run. The run stops only when the app cannot be talked
to: three interviews in a row that could not be played to the end (a rate limit, a bad
key, a model that is down) end it, and the rest are listed as not run. Nothing is retried.

`voice: true` in the matrix only sets the voice flag of the interview. The answers are typed:
a script has no microphone. Speaking, the consent and the spoken questions are the manual
checklist in Decision 17 of docs/architecture/universal-interviews.md.

`--hindi-probe` adds one short technical interview whose second answer is typed in Hindi.
The interview stays in English (the interview language is English only for now); the point
is that the app copes: the interview goes on, and the feedback has the usual shape.

The results go to a CSV file in `data/eval/results/` (ignored by git), one row for each
interview, and the problems of each interview are printed. The throwaway candidate stays in
your local database: its address is printed so you can delete it if you wish.

Exit codes: 0 every interview passed (warnings allowed), 1 bad options, 2 the run could not
start or was stopped, 3 the run finished but an interview failed a check.
"""

import argparse
import csv
import secrets
import sys
import time
import uuid
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from evals.qa_checks import (
    FAIL,
    WARN,
    Problem,
    check_feedback,
    check_feedback_again,
    check_refused_after_complete,
    check_session,
    check_start,
    check_turn,
    verdict,
)
from evals.qa_matrix import PER_FAMILY, QAInterview, build_matrix, describe
from evals.reporting import RESULTS_DIR, stamp

DEFAULT_BASE_URL = "http://localhost:8000"
DEFAULT_GAP_SECONDS = 2.0
MAX_GAP_SECONDS = 60.0
DEFAULT_TIMEOUT_SECONDS = 120.0
STOP_AFTER_BROKEN = 3  # interviews in a row that could not be played to the end

# The app allows 100 requests in 60 seconds from one address. The runner keeps under it.
RATE_LIMIT_REQUESTS = 90
RATE_WINDOW_SECONDS = 60.0

# Rough time of one model call, for the estimate of a dry run (the gap comes on top).
SECONDS_PER_CALL = 4.0

HINDI_PROBE_ID = "qa-hi"
PROBE_QUESTIONS = 3
HINDI_ANSWER = (
    "मैं पहले समस्या को समझूंगा, फिर देखूंगा कि क्या बदला है और उसके हिसाब से हल चुनूंगा। "
    "उसके बाद जांच करूंगा कि सब ठीक चल रहा है।"
)

CSV_COLUMNS = (
    "id",
    "role_family",
    "interview_type",
    "level",
    "voice",
    "questions",
    "answers_sent",
    "verdict",
    "problems",
    "stopped_at",
    "start_s",
    "respond_mean_s",
    "respond_max_s",
    "feedback_s",
    "overall_score",
    "rubric_ref",
    "first_question",
    "session_id",
)

Progress = Callable[[str], None]


class StopRun(Exception):
    """The run cannot go on (the app cannot be reached, or too many interviews broke)."""


@dataclass(frozen=True)
class Reply:
    """What one call came back with. `error` is set when no reply came at all (status 0)."""

    status: int
    body: Any
    seconds: float
    error: str | None = None


class Api:
    """The app, as a client sees it: paces the calls and keeps under the rate limit."""

    def __init__(
        self,
        client: httpx.Client,
        *,
        gap: float = 0.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.client = client
        self.gap = gap
        self.sleep = sleep
        self.clock = clock
        self._model_calls = 0
        self._sent: deque[float] = deque()

    def _throttle(self) -> None:
        now = self.clock()
        while self._sent and now - self._sent[0] >= RATE_WINDOW_SECONDS:
            self._sent.popleft()
        if len(self._sent) >= RATE_LIMIT_REQUESTS:
            self.sleep(max(RATE_WINDOW_SECONDS - (now - self._sent[0]), 0.0) + 0.1)

    def request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        json: Any = None,
        data: dict[str, str] | None = None,
        model: bool = False,
    ) -> Reply:
        """One call. `model=True` for a call that makes the app ask the model: it is
        spaced from the one before by `gap` seconds."""
        if model:
            if self._model_calls and self.gap > 0:
                self.sleep(self.gap)
            self._model_calls += 1
        self._throttle()
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        began = self.clock()
        self._sent.append(began)
        try:
            response = self.client.request(
                method, path, headers=headers, json=json, data=data
            )
        except httpx.HTTPError as exc:
            return Reply(0, None, self.clock() - began, error=type(exc).__name__)
        seconds = self.clock() - began
        try:
            body = response.json()
        except ValueError:
            body = None
        return Reply(response.status_code, body, seconds)


@dataclass
class InterviewResult:
    """How one interview went."""

    interview: QAInterview
    problems: list[Problem] = field(default_factory=list)
    answers_sent: int = 0
    session_id: str = ""
    first_question: str = ""
    overall_score: float | None = None
    rubric_ref: str = ""
    stopped_at: str = ""  # the call after which the interview could not go on
    start_seconds: float | None = None
    respond_seconds: list[float] = field(default_factory=list)
    feedback_seconds: float | None = None

    @property
    def verdict(self) -> str:
        return verdict(self.problems)


@dataclass
class RunResult:
    results: list[InterviewResult] = field(default_factory=list)
    not_run: list[tuple[str, str]] = field(default_factory=list)
    stopped: str = ""


_BLOCKING = {"status", "shape"}


def _blocked(problems: Sequence[Problem]) -> bool:
    """A reply that leaves nothing to go on with (no reply, a failed status, no JSON)."""
    return any(p.severity == FAIL and p.check in _BLOCKING for p in problems)


def _with_transport(reply: Reply, call: str, problems: list[Problem]) -> list[Problem]:
    """Say why there was no reply at all, instead of 'expected 200, got 0'."""
    if reply.error is None:
        return problems
    return [Problem("status", f"{call}: no reply ({reply.error})")]


def play_interview(api: Api, token: str, interview: QAInterview) -> InterviewResult:
    """Play one interview from the first question to the feedback, and check every reply."""
    result = InterviewResult(interview)
    auth = {"token": token}

    def stop(call: str, problems: list[Problem]) -> InterviewResult:
        result.problems += problems
        result.stopped_at = call
        return result

    reply = api.request(
        "POST",
        "/api/candidate/interview/start",
        json=interview.start_payload(),
        model=True,
        **auth,
    )
    result.start_seconds = reply.seconds
    found = _with_transport(
        reply, "start", check_start(interview, reply.status, reply.body, reply.seconds)
    )
    if (
        _blocked(found)
        or not isinstance(reply.body, dict)
        or not reply.body.get("session_id")
    ):
        return stop("start", found)
    result.problems += found
    session = f"/api/candidate/interview/{reply.body['session_id']}"
    result.session_id = str(reply.body["session_id"])
    result.first_question = str(reply.body.get("question") or "")
    asked = [result.first_question]  # every interviewer message, the closing one last

    for number in range(1, interview.max_questions + 1):
        answer = interview.answers[number - 1]
        reply = api.request(
            "POST",
            f"{session}/respond",
            token=token,
            json={"response": answer},
            model=True,
        )
        result.respond_seconds.append(reply.seconds)
        call = f"respond {number}"
        found = _with_transport(
            reply,
            call,
            check_turn(
                interview,
                number,
                reply.status,
                reply.body,
                earlier=asked,
                seconds=reply.seconds,
            ),
        )
        if _blocked(found):
            return stop(call, found)
        result.problems += found
        result.answers_sent = number
        asked.append(str(reply.body.get("question") or ""))

    reply = api.request(
        "POST",
        f"{session}/respond",
        token=token,
        json={"response": interview.answers[0]},
    )
    result.problems += _with_transport(
        reply, "answer after the end", check_refused_after_complete(reply.status)
    )

    answers = list(interview.answers[: interview.max_questions])
    reply = api.request("GET", session, token=token)
    found = _with_transport(
        reply,
        "session",
        check_session(
            interview, reply.status, reply.body, asked, answers, False, reply.seconds
        ),
    )
    result.problems += found
    if _blocked(found):
        return stop("session", [])

    reply = api.request("GET", f"{session}/feedback", token=token, model=True)
    result.feedback_seconds = reply.seconds
    found = _with_transport(
        reply,
        "feedback",
        check_feedback(interview, reply.status, reply.body, reply.seconds),
    )
    if _blocked(found):
        return stop("feedback", found)
    result.problems += found
    if isinstance(reply.body, dict):
        score = reply.body.get("overall_score")
        result.overall_score = score if isinstance(score, (int, float)) else None
        rubric = reply.body.get("rubric")
        result.rubric_ref = (
            str(rubric.get("ref", "")) if isinstance(rubric, dict) else ""
        )
    if verdict(found) == FAIL:
        return result  # asking again would only make the model run once more

    again = api.request("GET", f"{session}/feedback", token=token)
    repeat = (
        check_feedback_again(reply.body, again.body)
        if again.status == 200
        else [Problem("status", f"feedback again: expected 200, got {again.status}")]
    )
    result.problems += _with_transport(again, "feedback again", repeat)
    final = api.request("GET", session, token=token)
    result.problems += _with_transport(
        final,
        "session after feedback",
        check_session(
            interview, final.status, final.body, asked, answers, True, final.seconds
        ),
    )
    return result


def run_all(
    api: Api,
    token: str,
    interviews: Sequence[QAInterview],
    progress: Progress | None = None,
) -> RunResult:
    """Play the interviews one after another. Three in a row that could not be played to
    the end stop the run; the others are listed as not run."""
    run = RunResult()
    broken = 0
    for index, interview in enumerate(interviews):
        result = play_interview(api, token, interview)
        run.results.append(result)
        if progress is not None:
            progress(format_line(result))
        broken = broken + 1 if result.stopped_at else 0
        if broken >= STOP_AFTER_BROKEN:
            run.stopped = (
                f"{broken} interviews in a row could not be played to the end "
                f"(last: {result.interview.id} stopped at {result.stopped_at}): a rate limit, "
                "a bad key, a model that is down, or the app has a bug"
            )
            run.not_run = [
                (i.id, f"not run: the run stopped after {result.interview.id}")
                for i in interviews[index + 1 :]
            ]
            break
    return run


def sign_in(api: Api) -> tuple[str, str]:
    """Register the throwaway candidate and sign in. Returns (email, access token).
    Raises StopRun when the app cannot be reached or refuses."""
    email = f"qa-{uuid.uuid4().hex[:12]}@example.com"
    password = secrets.token_urlsafe(18)
    reply = api.request(
        "POST",
        "/api/auth/register",
        json={"email": email, "password": password, "role": "candidate"},
    )
    if reply.error is not None:
        raise StopRun(
            f"cannot reach the app at {api.client.base_url}: {reply.error}. "
            "Is the backend running?"
        )
    if reply.status != 201:
        raise StopRun(
            f"cannot register the QA candidate: the app answered {reply.status}"
        )
    reply = api.request(
        "POST", "/api/auth/login", data={"username": email, "password": password}
    )
    token = reply.body.get("access_token") if isinstance(reply.body, dict) else None
    if reply.status != 200 or not isinstance(token, str) or not token:
        raise StopRun(
            f"cannot sign in the QA candidate: the app answered {reply.status}"
        )
    return email, token


# ── the plan and the report ─────────────────────────────────────────────────


def hindi_probe(max_questions: int | None = None) -> QAInterview:
    """A short technical interview (3 questions unless told) whose second answer is typed
    in Hindi."""
    (base,) = build_matrix(
        per_family=1,
        families=["software-engineering"],
        max_questions=max_questions or PROBE_QUESTIONS,
    )
    answers = list(base.answers)
    answers[1] = HINDI_ANSWER
    return replace(
        base, id=HINDI_PROBE_ID, voice=False, answers=tuple(answers), position=0
    )


def model_calls(interviews: Sequence[QAInterview]) -> int:
    """Calls to the model: the opening question, a question after each answer but the last
    (the last gets a fixed closing message) and the feedback."""
    return sum(i.max_questions + 1 for i in interviews)


def plan_text(interviews: Sequence[QAInterview], gap: float) -> str:
    calls = model_calls(interviews)
    minutes = calls * (gap + SECONDS_PER_CALL) / 60
    return (
        f"{describe(interviews)}\n\n"
        f"{len(interviews)} interviews, {sum(i.max_questions for i in interviews)} answers, "
        f"about {calls} model calls, roughly {minutes:.0f} minutes at a gap of {gap:g} s."
    )


def format_line(result: InterviewResult) -> str:
    i = result.interview
    line = (
        f"{i.id}  {i.role_family:<20} {i.interview_type:<13} {i.level:<10} "
        f"voice {'on ' if i.voice else 'off'}  {result.verdict.upper()}"
    )
    if result.overall_score is not None:
        line += f"  score {result.overall_score:g}"
    return line


def format_report(run: RunResult) -> str:
    """The totals, then every problem, failures first."""
    counts = {"ok": 0, WARN: 0, FAIL: 0}
    for r in run.results:
        counts[r.verdict] += 1
    lines = [
        f"{len(run.results)} interviews played: {counts['ok']} ok, "
        f"{counts[WARN]} with warnings, {counts[FAIL]} failed."
    ]
    lines += _timing_lines(run.results)
    for severity in (FAIL, WARN):
        found = [
            (r, p) for r in run.results for p in r.problems if p.severity == severity
        ]
        if found:
            lines.append(f"\n{severity.upper()}:")
            lines += [f"  {r.interview.id} {p.check}: {p.detail}" for r, p in found]
    if run.not_run:
        lines.append("\nNot run:")
        lines += [f"  {name}: {why}" for name, why in run.not_run]
    return "\n".join(lines)


def _timing_lines(results: Sequence[InterviewResult]) -> list[str]:
    turns = [s for r in results for s in r.respond_seconds]
    feedback = [r.feedback_seconds for r in results if r.feedback_seconds is not None]
    lines = []
    if turns:
        lines.append(
            f"Answers: {sum(turns) / len(turns):.1f} s on average, slowest {max(turns):.1f} s."
        )
    if feedback:
        lines.append(
            f"Feedback: {sum(feedback) / len(feedback):.1f} s on average, "
            f"slowest {max(feedback):.1f} s."
        )
    return lines


def write_csv(results: Sequence[InterviewResult], path: Path) -> Path:
    """One row for each interview."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(CSV_COLUMNS)
        for r in results:
            i = r.interview
            turns = r.respond_seconds
            writer.writerow(
                [
                    i.id,
                    i.role_family,
                    i.interview_type,
                    i.level,
                    "on" if i.voice else "off",
                    i.max_questions,
                    r.answers_sent,
                    r.verdict,
                    " | ".join(str(p) for p in r.problems),
                    r.stopped_at,
                    _seconds(r.start_seconds),
                    _seconds(sum(turns) / len(turns)) if turns else "",
                    _seconds(max(turns)) if turns else "",
                    _seconds(r.feedback_seconds),
                    "" if r.overall_score is None else r.overall_score,
                    r.rubric_ref,
                    r.first_question[:160].replace("\n", " "),
                    r.session_id,
                ]
            )
    return path


def _seconds(value: float | None) -> str:
    return "" if value is None else f"{value:.1f}"


# ── the command line ────────────────────────────────────────────────────────


def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.run_qa",
        description="Play the end-to-end QA interviews through the running app and check them.",
    )
    parser.add_argument(
        "--per-family",
        type=int,
        default=PER_FAMILY,
        help=f"interviews to play for each family, 1 to {PER_FAMILY} (default {PER_FAMILY})",
    )
    parser.add_argument(
        "--skip-first",
        type=int,
        default=0,
        help="leave out the first N interviews of each family (1 after a run of "
        "--per-family 1, to play the rest and no interview twice)",
    )
    parser.add_argument(
        "--family",
        action="append",
        default=[],
        help="only this role family (repeatable)",
    )
    parser.add_argument(
        "--case",
        action="append",
        default=[],
        help="only this interview id (repeatable)",
    )
    parser.add_argument(
        "--max-questions",
        type=int,
        help="ask this many questions in every interview (4 to 6 fits every type)",
    )
    parser.add_argument(
        "--hindi-probe",
        action="store_true",
        help="also play one interview whose second answer is typed in Hindi",
    )
    parser.add_argument(
        "--base-url", default=DEFAULT_BASE_URL, help="where the app runs"
    )
    parser.add_argument(
        "--gap",
        type=float,
        default=DEFAULT_GAP_SECONDS,
        help=f"seconds between calls that use the model (default {DEFAULT_GAP_SECONDS:g})",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"seconds to wait for one reply (default {DEFAULT_TIMEOUT_SECONDS:g})",
    )
    parser.add_argument("--out", metavar="CSV", help="where to write the results")
    parser.add_argument(
        "--dry-run", action="store_true", help="show the plan, call nothing"
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    transport: httpx.BaseTransport | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    results_dir: Path = RESULTS_DIR,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    args = _make_parser().parse_args(argv)
    if not 0 <= args.gap <= MAX_GAP_SECONDS:
        print(
            f"--gap must be between 0 and {MAX_GAP_SECONDS:g} seconds.", file=sys.stderr
        )
        return 1
    if not 0 <= args.skip_first < PER_FAMILY:
        print(f"--skip-first must be from 0 to {PER_FAMILY - 1}.", file=sys.stderr)
        return 1
    if args.timeout <= 0:
        print("--timeout must be more than 0 seconds.", file=sys.stderr)
        return 1
    try:
        interviews = build_matrix(
            per_family=args.per_family,
            families=args.family or None,
            max_questions=args.max_questions,
        )
        probe = [hindi_probe(args.max_questions)] if args.hindi_probe else []
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    interviews = [i for i in interviews if i.position >= args.skip_first]
    if not interviews:
        print("No interview matches these options.", file=sys.stderr)
        return 1
    if args.case:
        unknown = sorted(set(args.case) - {i.id for i in interviews})
        if unknown:
            print(
                f"No such interview in this plan: {', '.join(unknown)}", file=sys.stderr
            )
            return 1
        interviews = [i for i in interviews if i.id in args.case]
    interviews += probe

    print(plan_text(interviews, args.gap))
    if args.dry_run:
        print("\nDry run: nothing was sent to the app.")
        return 0

    began = now()
    out = Path(args.out) if args.out else results_dir / f"qa_{stamp(began)}.csv"
    run = RunResult()
    with httpx.Client(
        base_url=args.base_url, timeout=args.timeout, transport=transport
    ) as client:
        api = Api(client, gap=args.gap, sleep=sleep, clock=clock)
        try:
            email, token = sign_in(api)
            print(f"\nQA candidate: {email} (it stays in your local database)\n")
            run = run_all(api, token, interviews, progress=print)
        except StopRun as stop:
            run.stopped = str(stop)

    if run.results:
        print()
        print(format_report(run))
        print(f"\nResults: {write_csv(run.results, out)}")
    if run.stopped:
        print(f"\nThe run stopped: {run.stopped}", file=sys.stderr)
        return 2
    return 3 if any(r.verdict == FAIL for r in run.results) else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
