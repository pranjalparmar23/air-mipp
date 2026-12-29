"""The checks of the end-to-end QA run: is one reply of the interview API right?

Phase 9 task 17. `evals/run_qa.py` plays each interview of `evals/qa_matrix.py` through the
real HTTP API and hands every reply to a function here. A function takes what the API
answered (the status code and the JSON body) and what was asked, and returns a list of
`Problem`s: empty when the reply is right. Nothing here calls anything: no network, no
database, no model, so the checks have their own tests and the runner's tests can use fake
replies.

A `Problem` is a `fail` (the app did something wrong) or a `warn` (worth a look, but the
interview worked: a slow reply, a question too long to read aloud, an empty summary).

What is checked, and why it is a fact the app promises (see docs/api/api-reference.md):

    start      the status; a session id; a first question; question 1 of `max_questions`;
               `config` echoes the family, level, type, length, language and voice that
               were asked for
    each turn  the status; the question is real text; the number of the question and
               `session_complete` follow the count of answers; no question is asked
               twice; a panel or board question starts with the member whose turn it is
               (`<name>:`, in the order of the interviewer guide); no question is one the
               protected-topics list forbids; no leaked JSON or code fence; short enough
               to be read aloud
    finished   one more answer is refused with 409; the session holds every question and
               every answer, in order
    feedback   one score from 0 to 10 for each dimension of the rubric of the type, in
               the rubric's order; the overall score is their weighted mean; the rubric
               echoed is the one in the registry; no parse error; strengths, improvements
               and a summary; the same feedback when it is asked for again

The closing message of the last turn is plain text, not a question, so it gets only the
checks that fit a message.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.registry import get_interviewer_guide, get_rubric
from app.safety.protected_topics import normalise_question, question_topics

from evals.qa_matrix import QAInterview

FAIL = "fail"
WARN = "warn"

# A reply slower than this (seconds) is reported, not failed: the free Groq tier is slow
# when it is busy. Feedback is a longer call than a question.
SLOW_SECONDS = {"start": 45.0, "respond": 45.0, "session": 10.0, "feedback": 90.0}

# `…/speak` refuses a question longer than this (413), so a longer one cannot be heard
# with the Orpheus voice.
MAX_SPOKEN_CHARS = 600

# Scores and the overall score are rounded to one decimal, so the weighted mean of the
# rounded scores can be off by one half of a step.
OVERALL_TOLERANCE = 0.06

WEIGHT_TOLERANCE = 1e-6
MAX_SHORT_LABEL = 16
_LEAK_PATTERNS = ("```", "as an ai language model", "as a large language model")


@dataclass(frozen=True)
class Problem:
    """One thing that was wrong (`fail`) or worth a look (`warn`) in a reply."""

    check: str
    detail: str
    severity: str = FAIL

    def __str__(self) -> str:
        return f"{self.severity}: {self.check} — {self.detail}"


def verdict(problems: Sequence[Problem]) -> str:
    """`fail` if any problem is a failure, `warn` if there are only warnings, else `ok`."""
    if any(p.severity == FAIL for p in problems):
        return FAIL
    return WARN if problems else "ok"


def _fail(check: str, detail: str) -> Problem:
    return Problem(check, detail, FAIL)


def _warn(check: str, detail: str) -> Problem:
    return Problem(check, detail, WARN)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def check_status(
    call: str, status: int, expected: Sequence[int] = (200,)
) -> list[Problem]:
    """The HTTP status of a call. A 5xx is reported as a server error."""
    if status in expected:
        return []
    if status >= 500:
        return [_fail("status", f"{call}: the server failed with {status}")]
    wanted = " or ".join(str(code) for code in expected)
    return [_fail("status", f"{call}: expected {wanted}, got {status}")]


def check_latency(call: str, seconds: float | None) -> list[Problem]:
    """A call that took longer than `SLOW_SECONDS` for its kind (a warning)."""
    limit = SLOW_SECONDS.get(call)
    if seconds is None or limit is None or seconds <= limit:
        return []
    return [_warn("slow", f"{call} took {seconds:.0f} s (more than {limit:.0f} s)")]


def expected_speaker(interview_type: str, number: int) -> str | None:
    """The member of a panel or board whose turn it is for question `number`, or None for
    an interview with one interviewer. The order is the interviewer guide's."""
    guide = get_interviewer_guide(interview_type)
    voice = guide.voice_for(number) if guide is not None else None
    return voice.name if voice is not None else None


def check_question(
    text: Any, interview_type: str, number: int, closing: bool = False
) -> list[Problem]:
    """One interviewer message: `number` is the question's place in the interview (1 for the
    first). `closing` is the message that ends the interview, which is not a question.
    """
    body = _text(text)
    if not body:
        return [_fail("question", f"question {number} is empty")]
    problems: list[Problem] = []
    lowered = body.lower()
    if body[0] in "{[" or any(mark in lowered for mark in _LEAK_PATTERNS):
        problems.append(_fail("leak", f"question {number} looks like raw model output"))
    if len(body) > MAX_SPOKEN_CHARS:
        problems.append(
            _warn(
                "long_question",
                f"question {number} has {len(body)} characters, so the Orpheus voice "
                f"cannot read it (limit {MAX_SPOKEN_CHARS})",
            )
        )
    if closing:
        return problems
    speaker = expected_speaker(interview_type, number)
    if speaker is not None and not body.startswith(f"{speaker}:"):
        problems.append(
            _fail(
                "speaker",
                f"question {number} of a {interview_type} interview should begin "
                f"'{speaker}:', it begins '{body[:30]}'",
            )
        )
    topics = question_topics(body)
    if topics:
        problems.append(
            _fail(
                "protected_topic",
                f"question {number} touches a protected topic ({', '.join(topics)})",
            )
        )
    return problems


def check_not_repeated(question: str, earlier: Sequence[str]) -> list[Problem]:
    """A question that is the same, once case and punctuation are ignored, as an earlier one."""
    wanted = normalise_question(question)
    if wanted and any(normalise_question(q) == wanted for q in earlier):
        return [_fail("repeated_question", "the same question was asked twice")]
    return []


def check_config(interview: QAInterview, config: Any) -> list[Problem]:
    """`config` echoes the set-up that was asked for."""
    if not isinstance(config, Mapping):
        return [_fail("config", "the reply has no config")]
    problems = []
    asked = {
        "role_family": interview.role_family,
        "level": interview.level,
        "interview_type": interview.interview_type,
        "max_questions": interview.max_questions,
        "language": "en",
        "voice": interview.voice,
    }
    for key, want in asked.items():
        if config.get(key) != want:
            problems.append(
                _fail(
                    "config", f"config.{key} is {config.get(key)!r}, asked for {want!r}"
                )
            )
    for key in ("role_family_label", "level_label", "interview_type_label"):
        if not _text(config.get(key)):
            problems.append(_fail("config", f"config.{key} is empty"))
    minutes = config.get("minutes")
    if not _is_number(minutes) or minutes <= 0:
        problems.append(_fail("config", f"config.minutes is {minutes!r}"))
    return problems


def check_start(
    interview: QAInterview, status: int, body: Any, seconds: float | None = None
) -> list[Problem]:
    """The reply of `POST /api/candidate/interview/start`."""
    problems = check_status("start", status, (200, 201))
    problems += check_latency("start", seconds)
    if problems and verdict(problems) == FAIL:
        return problems
    if not isinstance(body, Mapping):
        return problems + [_fail("shape", "start: the reply is not a JSON object")]
    if not _text(body.get("session_id")):
        problems.append(_fail("session", "start: no session_id"))
    problems += check_question(body.get("question"), interview.interview_type, 1)
    if body.get("question_number") != 1:
        problems.append(
            _fail(
                "question_number", f"start: {body.get('question_number')!r}, expected 1"
            )
        )
    if body.get("max_questions") != interview.max_questions:
        problems.append(
            _fail(
                "max_questions",
                f"start: {body.get('max_questions')!r}, asked for {interview.max_questions}",
            )
        )
    return problems + check_config(interview, body.get("config"))


def check_turn(
    interview: QAInterview,
    answers: int,
    status: int,
    body: Any,
    earlier: Sequence[str] = (),
    seconds: float | None = None,
) -> list[Problem]:
    """The reply of `POST …/respond` after the `answers`-th answer (1 is the first).

    `earlier` holds the questions asked so far, to catch a question asked twice."""
    problems = check_status(f"respond {answers}", status)
    problems += check_latency("respond", seconds)
    if verdict(problems) == FAIL:
        return problems
    if not isinstance(body, Mapping):
        return problems + [
            _fail("shape", f"respond {answers}: the reply is not a JSON object")
        ]
    last = answers >= interview.max_questions
    if body.get("session_complete") is not last:
        problems.append(
            _fail(
                "session_complete",
                f"after answer {answers} of {interview.max_questions} it is "
                f"{body.get('session_complete')!r}, expected {last}",
            )
        )
    # The number of the question to answer next; it stops at the last one.
    number = min(answers + 1, interview.max_questions)
    if body.get("question_number") != number:
        problems.append(
            _fail(
                "question_number",
                f"after answer {answers} it is {body.get('question_number')!r}, "
                f"expected {number}",
            )
        )
    if body.get("max_questions") != interview.max_questions:
        problems.append(
            _fail(
                "max_questions",
                f"respond {answers}: {body.get('max_questions')!r}, "
                f"expected {interview.max_questions}",
            )
        )
    question = body.get("question")
    problems += check_question(
        question, interview.interview_type, answers + 1, closing=last
    )
    if not last and isinstance(question, str):
        problems += check_not_repeated(question, earlier)
    return problems


def check_refused_after_complete(status: int) -> list[Problem]:
    """One more answer to a finished interview must be refused with 409."""
    if status == 409:
        return []
    return [
        _fail(
            "after_complete", f"an answer to a finished interview got {status}, not 409"
        )
    ]


def check_session(
    interview: QAInterview,
    status: int,
    body: Any,
    questions: Sequence[str],
    answers: Sequence[str],
    feedback_ready: bool,
    seconds: float | None = None,
) -> list[Problem]:
    """The reply of `GET …/interview/{id}` after the interview: every message is there, in
    order. `questions` are the interviewer messages the run saw (the first question, then the
    reply to each answer, so the closing message is the last); `answers` the answers sent.
    """
    problems = check_status("session", status)
    problems += check_latency("session", seconds)
    if verdict(problems) == FAIL:
        return problems
    if not isinstance(body, Mapping):
        return problems + [_fail("shape", "session: the reply is not a JSON object")]
    expected: list[tuple[str, str]] = []
    for index, question in enumerate(questions):
        expected.append(("interviewer", question))
        if index < len(answers):
            expected.append(("candidate", answers[index]))
    messages = body.get("messages")
    seen = [
        (m.get("role"), m.get("content"))
        for m in (messages if isinstance(messages, list) else [])
        if isinstance(m, Mapping)
    ]
    if seen != expected:
        problems.append(
            _fail(
                "messages",
                f"the session holds {len(seen)} messages, expected {len(expected)} "
                "(every question and answer, in order)",
            )
        )
    if body.get("session_complete") is not True:
        problems.append(_fail("session_complete", "the session is not marked complete"))
    if body.get("feedback_ready") is not feedback_ready:
        problems.append(
            _fail(
                "feedback_ready",
                f"feedback_ready is {body.get('feedback_ready')!r}, expected {feedback_ready}",
            )
        )
    if body.get("question_number") != interview.max_questions:
        problems.append(
            _fail(
                "question_number",
                f"session: {body.get('question_number')!r}, expected {interview.max_questions}",
            )
        )
    return problems + check_config(interview, body.get("config"))


def _check_rubric(interview: QAInterview, rubric: Any) -> list[Problem]:
    """The `rubric` of a feedback is the rubric of the interview type in the registry."""
    expected = get_rubric(interview.interview_type)
    if not isinstance(rubric, Mapping):
        return [_fail("rubric", "the feedback has no rubric")]
    problems = []
    if rubric.get("ref") != expected.ref:
        problems.append(
            _fail("rubric", f"ref is {rubric.get('ref')!r}, expected {expected.ref!r}")
        )
    dims = rubric.get("dimensions")
    if not isinstance(dims, list) or [
        d.get("key") if isinstance(d, Mapping) else None for d in dims
    ] != [d.key for d in expected.dimensions]:
        return problems + [
            _fail("rubric", "the dimensions are not the rubric's, in order")
        ]
    for sent, want in zip(dims, expected.dimensions):
        if not _text(sent.get("label")):
            problems.append(_fail("rubric", f"{want.key} has no label"))
        short = _text(sent.get("short"))
        if not short or len(short) > MAX_SHORT_LABEL:
            problems.append(
                _fail("rubric", f"{want.key} has a bad short name {short!r}")
            )
        weight = sent.get("weight")
        if not _is_number(weight) or abs(weight - want.weight) > WEIGHT_TOLERANCE:
            problems.append(
                _fail(
                    "rubric",
                    f"{want.key} has weight {weight!r}, expected {want.weight}",
                )
            )
    return problems


def check_feedback(
    interview: QAInterview, status: int, body: Any, seconds: float | None = None
) -> list[Problem]:
    """The reply of `GET …/interview/{id}/feedback` for an interview of the matrix."""
    problems = check_status("feedback", status)
    problems += check_latency("feedback", seconds)
    if verdict(problems) == FAIL:
        return problems
    if not isinstance(body, Mapping):
        return problems + [_fail("shape", "feedback: the reply is not a JSON object")]
    if body.get("parse_error"):
        return problems + [
            _fail("parse_error", "the evaluator's answer could not be read")
        ]
    rubric = get_rubric(interview.interview_type)
    problems += _check_rubric(interview, body.get("rubric"))

    scores = body.get("scores")
    keys = [d.key for d in rubric.dimensions]
    if not isinstance(scores, Mapping) or list(scores) != keys:
        problems.append(
            _fail("scores", f"the scores are not one for each of {keys}, in that order")
        )
        scores = None
    elif not all(_is_number(v) and 0 <= v <= 10 for v in scores.values()):
        problems.append(
            _fail("scores", f"a score is not a number from 0 to 10: {dict(scores)}")
        )
        scores = None
    elif not any(scores.values()):
        problems.append(
            _fail("scores", "every score is 0 (the fallback, not an evaluation)")
        )

    overall = body.get("overall_score")
    if not _is_number(overall) or not 0 <= overall <= 10:
        problems.append(
            _fail("overall_score", f"not a number from 0 to 10: {overall!r}")
        )
    elif scores is not None:
        mean = sum(d.weight * scores[d.key] for d in rubric.dimensions)
        if abs(mean - overall) > OVERALL_TOLERANCE:
            problems.append(
                _fail(
                    "overall_score",
                    f"is {overall}, the weighted mean of the scores is {mean:.2f}",
                )
            )

    for field in ("strengths", "improvements"):
        items = body.get(field)
        if not isinstance(items, list) or not all(_text(i) for i in items):
            problems.append(_fail(field, f"{field} is not a list of texts"))
        elif not items:
            problems.append(_warn(field, f"{field} is empty"))
    if not _text(body.get("summary")):
        problems.append(_warn("summary", "the summary is empty"))
    if body.get("delivery") is not None:
        problems.append(
            _fail("delivery", "an interview answered by typing has delivery numbers")
        )
    return problems


def check_feedback_again(first: Any, second: Any) -> list[Problem]:
    """Feedback is made once and kept: asking again gives the same scores and text."""
    if not isinstance(first, Mapping) or not isinstance(second, Mapping):
        return [_fail("feedback_cached", "a feedback reply is not a JSON object")]
    changed = [
        key
        for key in (
            "scores",
            "overall_score",
            "strengths",
            "improvements",
            "summary",
            "rubric",
        )
        if first.get(key) != second.get(key)
    ]
    if changed:
        return [_fail("feedback_cached", f"asked again, {', '.join(changed)} changed")]
    return []
