"""Fake but correct replies of the interview API, for the QA tests (Phase 9, task 17).

Each builder gives the reply a working app would give for an interview of the QA matrix,
so a test can change one thing and see the check name it.
"""

from typing import Any

from app.registry import get_rubric
from evals.qa_checks import expected_speaker
from evals.qa_matrix import QAInterview, build_matrix

CLOSING = "That's all the questions I have — thank you for your time."


def interview_of(interview_type: str = "technical") -> QAInterview:
    """The first interview of the matrix of this type."""
    return next(i for i in build_matrix() if i.interview_type == interview_type)


def question_text(interview: QAInterview, number: int) -> str:
    """A question as the app gives it: a panel or board member's name comes first."""
    label = expected_speaker(interview.interview_type, number)
    body = f"What is the hardest part of question {number} for you?"
    return f"{label}: {body}" if label else body


def config_body(interview: QAInterview) -> dict[str, Any]:
    return {
        "role_family": interview.role_family,
        "role_family_label": "A family",
        "level": interview.level,
        "level_label": "A level",
        "interview_type": interview.interview_type,
        "interview_type_label": "A type",
        "max_questions": interview.max_questions,
        "minutes": 30,
        "language": "en",
        "voice": interview.voice,
    }


def start_body(interview: QAInterview, **changes: Any) -> dict[str, Any]:
    body = {
        "session_id": "11111111-2222-3333-4444-555555555555",
        "question": question_text(interview, 1),
        "question_number": 1,
        "max_questions": interview.max_questions,
        "sources": [],
        "notice": "from general knowledge",
        "config": config_body(interview),
    }
    return {**body, **changes}


def turn_body(interview: QAInterview, answers: int, **changes: Any) -> dict[str, Any]:
    """The reply after the `answers`-th answer."""
    last = answers >= interview.max_questions
    body = {
        "question": CLOSING if last else question_text(interview, answers + 1),
        "session_complete": last,
        "question_number": min(answers + 1, interview.max_questions),
        "max_questions": interview.max_questions,
    }
    return {**body, **changes}


def questions_of(interview: QAInterview) -> list[str]:
    """Every interviewer message of a whole interview: the questions, then the closing."""
    return [
        question_text(interview, n) for n in range(1, interview.max_questions + 1)
    ] + [CLOSING]


def answers_of(interview: QAInterview) -> list[str]:
    return list(interview.answers[: interview.max_questions])


def session_body(
    interview: QAInterview, feedback_ready: bool = False, **changes: Any
) -> dict[str, Any]:
    """The session after the whole interview, with every message."""
    questions, answers = questions_of(interview), answers_of(interview)
    messages = []
    for index, question in enumerate(questions):
        messages.append({"role": "interviewer", "content": question})
        if index < len(answers):
            messages.append({"role": "candidate", "content": answers[index]})
    body = {
        "session_id": "11111111-2222-3333-4444-555555555555",
        "company": "",
        "role": interview.role,
        "messages": messages,
        "question_number": interview.max_questions,
        "max_questions": interview.max_questions,
        "session_complete": True,
        "feedback_ready": feedback_ready,
        "sources": [],
        "notice": None,
        "config": config_body(interview),
    }
    return {**body, **changes}


def rubric_body(interview: QAInterview) -> dict[str, Any]:
    rubric = get_rubric(interview.interview_type)
    return {
        "id": rubric.id,
        "version": rubric.version,
        "ref": rubric.ref,
        "dimensions": [
            {
                "key": d.key,
                "label": d.key.title(),
                "short": d.key[:12],
                "weight": d.weight,
            }
            for d in rubric.dimensions
        ],
    }


def feedback_body(interview: QAInterview, **changes: Any) -> dict[str, Any]:
    rubric = get_rubric(interview.interview_type)
    scores = {d.key: 5.0 + n * 0.5 for n, d in enumerate(rubric.dimensions)}
    overall = round(sum(d.weight * scores[d.key] for d in rubric.dimensions), 1)
    body = {
        "scores": scores,
        "overall_score": overall,
        "strengths": ["Clear and calm."],
        "improvements": ["Give a number."],
        "summary": "A steady interview.",
        "parse_error": False,
        "delivery": None,
        "rubric": rubric_body(interview),
    }
    return {**body, **changes}
