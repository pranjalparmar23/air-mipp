"""Unit tests for InterviewService.

The agents, Redis and the four thin Postgres methods are all replaced with
in-memory fakes, so these tests exercise the orchestration logic only:
completion rules, ownership, cache-vs-DB history handling, feedback caching, and
the knowledge sources / notice that the opening question passes on to the app.
"""

import inspect
import logging
import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.agents.shared.evaluation_agent import EvaluationAgent
from app.agents.shared.memory_agent import MemoryAgent
from app.services import interview_service as interview_module
from app.services.delivery_metrics import combine
from app.services.delivery_report import answer_entry
from app.services.interview_config import build_config, default_config, from_stored
from app.services.interview_service import (
    CLOSING_MESSAGE,
    MAX_QUESTIONS,
    NO_COMPANY,
    InterviewService,
)
from tests.unit.agents.test_memory_agent import FakeRedis
from tests.unit.services.test_delivery_store import StoreRedis, spoken
from tests.unit.services.test_voice_quota_service import FakeClock

USER_ID = str(uuid.uuid4())
OTHER_USER_ID = str(uuid.uuid4())


SOURCE = {
    "title": "Behavioral interview guide",
    "url": "https://example.com/behavioral",
    "licence": "CC BY-NC-SA 4.0",
    "attribution": "Behavioral interview guide (example.com)",
}
NOTICE = "Not based on our reviewed sources."


class FakeInterviewer:
    """Returns the same shape as InterviewAgent.start_session().

    Set `sources` / `notice` to script a grounded or an ungrounded opening question.
    """

    def __init__(self, sources=None, notice=None):
        self.sources = sources or []
        self.notice = notice
        self.followup_calls: list[dict] = []
        self.start_calls: list[dict] = []

    async def start_session(self, company, role, max_questions=6, **extra):
        # `extra` is the config, which only a session with a set-up is started with
        self.start_calls.append(
            {"company": company, "role": role, "max_questions": max_questions, **extra}
        )
        return {
            "question": f"Opening for {role} at {company}",
            "session_started": True,
            "grounded": bool(self.sources),
            "sources": list(self.sources),
            "notice": self.notice,
        }

    async def followup(self, history, response, **kwargs):
        self.followup_calls.append({"history": list(history), **kwargs})
        return f"Follow-up #{kwargs['question_number']}"


class FakeEvaluator:
    def __init__(self, parse_error=False):
        self.calls = 0
        self.parse_error = parse_error
        self.keywords: list[set[str]] = []  # the keyword arguments of each call
        self.companies: list[str] = []  # the company of each call
        self.spoken_answers: list[int] | None = None  # as of the latest call
        self.scoring: list[dict] = []  # rubric, level and role_family of each call

    async def evaluate_interview(
        self, history, *, company="", role="", spoken_answers=(), **scoring
    ):
        self.calls += 1
        # Only these may come with a rubric; anything else is a mistake in the service.
        assert set(scoring) <= {"rubric", "level", "role_family"}, scoring
        self.keywords.append({"company", "role", "spoken_answers", *scoring})
        self.companies.append(company)
        self.spoken_answers = list(spoken_answers)
        self.scoring.append(scoring)
        rubric = scoring.get("rubric")
        result = {
            "scores": {
                "communication": 8.0,
                "technical_knowledge": 6.0,
                "problem_solving": 7.0,
                "confidence": 7.0,
            },
            "overall_score": 7.0,
            "strengths": ["Clear"],
            "improvements": ["Be specific"],
            "summary": "Good.",
        }
        if rubric is not None:
            # as the real agent answers: one score for each rubric dimension, and the
            # entry that says how the interview was scored
            result["scores"] = {key: 7.0 for key in rubric.keys}
            result["rubric"] = EvaluationAgent._rubric_info(rubric)
        if self.parse_error:
            result["_parse_error"] = True
        return result


class BrokenRedis:
    """Every call fails, like an unreachable Redis."""

    def __getattr__(self, name):
        async def _fail(*args, **kwargs):
            raise ConnectionError("redis down")

        return _fail


@pytest.fixture
def redis():
    return FakeRedis()


@pytest.fixture
def svc(monkeypatch, redis):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    service = InterviewService()
    service.interviewer = FakeInterviewer()
    service.evaluator = FakeEvaluator()
    service.memory_factory = lambda sid: MemoryAgent(sid, client=redis)

    rows: dict[uuid.UUID, dict] = {}
    service.rows = rows  # exposed for assertions
    # The delivery store has its own fake Redis, so a test can see its keys.
    service.delivery_redis = StoreRedis(FakeClock())
    service.delivery.client = service.delivery_redis

    async def create_row(
        session_id,
        user_id,
        company,
        role,
        history,
        sources=None,
        notice=None,
        config=None,
    ):
        rows[session_id] = {
            "id": session_id,
            "user_id": str(user_id),
            "company": company,
            "role": role,
            "history": list(history),
            "feedback": None,
            "sources": list(sources or []),
            "notice": notice,
            "delivery": [],
            "config": config,
        }

    async def get_row(session_id, user_id):
        try:
            sid = uuid.UUID(session_id)
        except ValueError:
            raise HTTPException(404, "Interview session not found.")
        row = rows.get(sid)
        if row is None or row["user_id"] != str(user_id):
            raise HTTPException(404, "Interview session not found.")
        return {k: v for k, v in row.items() if k != "user_id"}

    async def save_history(session_id, history):
        rows[session_id]["history"] = list(history)

    async def save_feedback(session_id, feedback):
        rows[session_id]["feedback"] = feedback

    async def save_delivery(session_id, entries):
        rows[session_id]["delivery"] = list(entries)

    service._create_row = create_row
    service._get_row = get_row
    service._save_history = save_history
    service._save_feedback = save_feedback
    service._save_delivery = save_delivery
    return service


async def _start(svc):
    return await svc.start_session("Amazon", "SDE II", USER_ID)


async def _answer(svc, sid, text="my answer", clips=()):
    return await svc.process_response(sid, text, USER_ID, clips)


async def _recording(svc, sid, metrics=None):
    """A recording as /transcribe leaves it: its numbers are kept, and it has a name."""
    return await svc.delivery.save(sid, metrics or spoken())


def _delivery(svc, sid):
    return svc.rows[uuid.UUID(sid)]["delivery"]


# ── start ─────────────────────────────────────────────────────────────


class TestStart:
    @pytest.mark.asyncio
    async def test_creates_session_and_returns_first_question(self, svc, redis):
        result = await _start(svc)

        assert result["question"] == "Opening for SDE II at Amazon"
        assert result["question_number"] == 1
        assert result["max_questions"] == MAX_QUESTIONS
        sid = uuid.UUID(result["session_id"])
        assert svc.rows[sid]["history"] == [
            {"role": "ai", "content": result["question"]}
        ]
        # Redis cache seeded too
        cached = await MemoryAgent(result["session_id"], client=redis).get_history()
        assert cached == svc.rows[sid]["history"]

    @pytest.mark.asyncio
    async def test_passes_sources_on_to_the_caller(self, svc):
        svc.interviewer = FakeInterviewer(sources=[SOURCE])

        result = await _start(svc)

        assert result["sources"] == [SOURCE]
        assert result["notice"] is None

    @pytest.mark.asyncio
    async def test_passes_the_notice_on_when_nothing_reviewed_matched(self, svc):
        svc.interviewer = FakeInterviewer(notice=NOTICE)

        result = await _start(svc)

        assert result["sources"] == []
        assert result["notice"] == NOTICE

    @pytest.mark.asyncio
    async def test_agent_result_without_sources_still_works(self, svc):
        """An agent result with only a question gives an empty list and no notice."""

        class BareInterviewer(FakeInterviewer):
            async def start_session(self, company, role, max_questions=6, **extra):
                return {"question": "Opening"}

        svc.interviewer = BareInterviewer()

        result = await _start(svc)

        assert result["question"] == "Opening"
        assert result["sources"] == []
        assert result["notice"] is None

    @pytest.mark.asyncio
    async def test_sources_and_notice_are_saved_on_the_session_row(self, svc):
        svc.interviewer = FakeInterviewer(sources=[SOURCE], notice=NOTICE)

        result = await _start(svc)

        row = svc.rows[uuid.UUID(result["session_id"])]
        assert row["sources"] == [SOURCE]
        assert row["notice"] == NOTICE

    @pytest.mark.asyncio
    async def test_nothing_to_save_gives_an_empty_list_and_no_notice(self, svc):
        result = await _start(svc)

        row = svc.rows[uuid.UUID(result["session_id"])]
        assert row["sources"] == []
        assert row["notice"] is None

    @pytest.mark.asyncio
    async def test_sources_stay_out_of_the_history_and_the_cache(self, svc, redis):
        svc.interviewer = FakeInterviewer(sources=[SOURCE], notice=NOTICE)

        result = await _start(svc)

        row = svc.rows[uuid.UUID(result["session_id"])]
        assert all(set(m) == {"role", "content"} for m in row["history"])
        cached = await MemoryAgent(result["session_id"], client=redis).get_history()
        assert all(set(m) == {"role", "content"} for m in cached)

    @pytest.mark.asyncio
    async def test_later_responses_carry_no_sources(self, svc):
        svc.interviewer = FakeInterviewer(sources=[SOURCE])
        started = await _start(svc)

        reply = await _answer(svc, started["session_id"])

        assert "sources" not in reply
        assert "notice" not in reply

    @pytest.mark.asyncio
    async def test_company_and_role_trimmed(self, svc):
        result = await svc.start_session("  Google ", " SWE  ", USER_ID)
        sid = uuid.UUID(result["session_id"])
        assert svc.rows[sid]["company"] == "Google"
        assert svc.rows[sid]["role"] == "SWE"

    @pytest.mark.asyncio
    async def test_bad_user_id_rejected(self, svc):
        with pytest.raises(HTTPException) as exc:
            await svc.start_session("A", "B", "not-a-uuid")
        assert exc.value.status_code == 401


# ── respond ───────────────────────────────────────────────────────────


class TestRespond:
    @pytest.mark.asyncio
    async def test_returns_followup_and_persists(self, svc):
        sid = (await _start(svc))["session_id"]

        result = await _answer(svc, sid, "I build APIs.")

        assert result["question"] == "Follow-up #2"
        assert result["session_complete"] is False
        assert result["question_number"] == 2
        history = svc.rows[uuid.UUID(sid)]["history"]
        assert [m["role"] for m in history] == ["ai", "human", "ai"]
        assert history[1]["content"] == "I build APIs."

    @pytest.mark.asyncio
    async def test_followup_gets_context(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid)

        call = svc.interviewer.followup_calls[0]
        assert call["company"] == "Amazon"
        assert call["role"] == "SDE II"
        assert call["question_number"] == 2
        assert call["max_questions"] == MAX_QUESTIONS
        # history handed to the agent already includes the latest answer
        assert call["history"][-1] == {"role": "human", "content": "my answer"}

    @pytest.mark.asyncio
    async def test_blank_response_rejected(self, svc):
        sid = (await _start(svc))["session_id"]
        with pytest.raises(HTTPException) as exc:
            await _answer(svc, sid, "   ")
        assert exc.value.status_code == 400

    @pytest.mark.asyncio
    async def test_final_answer_completes_interview_without_llm_call(self, svc):
        sid = (await _start(svc))["session_id"]

        results = [await _answer(svc, sid) for _ in range(MAX_QUESTIONS)]

        assert [r["session_complete"] for r in results] == [False] * (
            MAX_QUESTIONS - 1
        ) + [True]
        assert results[-1]["question"] == CLOSING_MESSAGE
        # the closing message is not LLM-generated
        assert len(svc.interviewer.followup_calls) == MAX_QUESTIONS - 1

    @pytest.mark.asyncio
    async def test_answer_after_completion_is_conflict(self, svc):
        sid = (await _start(svc))["session_id"]
        for _ in range(MAX_QUESTIONS):
            await _answer(svc, sid)

        with pytest.raises(HTTPException) as exc:
            await _answer(svc, sid)
        assert exc.value.status_code == 409

    @pytest.mark.asyncio
    async def test_answer_after_feedback_is_conflict(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid)
        await svc.generate_feedback(sid, USER_ID)

        with pytest.raises(HTTPException) as exc:
            await _answer(svc, sid)
        assert exc.value.status_code == 409


# ── ownership / ids ───────────────────────────────────────────────────


class TestAccessControl:
    @pytest.mark.asyncio
    async def test_other_users_session_is_404(self, svc):
        sid = (await _start(svc))["session_id"]

        for call in (
            svc.process_response(sid, "hi", OTHER_USER_ID),
            svc.generate_feedback(sid, OTHER_USER_ID),
            svc.get_session(sid, OTHER_USER_ID),
        ):
            with pytest.raises(HTTPException) as exc:
                await call
            assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_real_get_row_rejects_malformed_ids_before_touching_db(self):
        # Bound to the real class method (no fakes): bad UUIDs must 404 immediately.
        for sid, uid in (("not-a-uuid", USER_ID), (str(uuid.uuid4()), "nope")):
            with pytest.raises(HTTPException) as exc:
                await InterviewService._get_row(object(), sid, uid)
            assert exc.value.status_code == 404


# ── cache vs database ─────────────────────────────────────────────────


class TestHistoryRecovery:
    @pytest.mark.asyncio
    async def test_expired_redis_falls_back_to_db_and_reseeds(self, svc, redis):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid, "first answer")
        redis.lists.clear()  # simulate TTL expiry

        result = await _answer(svc, sid, "second answer")

        # conversation continued from the DB copy, not from scratch
        assert result["question_number"] == 3
        call = svc.interviewer.followup_calls[-1]
        assert [m["content"] for m in call["history"] if m["role"] == "human"] == [
            "first answer",
            "second answer",
        ]
        cached = await MemoryAgent(sid, client=redis).get_history()
        assert cached == svc.rows[uuid.UUID(sid)]["history"]

    @pytest.mark.asyncio
    async def test_redis_outage_does_not_break_the_interview(self, svc):
        sid = (await _start(svc))["session_id"]
        svc.memory_factory = lambda s: MemoryAgent(s, client=BrokenRedis())

        result = await _answer(svc, sid, "still works")

        assert result["question"] == "Follow-up #2"
        history = svc.rows[uuid.UUID(sid)]["history"]
        assert history[-2]["content"] == "still works"

    @pytest.mark.asyncio
    async def test_stale_cache_loses_to_longer_db_history(self, svc, redis):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid, "a1")
        # cache falls behind the database (e.g. a failed cache write earlier)
        redis.lists[f"interview:history:{sid}"] = redis.lists[
            f"interview:history:{sid}"
        ][:1]

        await _answer(svc, sid, "a2")

        humans = [
            m["content"]
            for m in svc.rows[uuid.UUID(sid)]["history"]
            if m["role"] == "human"
        ]
        assert humans == ["a1", "a2"]


# ── feedback ──────────────────────────────────────────────────────────


class TestFeedback:
    @pytest.mark.asyncio
    async def test_requires_at_least_one_answer(self, svc):
        sid = (await _start(svc))["session_id"]
        with pytest.raises(HTTPException) as exc:
            await svc.generate_feedback(sid, USER_ID)
        assert exc.value.status_code == 400
        assert svc.evaluator.calls == 0

    @pytest.mark.asyncio
    async def test_generated_saved_and_cached(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid)

        first = await svc.generate_feedback(sid, USER_ID)
        second = await svc.generate_feedback(sid, USER_ID)

        assert first["overall_score"] == 7.0
        assert first["parse_error"] is False
        assert second["scores"] == first["scores"]
        assert svc.evaluator.calls == 1  # second call served from the DB copy
        assert svc.rows[uuid.UUID(sid)]["feedback"] is not None

    @pytest.mark.asyncio
    async def test_early_finish_allowed_before_all_questions(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid)
        await _answer(svc, sid)
        result = await svc.generate_feedback(sid, USER_ID)
        assert result["overall_score"] == 7.0

    @pytest.mark.asyncio
    async def test_parse_error_is_flagged_and_not_cached(self, svc):
        svc.evaluator = FakeEvaluator(parse_error=True)
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid)

        first = await svc.generate_feedback(sid, USER_ID)
        assert first["parse_error"] is True
        assert svc.rows[uuid.UUID(sid)]["feedback"] is None

        await svc.generate_feedback(sid, USER_ID)
        assert svc.evaluator.calls == 2  # retried, since nothing was cached


# ── get_session ───────────────────────────────────────────────────────


class TestGetSession:
    @pytest.mark.asyncio
    async def test_fresh_session(self, svc):
        sid = (await _start(svc))["session_id"]
        state = await svc.get_session(sid, USER_ID)

        assert state["company"] == "Amazon"
        assert state["role"] == "SDE II"
        assert state["messages"] == [
            {"role": "interviewer", "content": "Opening for SDE II at Amazon"}
        ]
        assert state["question_number"] == 1
        assert state["session_complete"] is False
        assert state["feedback_ready"] is False

    @pytest.mark.asyncio
    async def test_returns_the_saved_sources_and_notice(self, svc):
        svc.interviewer = FakeInterviewer(sources=[SOURCE], notice=NOTICE)
        sid = (await _start(svc))["session_id"]

        state = await svc.get_session(sid, USER_ID)

        assert state["sources"] == [SOURCE]
        assert state["notice"] == NOTICE

    @pytest.mark.asyncio
    async def test_sources_survive_the_conversation_and_the_cache(self, svc, redis):
        svc.interviewer = FakeInterviewer(sources=[SOURCE])
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid)
        await MemoryAgent(
            sid, client=redis
        ).clear()  # cache expired: the row is the only copy

        state = await svc.get_session(sid, USER_ID)

        assert state["sources"] == [SOURCE]
        assert len(state["messages"]) == 3

    @pytest.mark.asyncio
    async def test_session_without_sources_has_an_empty_list_and_no_notice(self, svc):
        sid = (await _start(svc))["session_id"]
        state = await svc.get_session(sid, USER_ID)
        assert state["sources"] == []
        assert state["notice"] is None

    @pytest.mark.asyncio
    async def test_session_saved_before_sources_were_stored_still_loads(self, svc):
        """An old row has no sources or notice; the screen must still get an answer."""
        sid = (await _start(svc))["session_id"]
        original = svc._get_row

        async def old_row(session_id, user_id):
            row = await original(session_id, user_id)
            return {**row, "sources": [], "notice": None}

        svc._get_row = old_row
        state = await svc.get_session(sid, USER_ID)
        assert state["sources"] == []
        assert state["notice"] is None

    @pytest.mark.asyncio
    async def test_complete_and_feedback_flags(self, svc):
        sid = (await _start(svc))["session_id"]
        for _ in range(MAX_QUESTIONS):
            await _answer(svc, sid)
        state = await svc.get_session(sid, USER_ID)
        assert state["session_complete"] is True
        assert state["question_number"] == MAX_QUESTIONS
        assert state["feedback_ready"] is False

        await svc.generate_feedback(sid, USER_ID)
        assert (await svc.get_session(sid, USER_ID))["feedback_ready"] is True

    @pytest.mark.asyncio
    async def test_feedback_before_finishing_marks_session_complete(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid)
        await svc.generate_feedback(sid, USER_ID)
        assert (await svc.get_session(sid, USER_ID))["session_complete"] is True


# ── delivery numbers (Phase 8, task 10) ───────────────────────────────


class TestSpokenAnswers:
    @pytest.mark.asyncio
    async def test_the_numbers_of_a_spoken_answer_are_saved_with_its_number(self, svc):
        sid = (await _start(svc))["session_id"]
        metrics = spoken(words=87)
        clip = await _recording(svc, sid, metrics)

        await _answer(svc, sid, clips=[clip])

        assert _delivery(svc, sid) == [answer_entry(1, metrics)]

    @pytest.mark.asyncio
    async def test_each_answer_gets_its_own_number(self, svc):
        sid = (await _start(svc))["session_id"]
        first, second = spoken(words=10), spoken(words=20)

        await _answer(svc, sid, clips=[await _recording(svc, sid, first)])
        await _answer(svc, sid)  # typed
        await _answer(svc, sid, clips=[await _recording(svc, sid, second)])

        assert _delivery(svc, sid) == [answer_entry(1, first), answer_entry(3, second)]

    @pytest.mark.asyncio
    async def test_a_typed_answer_has_no_entry(self, svc):
        sid = (await _start(svc))["session_id"]

        await _answer(svc, sid)

        assert _delivery(svc, sid) == []

    @pytest.mark.asyncio
    async def test_the_recordings_of_one_answer_are_added_together(self, svc):
        sid = (await _start(svc))["session_id"]
        first, second = spoken(words=40, seconds=15.0), spoken(words=25, seconds=9.0)
        clips = [
            await _recording(svc, sid, first),
            await _recording(svc, sid, second),
        ]

        await _answer(svc, sid, clips=clips)

        assert _delivery(svc, sid) == [answer_entry(1, combine([first, second]))]

    @pytest.mark.asyncio
    async def test_a_recording_counts_once(self, svc):
        sid = (await _start(svc))["session_id"]
        clip = await _recording(svc, sid)

        await _answer(svc, sid, clips=[clip])
        await _answer(svc, sid, clips=[clip])

        assert [e["answer"] for e in _delivery(svc, sid)] == [1]

    @pytest.mark.asyncio
    async def test_an_unknown_recording_is_ignored_and_the_answer_goes_through(
        self, svc
    ):
        sid = (await _start(svc))["session_id"]

        result = await _answer(svc, sid, clips=["f" * 32, "not an id"])

        assert result["question"] == "Follow-up #2"
        assert _delivery(svc, sid) == []

    @pytest.mark.asyncio
    async def test_a_recording_of_another_interview_is_ignored(self, svc):
        sid = (await _start(svc))["session_id"]
        other = (await _start(svc))["session_id"]
        clip = await _recording(svc, other)

        await _answer(svc, sid, clips=[clip])

        assert _delivery(svc, sid) == []
        assert len(await svc.delivery.take(other, [clip])) == 1  # still there

    @pytest.mark.asyncio
    async def test_earlier_entries_are_kept(self, svc):
        sid = (await _start(svc))["session_id"]
        first, second = spoken(words=11), spoken(words=22)

        await _answer(svc, sid, clips=[await _recording(svc, sid, first)])
        await _answer(svc, sid, clips=[await _recording(svc, sid, second)])

        assert [e["words"] for e in _delivery(svc, sid)] == [11, 22]

    @pytest.mark.asyncio
    async def test_the_last_answer_can_be_spoken_too(self, svc):
        sid = (await _start(svc))["session_id"]
        for _ in range(MAX_QUESTIONS - 1):
            await _answer(svc, sid)
        clip = await _recording(svc, sid)

        result = await _answer(svc, sid, clips=[clip])

        assert result["session_complete"] is True
        assert [e["answer"] for e in _delivery(svc, sid)] == [MAX_QUESTIONS]

    @pytest.mark.asyncio
    async def test_a_spelling_of_the_interview_id_does_not_matter(self, svc):
        sid = (await _start(svc))["session_id"]
        clip = await _recording(svc, sid)

        # The route passes the id as it is in the URL.
        await svc.process_response(sid.upper(), "my answer", USER_ID, [clip])

        assert [e["answer"] for e in _delivery(svc, sid)] == [1]

    @pytest.mark.asyncio
    async def test_the_numbers_stay_out_of_the_history_and_the_cache(self, svc, redis):
        sid = (await _start(svc))["session_id"]
        clip = await _recording(svc, sid)

        await _answer(svc, sid, clips=[clip])

        history = svc.rows[uuid.UUID(sid)]["history"]
        assert all(set(m) == {"role", "content"} for m in history)
        assert "speaking_seconds" not in str(redis.lists)

    @pytest.mark.asyncio
    async def test_the_interviewer_is_not_told_about_delivery(self, svc):
        sid = (await _start(svc))["session_id"]
        clip = await _recording(svc, sid)

        await _answer(svc, sid, clips=[clip])

        call = svc.interviewer.followup_calls[0]
        assert "speaking_seconds" not in str(call)
        assert "delivery" not in call

    @pytest.mark.asyncio
    async def test_the_numbers_are_saved_after_the_answer(self, svc):
        sid = (await _start(svc))["session_id"]
        clip = await _recording(svc, sid)
        order = []
        save_history, save_delivery = svc._save_history, svc._save_delivery

        async def history(*args):
            order.append("history")
            await save_history(*args)

        async def delivery(*args):
            order.append("delivery")
            await save_delivery(*args)

        svc._save_history, svc._save_delivery = history, delivery

        await _answer(svc, sid, clips=[clip])

        assert order == ["history", "delivery"]


class TestSpokenAnswersThatFail:
    @pytest.mark.asyncio
    async def test_a_request_that_fails_leaves_the_recordings_for_a_retry(self, svc):
        sid = (await _start(svc))["session_id"]
        metrics = spoken(words=33)
        clip = await _recording(svc, sid, metrics)

        async def broken(*args, **kwargs):
            raise RuntimeError("the interviewer is down")

        svc.interviewer.followup = broken
        with pytest.raises(RuntimeError):
            await _answer(svc, sid, clips=[clip])
        del svc.interviewer.followup  # the fake's own method is back
        await _answer(svc, sid, clips=[clip])

        assert _delivery(svc, sid) == [answer_entry(1, metrics)]

    @pytest.mark.asyncio
    async def test_a_refused_answer_leaves_the_recordings(self, svc):
        sid = (await _start(svc))["session_id"]
        clip = await _recording(svc, sid)

        with pytest.raises(HTTPException):
            await _answer(svc, sid, text="   ", clips=[clip])

        assert len(await svc.delivery.take(sid, [clip])) == 1

    @pytest.mark.asyncio
    async def test_an_answer_to_a_finished_interview_leaves_the_recordings(self, svc):
        sid = (await _start(svc))["session_id"]
        for _ in range(MAX_QUESTIONS):
            await _answer(svc, sid)
        clip = await _recording(svc, sid)

        with pytest.raises(HTTPException) as exc:
            await _answer(svc, sid, clips=[clip])

        assert exc.value.status_code == 409
        assert len(await svc.delivery.take(sid, [clip])) == 1

    @pytest.mark.asyncio
    async def test_someone_elses_interview_does_not_use_up_the_recordings(self, svc):
        sid = (await _start(svc))["session_id"]
        clip = await _recording(svc, sid)

        with pytest.raises(HTTPException) as exc:
            await svc.process_response(sid, "hi", OTHER_USER_ID, [clip])

        assert exc.value.status_code == 404
        assert len(await svc.delivery.take(sid, [clip])) == 1

    @pytest.mark.asyncio
    async def test_redis_being_down_does_not_stop_the_answer(self, svc):
        sid = (await _start(svc))["session_id"]
        clip = await _recording(svc, sid)
        svc.delivery_redis.down = True

        result = await _answer(svc, sid, clips=[clip])

        assert result["question"] == "Follow-up #2"
        assert _delivery(svc, sid) == []
        assert svc._count_answers(svc.rows[uuid.UUID(sid)]["history"]) == 1

    @pytest.mark.asyncio
    async def test_a_failure_to_save_the_numbers_does_not_stop_the_answer(
        self, svc, caplog
    ):
        sid = (await _start(svc))["session_id"]
        clip = await _recording(svc, sid, spoken(words=4321))

        async def broken(session_id, entries):
            raise ConnectionError("postgres is down")

        svc._save_delivery = broken

        with caplog.at_level(logging.WARNING):
            result = await _answer(svc, sid, clips=[clip])

        assert result["question"] == "Follow-up #2"
        assert svc._count_answers(svc.rows[uuid.UUID(sid)]["history"]) == 1
        assert "Delivery numbers not saved (ConnectionError)" in caplog.text
        assert "postgres is down" not in caplog.text
        assert "4321" not in caplog.text

    @pytest.mark.asyncio
    async def test_a_session_row_without_the_column_still_works(self, svc):
        sid = (await _start(svc))["session_id"]
        clip = await _recording(svc, sid)
        original = svc._get_row

        async def old_row(session_id, user_id):
            row = await original(session_id, user_id)
            del row["delivery"]
            return row

        svc._get_row = old_row

        await _answer(svc, sid, clips=[clip])

        assert [e["answer"] for e in _delivery(svc, sid)] == [1]


class TestDeliveryFeedback:
    @pytest.mark.asyncio
    async def test_nothing_spoken_gives_no_report_and_no_spoken_answers(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid)

        result = await svc.generate_feedback(sid, USER_ID)

        assert result["delivery"] is None
        assert svc.evaluator.spoken_answers == []

    @pytest.mark.asyncio
    async def test_spoken_answers_are_reported(self, svc):
        sid = (await _start(svc))["session_id"]
        first, third = spoken(words=100), spoken(words=50)
        await _answer(svc, sid, clips=[await _recording(svc, sid, first)])
        await _answer(svc, sid)
        await _answer(svc, sid, clips=[await _recording(svc, sid, third)])

        result = await svc.generate_feedback(sid, USER_ID)

        report = result["delivery"]
        assert report["answers_spoken"] == 2
        assert report["answers_total"] == 3
        assert [a["answer"] for a in report["per_answer"]] == [1, 3]
        assert report["overall"]["words"] == 150

    @pytest.mark.asyncio
    async def test_the_evaluator_is_told_which_answers_were_spoken(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid, clips=[await _recording(svc, sid)])
        await _answer(svc, sid)
        await _answer(svc, sid, clips=[await _recording(svc, sid)])

        await svc.generate_feedback(sid, USER_ID)

        assert svc.evaluator.spoken_answers == [1, 3]

    @pytest.mark.asyncio
    async def test_the_evaluator_gets_no_numbers_about_delivery(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid, clips=[await _recording(svc, sid)])

        await svc.generate_feedback(sid, USER_ID)

        # nothing about delivery: only the answers' numbers and how to score them
        assert svc.evaluator.keywords == [
            {"company", "role", "spoken_answers", "rubric", "level", "role_family"}
        ]

    @pytest.mark.asyncio
    async def test_delivery_does_not_change_the_scores(self, svc):
        typed = (await _start(svc))["session_id"]
        said = (await _start(svc))["session_id"]
        await _answer(svc, typed)
        await _answer(
            svc,
            said,
            clips=[await _recording(svc, said, spoken(fillers={"um": 40}))],
        )

        plain = await svc.generate_feedback(typed, USER_ID)
        spoken_result = await svc.generate_feedback(said, USER_ID)

        for field in (
            "scores",
            "overall_score",
            "strengths",
            "improvements",
            "summary",
        ):
            assert spoken_result[field] == plain[field]

    @pytest.mark.asyncio
    async def test_the_report_is_not_saved_with_the_feedback(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid, clips=[await _recording(svc, sid)])

        await svc.generate_feedback(sid, USER_ID)

        assert "delivery" not in svc.rows[uuid.UUID(sid)]["feedback"]

    @pytest.mark.asyncio
    async def test_the_cached_feedback_still_has_the_report(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid, clips=[await _recording(svc, sid, spoken(words=70))])
        first = await svc.generate_feedback(sid, USER_ID)

        second = await svc.generate_feedback(sid, USER_ID)

        assert svc.evaluator.calls == 1
        assert second["delivery"] == first["delivery"]
        assert second["delivery"]["overall"]["words"] == 70

    @pytest.mark.asyncio
    async def test_a_feedback_that_failed_to_parse_still_has_the_report(self, svc):
        svc.evaluator = FakeEvaluator(parse_error=True)
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid, clips=[await _recording(svc, sid)])

        result = await svc.generate_feedback(sid, USER_ID)

        assert result["parse_error"] is True
        assert result["delivery"]["answers_spoken"] == 1

    @pytest.mark.asyncio
    async def test_the_total_is_the_answers_given_so_far(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid, clips=[await _recording(svc, sid)])
        await _answer(svc, sid)

        result = await svc.generate_feedback(sid, USER_ID)

        assert result["delivery"]["answers_total"] == 2

    @pytest.mark.asyncio
    async def test_damaged_entries_are_ignored(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid)
        await _answer(svc, sid)
        svc.rows[uuid.UUID(sid)]["delivery"] = [
            "junk",
            {"answer": 1, "words": "many"},
            {"answer": 99, **spoken().to_dict()},  # there is no 99th answer
            answer_entry(2, spoken(words=64)),
        ]

        result = await svc.generate_feedback(sid, USER_ID)

        assert [a["answer"] for a in result["delivery"]["per_answer"]] == [2]
        assert svc.evaluator.spoken_answers == [2]

    @pytest.mark.asyncio
    async def test_a_session_saved_before_the_column_existed_has_no_report(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid)
        original = svc._get_row

        async def old_row(session_id, user_id):
            row = await original(session_id, user_id)
            del row["delivery"]
            return row

        svc._get_row = old_row

        result = await svc.generate_feedback(sid, USER_ID)

        assert result["delivery"] is None

    @pytest.mark.asyncio
    async def test_a_null_column_has_no_report(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid)
        svc.rows[uuid.UUID(sid)]["delivery"] = None

        assert (await svc.generate_feedback(sid, USER_ID))["delivery"] is None


class TestSignature:
    def test_voice_clips_come_last_and_are_optional(self):
        parameters = inspect.signature(InterviewService.process_response).parameters

        assert list(parameters) == [
            "self",
            "session_id",
            "response",
            "user_id",
            "voice_clips",
        ]
        assert parameters["voice_clips"].default == ()


class FakeDb:
    """Stands in for an AsyncSessionLocal() session that holds one row."""

    def __init__(self, row):
        self.row = row
        self.commits = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, query):
        return SimpleNamespace(scalar_one_or_none=lambda: self.row)

    async def get(self, model, key):
        return self.row

    async def commit(self):
        self.commits += 1


def stored_row(**changes):
    values = {
        "company": "Amazon",
        "role": "SDE II",
        "history": [{"role": "ai", "content": "Q?"}],
        "feedback": None,
        "opening_sources": None,
        "opening_notice": None,
        "delivery": None,
        "config": None,
    }
    values.update(changes)
    return SimpleNamespace(**values)


@pytest.fixture
def real(monkeypatch):
    """A service whose Postgres methods are the real ones, on a fake session."""
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    service = InterviewService()

    def use(row):
        db = FakeDb(row)
        monkeypatch.setattr(interview_module, "AsyncSessionLocal", lambda: db)
        return db

    service.use = use
    return service


class TestDeliveryColumn:
    @pytest.mark.asyncio
    async def test_the_saved_entries_are_read_with_the_row(self, real):
        entries = [answer_entry(1, spoken())]
        real.use(stored_row(delivery=entries))

        row = await real._get_row(str(uuid.uuid4()), str(uuid.uuid4()))

        assert row["delivery"] == entries

    @pytest.mark.asyncio
    async def test_a_null_column_is_read_as_an_empty_list(self, real):
        real.use(stored_row(delivery=None))

        row = await real._get_row(str(uuid.uuid4()), str(uuid.uuid4()))

        assert row["delivery"] == []

    @pytest.mark.asyncio
    async def test_the_entries_are_written_to_the_delivery_column(self, real):
        row = stored_row()
        db = real.use(row)
        entries = [answer_entry(2, spoken())]

        await real._save_delivery(uuid.uuid4(), entries)

        assert row.delivery == entries
        assert row.feedback is None
        assert db.commits == 1

    @pytest.mark.asyncio
    async def test_the_column_gets_a_new_list_so_the_change_is_noticed(self, real):
        row = stored_row()
        real.use(row)
        entries = [answer_entry(2, spoken())]

        await real._save_delivery(uuid.uuid4(), entries)

        assert row.delivery is entries  # a new object, not the old list edited

    @pytest.mark.asyncio
    async def test_a_session_that_is_gone_is_not_an_error(self, real):
        db = real.use(None)

        await real._save_delivery(uuid.uuid4(), [answer_entry(1, spoken())])

        assert db.commits == 0


# ── How the interview is set up (Phase 9, task 5, step 3) ────────────────────


def _config(**choices):
    return build_config(**choices)


class TestStartWithAConfig:
    @pytest.mark.asyncio
    async def test_no_config_is_the_default_interview(self, svc):
        result = await _start(svc)

        assert result["max_questions"] == MAX_QUESTIONS
        assert result["config"] == default_config().describe()
        assert svc.interviewer.start_calls[0]["max_questions"] == MAX_QUESTIONS

    @pytest.mark.asyncio
    async def test_the_default_is_saved_too(self, svc):
        result = await _start(svc)

        saved = svc.rows[uuid.UUID(result["session_id"])]["config"]
        assert saved == default_config().to_stored()

    @pytest.mark.asyncio
    async def test_the_chosen_size_goes_to_the_interviewer_and_the_answer(self, svc):
        config = _config(interview_type="technical", max_questions=4)

        result = await svc.start_session("Amazon", "SDE II", USER_ID, config=config)

        assert svc.interviewer.start_calls[0]["max_questions"] == 4
        assert result["max_questions"] == 4
        assert result["question_number"] == 1

    @pytest.mark.asyncio
    async def test_the_config_is_described_in_the_answer(self, svc):
        config = _config(
            role_family="sales", level="senior", interview_type="panel", voice=True
        )

        result = await svc.start_session(
            "Acme", "Account Executive", USER_ID, config=config
        )

        assert result["config"] == config.describe()
        assert result["config"]["role_family"] == "sales"
        assert result["config"]["interview_type"] == "panel"
        assert result["config"]["voice"] is True

    @pytest.mark.asyncio
    async def test_the_config_is_saved_in_its_stored_form(self, svc):
        config = _config(role_family="data", level="entry", interview_type="case")

        result = await svc.start_session("Acme", "Analyst", USER_ID, config=config)

        saved = svc.rows[uuid.UUID(result["session_id"])]["config"]
        assert saved == config.to_stored()

    @pytest.mark.asyncio
    async def test_the_old_call_still_works(self, svc):
        result = await svc.start_session("Amazon", "SDE II", USER_ID)

        assert result["question_number"] == 1
        assert result["config"]["interview_type"] == "general"


class TestWithoutACompany:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("company", [None, "", "   "])
    async def test_a_missing_company_is_saved_as_empty(self, svc, company):
        result = await svc.start_session(company, "Marketing Manager", USER_ID)

        row = svc.rows[uuid.UUID(result["session_id"])]
        assert row["company"] == ""
        assert svc.interviewer.start_calls[0]["company"] == ""

    @pytest.mark.asyncio
    async def test_the_followups_say_the_company(self, svc):
        result = await svc.start_session(None, "Marketing Manager", USER_ID)

        await _answer(svc, result["session_id"])

        assert svc.interviewer.followup_calls[0]["company"] == NO_COMPANY

    @pytest.mark.asyncio
    async def test_the_evaluator_says_the_company(self, svc):
        result = await svc.start_session(None, "Marketing Manager", USER_ID)
        await _answer(svc, result["session_id"])

        await svc.generate_feedback(result["session_id"], USER_ID)

        assert svc.evaluator.companies == [NO_COMPANY]

    @pytest.mark.asyncio
    async def test_a_given_company_is_passed_as_it_is(self, svc):
        sid = (await _start(svc))["session_id"]

        await _answer(svc, sid)
        await svc.generate_feedback(sid, USER_ID)

        assert svc.interviewer.followup_calls[0]["company"] == "Amazon"
        assert svc.evaluator.companies == ["Amazon"]

    @pytest.mark.asyncio
    async def test_the_session_is_read_back_with_an_empty_company(self, svc):
        result = await svc.start_session(None, "Marketing Manager", USER_ID)

        state = await svc.get_session(result["session_id"], USER_ID)

        assert state["company"] == ""
        assert state["role"] == "Marketing Manager"


class TestTheSizeOfTheInterview:
    @pytest.mark.asyncio
    async def test_a_short_interview_ends_after_its_own_number_of_answers(self, svc):
        config = _config(interview_type="technical", max_questions=3)
        sid = (await svc.start_session("A", "B", USER_ID, config=config))["session_id"]

        results = [await _answer(svc, sid) for _ in range(3)]

        assert [r["session_complete"] for r in results] == [False, False, True]
        assert [r["question_number"] for r in results] == [2, 3, 3]
        assert all(r["max_questions"] == 3 for r in results)
        assert results[-1]["question"] == CLOSING_MESSAGE
        assert len(svc.interviewer.followup_calls) == 2

    @pytest.mark.asyncio
    async def test_the_followups_are_told_the_size(self, svc):
        config = _config(interview_type="technical", max_questions=3)
        sid = (await svc.start_session("A", "B", USER_ID, config=config))["session_id"]

        await _answer(svc, sid)
        await _answer(svc, sid)

        calls = svc.interviewer.followup_calls
        assert [c["max_questions"] for c in calls] == [3, 3]
        assert [c["question_number"] for c in calls] == [2, 3]

    @pytest.mark.asyncio
    async def test_one_more_answer_than_the_size_is_a_conflict(self, svc):
        config = _config(interview_type="technical", max_questions=3)
        sid = (await svc.start_session("A", "B", USER_ID, config=config))["session_id"]
        for _ in range(3):
            await _answer(svc, sid)

        with pytest.raises(HTTPException) as caught:
            await _answer(svc, sid)

        assert caught.value.status_code == 409

    @pytest.mark.asyncio
    async def test_a_long_interview_runs_past_the_default(self, svc):
        config = _config(interview_type="technical", max_questions=10)
        sid = (await svc.start_session("A", "B", USER_ID, config=config))["session_id"]

        results = [await _answer(svc, sid) for _ in range(MAX_QUESTIONS)]

        assert not any(r["session_complete"] for r in results)
        state = await svc.get_session(sid, USER_ID)
        assert state["session_complete"] is False
        assert state["question_number"] == MAX_QUESTIONS + 1
        assert state["max_questions"] == 10

    @pytest.mark.asyncio
    async def test_the_session_is_complete_after_its_own_number_of_answers(self, svc):
        config = _config(interview_type="technical", max_questions=3)
        sid = (await svc.start_session("A", "B", USER_ID, config=config))["session_id"]
        for _ in range(3):
            await _answer(svc, sid)

        state = await svc.get_session(sid, USER_ID)

        assert state["session_complete"] is True
        assert state["question_number"] == 3
        assert state["max_questions"] == 3

    @pytest.mark.asyncio
    async def test_feedback_works_for_a_short_interview(self, svc):
        config = _config(interview_type="technical", max_questions=3)
        sid = (await svc.start_session("A", "B", USER_ID, config=config))["session_id"]
        for _ in range(3):
            await _answer(svc, sid)

        feedback = await svc.generate_feedback(sid, USER_ID)

        assert feedback["overall_score"] == 7.0

    @pytest.mark.asyncio
    async def test_a_session_saved_before_configs_existed_runs_the_default_length(
        self, svc
    ):
        sid = (await _start(svc))["session_id"]
        svc.rows[uuid.UUID(sid)]["config"] = None  # how an old row reads

        results = [await _answer(svc, sid) for _ in range(MAX_QUESTIONS)]

        assert [r["session_complete"] for r in results] == [False] * (
            MAX_QUESTIONS - 1
        ) + [True]
        assert results[-1]["max_questions"] == MAX_QUESTIONS

    @pytest.mark.asyncio
    async def test_an_old_session_is_read_back_as_the_default_interview(self, svc):
        sid = (await _start(svc))["session_id"]
        svc.rows[uuid.UUID(sid)]["config"] = None

        state = await svc.get_session(sid, USER_ID)

        assert state["config"] == default_config().describe()
        assert state["max_questions"] == MAX_QUESTIONS

    @pytest.mark.asyncio
    async def test_a_saved_size_outside_todays_range_is_still_honoured(self, svc):
        sid = (await _start(svc))["session_id"]
        svc.rows[uuid.UUID(sid)]["config"] = {
            **default_config().to_stored(),
            "interview_type": "technical",
            "max_questions": 12,
        }

        state = await svc.get_session(sid, USER_ID)

        assert state["max_questions"] == 12
        assert state["config"]["interview_type"] == "technical"


class TestReadingTheConfigBack:
    @pytest.mark.asyncio
    async def test_get_session_describes_the_saved_config(self, svc):
        config = _config(role_family="hr", level="lead", interview_type="board")
        sid = (await svc.start_session("A", "B", USER_ID, config=config))["session_id"]

        state = await svc.get_session(sid, USER_ID)

        assert state["config"] == config.describe()
        assert state["max_questions"] == config.max_questions

    @pytest.mark.asyncio
    async def test_the_start_and_the_read_back_agree(self, svc):
        config = _config(role_family="finance", interview_type="situational")
        started = await svc.start_session("A", "B", USER_ID, config=config)

        state = await svc.get_session(started["session_id"], USER_ID)

        assert state["config"] == started["config"]

    @pytest.mark.asyncio
    async def test_someone_elses_session_is_still_not_found(self, svc):
        sid = (await _start(svc))["session_id"]

        with pytest.raises(HTTPException) as caught:
            await svc.get_session(sid, OTHER_USER_ID)

        assert caught.value.status_code == 404


class AddingDb:
    """Stands in for an AsyncSessionLocal() session that keeps what is added."""

    def __init__(self):
        self.added = []
        self.commits = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def add(self, item):
        self.added.append(item)

    async def commit(self):
        self.commits += 1


class TestTheConfigColumn:
    @pytest.mark.asyncio
    async def test_it_is_read_with_the_row(self, real):
        stored = default_config().to_stored()
        real.use(stored_row(config=stored))

        row = await real._get_row(str(uuid.uuid4()), str(uuid.uuid4()))

        assert row["config"] == stored

    @pytest.mark.asyncio
    async def test_a_null_column_is_read_as_none(self, real):
        real.use(stored_row(config=None))

        row = await real._get_row(str(uuid.uuid4()), str(uuid.uuid4()))

        assert row["config"] is None

    @pytest.mark.asyncio
    async def test_it_is_written_when_the_row_is_created(self, real, monkeypatch):
        db = AddingDb()
        monkeypatch.setattr(interview_module, "AsyncSessionLocal", lambda: db)
        stored = _config(interview_type="panel").to_stored()

        await real._create_row(uuid.uuid4(), uuid.uuid4(), "A", "B", [], config=stored)

        assert [item.config for item in db.added] == [stored]
        assert db.commits == 1

    @pytest.mark.asyncio
    async def test_a_row_created_without_one_has_none(self, real, monkeypatch):
        db = AddingDb()
        monkeypatch.setattr(interview_module, "AsyncSessionLocal", lambda: db)

        await real._create_row(uuid.uuid4(), uuid.uuid4(), "A", "B", [])

        assert [item.config for item in db.added] == [None]


def test_the_default_length_comes_from_the_registry():
    assert MAX_QUESTIONS == default_config().max_questions == 6


def test_start_session_takes_the_config_as_a_keyword_with_a_default():
    parameters = inspect.signature(InterviewService.start_session).parameters

    assert list(parameters) == ["self", "company", "role", "user_id", "config"]
    assert parameters["config"].default is None


# ── Scoring by the rubric of the interview type (Phase 9, task 6, step 5) ────────


class TestScoredByTheRubric:
    @pytest.mark.asyncio
    async def test_the_default_interview_is_scored_by_the_general_rubric(self, svc):
        sid = (await _start(svc))["session_id"]
        await _answer(svc, sid)

        await svc.generate_feedback(sid, USER_ID)

        scoring = svc.evaluator.scoring[0]
        assert scoring["rubric"].id == "general"
        assert scoring["level"] == "mid"
        assert scoring["role_family"] == "general"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "interview_type",
        ["technical", "behavioral", "situational", "case", "panel", "board"],
    )
    async def test_the_rubric_is_the_one_of_the_interview_type(
        self, svc, interview_type
    ):
        config = _config(interview_type=interview_type)
        sid = (await svc.start_session("Acme", "Analyst", USER_ID, config=config))[
            "session_id"
        ]
        await _answer(svc, sid)

        await svc.generate_feedback(sid, USER_ID)

        assert svc.evaluator.scoring[0]["rubric"].id == interview_type

    @pytest.mark.asyncio
    async def test_the_level_and_family_are_those_of_the_session(self, svc):
        config = _config(role_family="sales", level="senior", interview_type="case")
        sid = (await svc.start_session("Acme", "AE", USER_ID, config=config))[
            "session_id"
        ]
        await _answer(svc, sid)

        await svc.generate_feedback(sid, USER_ID)

        scoring = svc.evaluator.scoring[0]
        assert (scoring["level"], scoring["role_family"]) == ("senior", "sales")

    @pytest.mark.asyncio
    async def test_the_scores_have_the_rubrics_dimensions(self, svc):
        config = _config(interview_type="behavioral")
        sid = (await svc.start_session("Acme", "Nurse", USER_ID, config=config))[
            "session_id"
        ]
        await _answer(svc, sid)

        result = await svc.generate_feedback(sid, USER_ID)

        assert list(result["scores"]) == [
            "structure",
            "ownership",
            "conflict_pressure",
            "self_awareness",
            "motivation_fit",
        ]

    @pytest.mark.asyncio
    async def test_the_feedback_says_which_rubric_scored_it(self, svc):
        config = _config(interview_type="technical")
        sid = (await svc.start_session("Acme", "Nurse", USER_ID, config=config))[
            "session_id"
        ]
        await _answer(svc, sid)

        result = await svc.generate_feedback(sid, USER_ID)

        assert result["rubric"]["id"] == "technical"
        assert result["rubric"]["ref"] == "technical-v1"
        assert [d["key"] for d in result["rubric"]["dimensions"]] == list(
            result["scores"]
        )

    @pytest.mark.asyncio
    async def test_the_rubric_entry_is_saved_and_served_again_unchanged(self, svc):
        config = _config(interview_type="situational")
        sid = (await svc.start_session("Acme", "Nurse", USER_ID, config=config))[
            "session_id"
        ]
        await _answer(svc, sid)

        first = await svc.generate_feedback(sid, USER_ID)
        saved = svc.rows[uuid.UUID(sid)]["feedback"]
        second = await svc.generate_feedback(sid, USER_ID)

        assert saved["rubric"] == first["rubric"]
        assert second["rubric"] == first["rubric"]
        assert svc.evaluator.calls == 1

    @pytest.mark.asyncio
    async def test_cached_feedback_keeps_the_rubric_it_was_scored_with(
        self, svc, monkeypatch
    ):
        config = _config(interview_type="technical")
        sid = (await svc.start_session("Acme", "Nurse", USER_ID, config=config))[
            "session_id"
        ]
        await _answer(svc, sid)
        first = await svc.generate_feedback(sid, USER_ID)

        # a later edit of the rubric file must not rewrite feedback already given
        monkeypatch.setattr(
            interview_module,
            "get_rubric",
            lambda _type: (_ for _ in ()).throw(AssertionError("not asked again")),
        )
        second = await svc.generate_feedback(sid, USER_ID)

        assert second["rubric"] == first["rubric"]

    @pytest.mark.asyncio
    async def test_a_failed_scoring_is_not_saved(self, svc):
        svc.evaluator = FakeEvaluator(parse_error=True)
        config = _config(interview_type="case")
        sid = (await svc.start_session("Acme", "Analyst", USER_ID, config=config))[
            "session_id"
        ]
        await _answer(svc, sid)

        result = await svc.generate_feedback(sid, USER_ID)

        assert result["parse_error"] is True
        assert result["rubric"]["id"] == "case"
        assert svc.rows[uuid.UUID(sid)]["feedback"] is None


class TestScoredAsBeforeWithoutAConfig:
    @pytest.mark.asyncio
    async def test_a_session_from_before_set_ups_gets_no_rubric(self, svc):
        sid = (await _start(svc))["session_id"]
        svc.rows[uuid.UUID(sid)]["config"] = None
        await _answer(svc, sid)

        result = await svc.generate_feedback(sid, USER_ID)

        assert svc.evaluator.scoring == [{}]
        assert svc.evaluator.keywords == [{"company", "role", "spoken_answers"}]
        assert "rubric" not in result
        assert "rubric" not in svc.rows[uuid.UUID(sid)]["feedback"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("stored", [{}, "oops", 7, [], {"interview_type": "gone"}])
    async def test_a_config_that_cannot_be_read_is_scored_as_the_default(
        self, svc, stored
    ):
        sid = (await _start(svc))["session_id"]
        svc.rows[uuid.UUID(sid)]["config"] = stored
        await _answer(svc, sid)

        await svc.generate_feedback(sid, USER_ID)

        scoring = svc.evaluator.scoring[0]
        assert scoring["rubric"].id == "general"
        assert (scoring["level"], scoring["role_family"]) == ("mid", "general")


class TestScoringOf:
    def test_no_config_gives_nothing(self):
        assert InterviewService._scoring_of({"config": None}) == {}
        assert InterviewService._scoring_of({}) == {}

    def test_a_config_gives_the_rubric_level_and_family(self):
        stored = _config(
            role_family="design", level="lead", interview_type="panel"
        ).to_stored()

        scoring = InterviewService._scoring_of({"config": stored})

        assert scoring["rubric"].id == "panel"
        assert scoring["level"] == "lead"
        assert scoring["role_family"] == "design"


# ── The interviewer is told the set-up (Phase 9, task 7, step 5) ─────────────


class TestTheInterviewerIsToldTheSetUp:
    @pytest.mark.asyncio
    async def test_a_request_that_chooses_nothing_passes_the_default_config(self, svc):
        await _start(svc)

        call = svc.interviewer.start_calls[0]
        assert call["config"] == default_config()
        assert call["max_questions"] == default_config().max_questions

    @pytest.mark.asyncio
    async def test_the_chosen_config_is_passed_as_it_was_checked(self, svc):
        config = _config(
            role_family="healthcare",
            level="senior",
            interview_type="panel",
            max_questions=5,
        )

        await svc.start_session("Acme Clinic", "Staff Nurse", USER_ID, config=config)

        call = svc.interviewer.start_calls[0]
        assert call["config"] is config
        assert call["max_questions"] == 5
        assert (call["company"], call["role"]) == ("Acme Clinic", "Staff Nurse")

    @pytest.mark.asyncio
    async def test_the_interviewer_gets_the_config_that_is_saved(self, svc):
        config = _config(role_family="sales", level="lead", interview_type="case")

        result = await svc.start_session(
            "Acme", "Head of Sales", USER_ID, config=config
        )

        saved = svc.rows[uuid.UUID(result["session_id"])]["config"]
        assert from_stored(saved) == svc.interviewer.start_calls[0]["config"]

    @pytest.mark.asyncio
    async def test_every_follow_up_gets_the_saved_config(self, svc):
        config = _config(
            role_family="finance", level="entry", interview_type="situational"
        )
        sid = (await svc.start_session("Acme", "Analyst", USER_ID, config=config))[
            "session_id"
        ]

        for _ in range(3):
            await _answer(svc, sid)

        calls = svc.interviewer.followup_calls
        assert len(calls) == 3
        assert all(call["config"] == config for call in calls)

    @pytest.mark.asyncio
    async def test_a_follow_up_gets_the_set_up_from_the_row_not_a_default(self, svc):
        first = _config(role_family="design", interview_type="technical")
        second = _config(role_family="education", interview_type="board")
        one = (await svc.start_session("A", "Designer", USER_ID, config=first))[
            "session_id"
        ]
        two = (await svc.start_session("B", "Teacher", USER_ID, config=second))[
            "session_id"
        ]

        await _answer(svc, two)
        await _answer(svc, one)

        configs = [call["config"] for call in svc.interviewer.followup_calls]
        assert configs == [second, first]

    @pytest.mark.asyncio
    async def test_the_other_follow_up_arguments_are_as_before(self, svc):
        config = _config(interview_type="behavioral", max_questions=4)
        sid = (await svc.start_session("", "Nurse", USER_ID, config=config))[
            "session_id"
        ]

        await _answer(svc, sid)

        call = svc.interviewer.followup_calls[0]
        assert set(call) == {
            "history",
            "company",
            "role",
            "question_number",
            "max_questions",
            "config",
        }
        assert call["company"] == NO_COMPANY
        assert call["role"] == "Nurse"
        assert (call["question_number"], call["max_questions"]) == (2, 4)

    @pytest.mark.asyncio
    async def test_a_config_that_cannot_be_read_is_passed_as_the_default(self, svc):
        sid = (await _start(svc))["session_id"]
        svc.rows[uuid.UUID(sid)]["config"] = {"interview_type": "gone"}

        await _answer(svc, sid)

        assert svc.interviewer.followup_calls[0]["config"] == default_config()


class TestAnOldSessionIsRunAsBefore:
    @pytest.mark.asyncio
    async def test_a_session_from_before_set_ups_gets_no_config(self, svc):
        sid = (await _start(svc))["session_id"]
        svc.rows[uuid.UUID(sid)]["config"] = None  # how an old row reads

        await _answer(svc, sid)

        call = svc.interviewer.followup_calls[0]
        assert "config" not in call
        assert set(call) == {
            "history",
            "company",
            "role",
            "question_number",
            "max_questions",
        }

    @pytest.mark.asyncio
    async def test_an_old_session_goes_on_to_its_end_without_a_config(self, svc):
        sid = (await _start(svc))["session_id"]
        svc.rows[uuid.UUID(sid)]["config"] = None

        for _ in range(MAX_QUESTIONS):
            result = await _answer(svc, sid)

        assert result["session_complete"] is True
        assert len(svc.interviewer.followup_calls) == MAX_QUESTIONS - 1
        assert all("config" not in c for c in svc.interviewer.followup_calls)


class TestInterviewOf:
    def test_no_config_gives_nothing(self):
        assert InterviewService._interview_of({"config": None}) == {}
        assert InterviewService._interview_of({}) == {}

    def test_a_config_gives_the_checked_config(self):
        config = _config(role_family="design", level="lead", interview_type="panel")

        got = InterviewService._interview_of({"config": config.to_stored()})

        assert got == {"config": config}

    @pytest.mark.parametrize("stored", [{}, "oops", 7, [], {"interview_type": "gone"}])
    def test_a_config_that_cannot_be_read_gives_the_default(self, stored):
        assert InterviewService._interview_of({"config": stored}) == {
            "config": default_config()
        }


class TestThroughTheRealInterviewer:
    """The service and the real InterviewAgent together, with the model and the
    knowledge search replaced. Nothing here goes near the network."""

    @staticmethod
    def _agent(monkeypatch):
        from langchain_core.runnables import RunnableLambda

        from app.agents.candidate.interview_agent import InterviewAgent
        from app.rag.retriever import SearchResult
        from tests.unit.agents._fakes import FakeChain, FakeMsg

        class Empty:
            def search(self, query, collection, **options):
                return SearchResult(collection=collection)

        def no_model(_):
            raise AssertionError("the real model was called in a unit test")

        agent = InterviewAgent()
        agent.llm = RunnableLambda(no_model)
        agent.retriever = Empty()
        agent.start_chain_v2 = FakeChain(response=FakeMsg("Why this role?"))
        agent.followup_chain_v2 = FakeChain(response=FakeMsg("Tell me more."))
        agent.start_chain = FakeChain(response=FakeMsg("Old opening?"))
        agent.followup_chain = FakeChain(response=FakeMsg("Old follow-up?"))
        return agent

    @pytest.mark.asyncio
    async def test_a_panel_interview_is_asked_by_the_members_in_turn(
        self, svc, monkeypatch
    ):
        svc.interviewer = agent = self._agent(monkeypatch)
        config = _config(interview_type="panel", max_questions=4)

        result = await svc.start_session("Acme", "Manager", USER_ID, config=config)
        sid = result["session_id"]
        questions = [result["question"]]
        for _ in range(3):
            questions.append((await _answer(svc, sid))["question"])

        assert questions[:3] == [
            "Hiring manager: Why this role?",
            "HR representative: Tell me more.",
            "Subject expert: Tell me more.",
        ]
        history = svc.rows[uuid.UUID(sid)]["history"]
        assert history[0]["content"] == "Hiring manager: Why this role?"
        assert agent.start_chain.calls == []
        assert agent.followup_chain.calls == []

    @pytest.mark.asyncio
    async def test_the_default_request_now_runs_on_the_new_prompts(
        self, svc, monkeypatch
    ):
        svc.interviewer = agent = self._agent(monkeypatch)

        result = await _start(svc)
        await _answer(svc, result["session_id"])

        assert result["question"] == "Why this role?"  # no label: one interviewer
        assert len(agent.start_chain_v2.calls) == 1
        assert len(agent.followup_chain_v2.calls) == 1
        assert agent.start_chain.calls == []
        assert agent.followup_chain.calls == []
        assert "Interview type: Mixed mock interview." in (
            agent.start_chain_v2.calls[0]["interviewer_brief"]
        )

    @pytest.mark.asyncio
    async def test_the_level_and_the_type_reach_the_prompt(self, svc, monkeypatch):
        svc.interviewer = agent = self._agent(monkeypatch)
        config = _config(level="executive", interview_type="situational")

        sid = (await svc.start_session("Acme", "Director", USER_ID, config=config))[
            "session_id"
        ]
        await _answer(svc, sid)

        brief = agent.followup_chain_v2.calls[0]["interviewer_brief"]
        assert "Interview type: Situational interview." in brief
        assert "The candidate's level: Director or executive." in brief
        assert (
            "No company was named"
            not in agent.followup_chain_v2.calls[0]["company_note"]
        )

    @pytest.mark.asyncio
    async def test_an_old_session_is_still_asked_by_the_old_prompts(
        self, svc, monkeypatch
    ):
        svc.interviewer = agent = self._agent(monkeypatch)
        sid = (await _start(svc))["session_id"]
        svc.rows[uuid.UUID(sid)]["config"] = None

        result = await _answer(svc, sid)

        assert result["question"] == "Old follow-up?"
        assert len(agent.followup_chain.calls) == 1
        assert agent.followup_chain.calls[0]["company"] == "Amazon"
        assert agent.followup_chain_v2.calls == []
