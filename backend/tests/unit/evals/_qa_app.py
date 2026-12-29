"""A fake interview app for the QA runner tests (Phase 9, task 17).

`FakeApp` is an `httpx` transport that answers like the real API does for a candidate: it
registers and signs in, starts interviews, takes answers, closes the interview with the
fixed closing message, refuses an answer after the end with 409, keeps the feedback once it
is made, and refuses a call without the right token with 401. A test breaks one thing with
`app.change(route, ...)` and runs the runner against it. No network, no model.
"""

import json
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs

import httpx

from evals.qa_matrix import QAInterview
from tests.unit.evals._qa_replies import (
    CLOSING,
    config_body,
    feedback_body,
    question_text,
)

TOKEN = "fake-access-token"

# (status, body) -> (status, body): a test's way of breaking a reply.
Change = Callable[[int, Any], tuple[int, Any]]


class FakeClock:
    """Time that only moves when something sleeps or the fake app takes its time."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class FakeApp:
    def __init__(self, clock: FakeClock | None = None) -> None:
        self.clock = clock or FakeClock()
        self.calls: list[str] = []  # "start", "respond", "session", "feedback", ...
        self.answers: list[str] = []  # every answer that was sent, in order
        self.bodies: list[dict[str, Any]] = []  # every JSON body that was sent
        self.registered: dict[str, str] = {}
        self.delays: dict[str, float] = {}  # seconds the app takes, by route
        self._changes: dict[str, list[tuple[Callable[[int], bool], Change]]] = {}
        self._count: dict[str, int] = {}
        self._sessions: dict[str, dict[str, Any]] = {}
        self._feedback: dict[str, dict[str, Any]] = {}
        self.down = False

    # ── how a test breaks the app ──────────────────────────────────────────

    def change(
        self, route: str, change: Change, when: Callable[[int], bool] = lambda n: True
    ):
        """Change the reply of `route` on the calls (counted from 1) where `when(n)` holds."""
        self._changes.setdefault(route, []).append((when, change))

    def fail(
        self,
        route: str,
        status: int = 500,
        when: Callable[[int], bool] = lambda n: True,
    ):
        self.change(route, lambda _s, _b: (status, {"detail": "boom"}), when)

    def count(self, route: str) -> int:
        return self._count.get(route, 0)

    # ── the transport ──────────────────────────────────────────────────────

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("connection refused", request=request)
        route, status, body = self._route(request)
        self.calls.append(route)
        n = self._count[route] = self._count.get(route, 0) + 1
        for when, change in self._changes.get(route, []):
            if when(n):
                status, body = change(status, body)
        self.clock.now += self.delays.get(route, 0.0)
        if isinstance(body, str):
            return httpx.Response(status, text=body)
        return httpx.Response(status, json=body)

    def _route(self, request: httpx.Request) -> tuple[str, int, Any]:
        path = request.url.path
        if path == "/api/auth/register":
            data = json.loads(request.content)
            self.bodies.append(data)
            self.registered[data["email"]] = data["password"]
            return "register", 201, {"user_id": "u1", "email": data["email"]}
        if path == "/api/auth/login":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            ok = self.registered.get(form.get("username", "")) == form.get("password")
            if ok:
                return (
                    "login",
                    200,
                    {
                        "access_token": TOKEN,
                        "refresh_token": "r",
                        "role": "candidate",
                    },
                )
            return "login", 401, {"detail": "bad login"}
        if request.headers.get("authorization") != f"Bearer {TOKEN}":
            return "unauthorised", 401, {"detail": "Not authenticated"}
        if path == "/api/candidate/interview/start":
            return self._start(json.loads(request.content))
        parts = path.split(
            "/"
        )  # '', api, candidate, interview, <id>, [respond|feedback]
        sid = parts[4]
        session = self._sessions.get(sid)
        if session is None:
            return "missing", 404, {"detail": "Interview session not found."}
        tail = parts[5] if len(parts) > 5 else ""
        if tail == "respond":
            return self._respond(session, json.loads(request.content))
        if tail == "feedback":
            return self._feedback_of(session)
        return "session", 200, self._session_body(session)

    def _start(self, payload: dict[str, Any]) -> tuple[str, int, Any]:
        self.bodies.append(payload)
        interview = QAInterview(
            id="fake",
            role_family=payload["role_family"],
            role=payload["role"],
            level=payload["level"],
            interview_type=payload["interview_type"],
            voice=payload["voice"],
            max_questions=payload["max_questions"],
            answers=(),
            position=0,
        )
        sid = f"s{len(self._sessions) + 1}"
        self._sessions[sid] = {
            "interview": interview,
            "messages": [("interviewer", question_text(interview, 1))],
            "feedback": None,
        }
        return (
            "start",
            200,
            {
                "session_id": sid,
                "question": question_text(interview, 1),
                "question_number": 1,
                "max_questions": interview.max_questions,
                "sources": [],
                "notice": "from general knowledge",
                "config": config_body(interview),
            },
        )

    def _respond(
        self, session: dict[str, Any], data: dict[str, Any]
    ) -> tuple[str, int, Any]:
        interview: QAInterview = session["interview"]
        answered = sum(1 for role, _ in session["messages"] if role == "candidate")
        if session["feedback"] is None and not data["response"].strip():
            return "respond", 400, {"detail": "Response must not be empty."}
        if answered >= interview.max_questions or session["feedback"] is not None:
            return (
                "respond",
                409,
                {"detail": "This interview is already complete — view your feedback."},
            )
        self.answers.append(data["response"])
        answered += 1
        last = answered >= interview.max_questions
        question = CLOSING if last else question_text(interview, answered + 1)
        session["messages"] += [
            ("candidate", data["response"]),
            ("interviewer", question),
        ]
        return (
            "respond",
            200,
            {
                "question": question,
                "session_complete": last,
                "question_number": min(answered + 1, interview.max_questions),
                "max_questions": interview.max_questions,
            },
        )

    def _session_body(self, session: dict[str, Any]) -> dict[str, Any]:
        interview: QAInterview = session["interview"]
        answered = sum(1 for role, _ in session["messages"] if role == "candidate")
        return {
            "session_id": "x",
            "company": "",
            "role": interview.role,
            "messages": [{"role": r, "content": c} for r, c in session["messages"]],
            "question_number": min(answered + 1, interview.max_questions),
            "max_questions": interview.max_questions,
            "session_complete": answered >= interview.max_questions,
            "feedback_ready": session["feedback"] is not None,
            "sources": [],
            "notice": None,
            "config": config_body(interview),
        }

    def _feedback_of(self, session: dict[str, Any]) -> tuple[str, int, Any]:
        interview: QAInterview = session["interview"]
        if session["feedback"] is None:
            session["feedback"] = feedback_body(interview)
        return "feedback", 200, session["feedback"]
