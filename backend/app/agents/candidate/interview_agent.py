"""InterviewAgent — plays the interviewer in a mock interview via Groq.

Flow:
  1. start_session(): pull reference material from the interview_knowledge collection
     (through retrieve_with_fallback), then ask the opening question.
  2. followup(): given the transcript so far, ask the next question.

Design notes:
  - Never raises. If the LLM fails we return a sensible generic question so the
    session keeps moving instead of 500-ing mid-interview.
  - RAG is *enrichment*, not a requirement. If nothing reviewed matches (or Chroma is
    down) the prompt says to use general knowledge, and the result carries a `notice`
    so the app can tell the candidate the question is not based on reviewed sources.
  - `sources` lists the reviewed pages that went into the prompt. The model uses the
    material for flavour and is told not to quote it, so these are the pages the
    question could draw on, not a claim about any single sentence.
  - search() is synchronous (embedding + Chroma HTTP), so it runs in a worker thread.
  - Only the opening question uses reference material. Follow-ups work from the
    transcript.

Interviews with a saved set-up (Phase 9, task 7). Pass `config` (an InterviewConfig) to
`start_session()` and `followup()` and the interviewer is run by the version 2 prompts:
  - it knows the interview type, the level and the field. How to behave comes from the
    interviewer guide of the type, built into a brief (app/llm/prompts/interview_brief.py);
  - the opening question searches only reviewed material that fits the field, the level and
    the type. If nothing fits at that level, the search is repeated once without the
    level, and after that the question rests on general knowledge, with the same notice
    as before;
  - the company is only a name: the prompt forbids claims about it;
  - for a panel or board interview each question is written as one member's, and the
    member's name is put in front of it by this code (the model never chooses who asks).
Without `config` nothing changes: the old prompts, the old search, the old fallbacks.

A question that asks about a protected topic (age, marital status, religion, ...) is never
returned (Phase 9, task 14). Every question the model writes, with or without a set-up, goes
through `_ask_safely`: a flagged question is asked for once more, and if that one is flagged
too the answer is "" and the caller uses its own fixed question, as when the model gives
nothing. Only the topic ids are logged. The old prompts are not changed (they are pinned),
so for an interview with no set-up this check is the only protection.
"""

import asyncio
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from langchain_core.prompts import ChatPromptTemplate

from app.ingest.schema import INTERVIEW_COLLECTION
from app.llm.models import get_llm
from app.llm.prompts.family_hint import family_hint, with_family_hint
from app.llm.prompts.interview_brief import (
    InterviewBrief,
    build_brief,
    render_company_note,
    render_followup_brief,
    render_opening_brief,
)
from app.llm.prompts.interview_prompts import (
    FOLLOWUP_HINT_BEFORE,
    FOLLOWUP_PROMPT,
    FOLLOWUP_PROMPT_V2,
    INTERVIEW_HINT_BEFORE,
    INTERVIEW_PROMPT,
    INTERVIEW_PROMPT_V2,
)
from app.mcp import security
from app.rag.fallback import (
    GENERAL_KNOWLEDGE_PROMPT_NOTE,
    GENERAL_KNOWLEDGE_USER_NOTE,
    REASON_RETRIEVAL_ERROR,
    retrieve_with_fallback,
)
from app.rag.retriever import RAGRetriever
from app.safety.protected_topics import question_topics
from app.services.interview_config import InterviewConfig

logger = logging.getLogger(__name__)


COLLECTION = INTERVIEW_COLLECTION
TOP_K = 5
# The prompt only needs a flavour of the material, so it is capped. Chunks are
# whole passages, so each one gets a share of the budget.
MAX_CONTEXT_CHARS = 3000
MAX_CHUNK_CHARS = 700
MIN_CHUNK_CHARS = 200  # a chunk with less room than this is left out, not squeezed in
MAX_HISTORY_MESSAGES = 12  # last 6 exchanges is plenty of context
# A question about a protected topic is asked for again once, then the fixed question is used.
MAX_ASKS = 2

# What a version 2 interview says when the model gives nothing. It fits every interview
# type, so it does not ask for an example (a case or a phone screen has no such thing).
FALLBACK_FOLLOWUP_V2 = "Thanks for that. Could you tell me a little more about how you reached that answer?"


@dataclass(frozen=True)
class _Reference:
    """What retrieval gave the opening question."""

    text: str = ""  # the block that goes into the prompt ("" if nothing matched)
    sources: list[dict] = field(default_factory=list)  # one citation per page

    @property
    def grounded(self) -> bool:
        return bool(self.text)

    def prompt_text(self) -> str:
        """The `experiences` input of the prompt. Outside text, so it is marked as data."""
        if not self.text:
            return GENERAL_KNOWLEDGE_PROMPT_NOTE
        return security.wrap_untrusted(COLLECTION, self.text)


class InterviewAgent:
    """Generates interviewer questions.

    Usage:
        agent = InterviewAgent()
        start = await agent.start_session("Amazon", "SDE II", max_questions=6)
        nxt = await agent.followup(history, answer, company="Amazon", role="SDE II",
                                   question_number=2, max_questions=6)
    """

    def __init__(self):
        self.llm = get_llm(temperature=0.5, max_tokens=512)
        self.start_prompt = ChatPromptTemplate.from_template(INTERVIEW_PROMPT)
        self.followup_prompt = ChatPromptTemplate.from_template(FOLLOWUP_PROMPT)
        # Tests replace these two wholesale with FakeChain (RunnableSequence is a
        # Pydantic model and cannot be patched in place).
        self.start_chain = self.start_prompt | self.llm
        self.followup_chain = self.followup_prompt | self.llm
        self.retriever = RAGRetriever()
        # Version 2 (an interview with a saved set-up): the same two chains on the new
        # prompts, plus one chain for each (prompt, role-family hint), built when first
        # needed. Tests replace the two chains, or put fakes into `_family_chains`.
        self.start_chain_v2 = (
            ChatPromptTemplate.from_template(INTERVIEW_PROMPT_V2) | self.llm
        )
        self.followup_chain_v2 = (
            ChatPromptTemplate.from_template(FOLLOWUP_PROMPT_V2) | self.llm
        )
        self._family_chains: dict[tuple[str, str], Any] = {}

    # ── Public API ─────────────────────────────────────────────────────────

    async def start_session(
        self,
        company: str,
        role: str,
        max_questions: int = 6,
        *,
        config: InterviewConfig | None = None,
    ) -> dict[str, Any]:
        """Ask the opening question. With `config` the interview is run by the
        version 2 prompts (see the module docstring); without it, as it always was.

        Returns:
            {
                "question": str,
                "session_started": True,
                "grounded": bool,        # reviewed material went into the prompt
                "sources": list[dict],   # title/url/licence/attribution, one per page
                "notice": str | None,    # set when the question is not based on reviewed sources
            }
        """
        company = (company or "").strip() or "the company"
        role = (role or "").strip() or "the role"

        if config is not None:
            return await self._start_v2(company, role, max_questions, config)

        reference = await asyncio.to_thread(self._retrieve_context, company, role)
        logger.info(
            "InterviewAgent retrieved %d sources (grounded=%s)",
            len(reference.sources),
            reference.grounded,
        )

        try:
            question = await self._ask_safely(
                self.start_chain,
                {
                    "company": company,
                    "role": role,
                    "experiences": reference.prompt_text(),
                    "max_questions": max_questions,
                },
            )
        except Exception as e:
            logger.error(f"InterviewAgent.start_session LLM call failed: {e}")
            question = ""

        if not question:
            # The canned opener is not based on anything we retrieved, so it claims
            # no sources and needs no notice.
            return {
                "question": (
                    f"Thanks for joining. To start, could you walk me through your "
                    f"background and what draws you to the {role} role at {company}?"
                ),
                "session_started": True,
                "grounded": False,
                "sources": [],
                "notice": None,
            }

        return {
            "question": question,
            "session_started": True,
            "grounded": reference.grounded,
            "sources": reference.sources,
            "notice": None if reference.grounded else GENERAL_KNOWLEDGE_USER_NOTE,
        }

    async def followup(
        self,
        conversation_history: list[dict],
        candidate_response: str,
        *,
        company: str = "the company",
        role: str = "the role",
        question_number: int = 2,
        max_questions: int = 6,
        config: InterviewConfig | None = None,
    ) -> str:
        """Ask the next question given the transcript (which already includes the
        candidate's latest answer) and where we are in the interview. With `config` the
        interview is run by the version 2 prompts; without it, as it always was."""
        if question_number >= max_questions:
            pacing = "This is the FINAL question, so make it count."
        else:
            pacing = f"{max_questions - question_number} question(s) will remain after this one."

        if config is not None:
            return await self._followup_v2(
                conversation_history,
                candidate_response,
                company=company,
                role=role,
                question_number=question_number,
                max_questions=max_questions,
                pacing=pacing,
                config=config,
            )

        try:
            question = await self._ask_safely(
                self.followup_chain,
                {
                    "company": company,
                    "role": role,
                    "history": self.format_history(conversation_history),
                    "candidate_response": candidate_response,
                    "question_number": question_number,
                    "max_questions": max_questions,
                    "pacing_note": pacing,
                },
            )
        except Exception as e:
            logger.error(f"InterviewAgent.followup LLM call failed: {e}")
            question = ""

        return question or (
            "Thanks for that. Could you walk me through a specific example "
            "from your own experience that illustrates it?"
        )

    # ── Version 2: an interview with a saved set-up ───────────────────────

    async def _start_v2(
        self, company: str, role: str, max_questions: int, config: InterviewConfig
    ) -> dict[str, Any]:
        brief = build_brief(config, company)
        reference = await asyncio.to_thread(self._retrieve_for_brief, brief, role)
        logger.info(
            "InterviewAgent v2 start guide=%s level=%s sources=%d grounded=%s",
            brief.guide.ref,
            brief.level_id,
            len(reference.sources),
            reference.grounded,
        )

        try:
            question = await self._ask_safely(
                self._chain_v2("start", config.family.id),
                {
                    "role": role,
                    "company_note": render_company_note(brief),
                    "interviewer_brief": render_opening_brief(brief),
                    "experiences": reference.prompt_text(),
                    "max_questions": max_questions,
                },
                tidy=lambda text: self._speaker_free(text, brief),
            )
        except Exception as e:
            logger.error(f"InterviewAgent.start_session (v2) LLM call failed: {e}")
            question = ""

        if not question:
            # As in version 1, the canned opener rests on nothing we retrieved.
            return {
                "question": self._with_speaker(
                    self._canned_opener(role, brief), brief, 1
                ),
                "session_started": True,
                "grounded": False,
                "sources": [],
                "notice": None,
            }

        return {
            "question": self._with_speaker(question, brief, 1),
            "session_started": True,
            "grounded": reference.grounded,
            "sources": reference.sources,
            "notice": None if reference.grounded else GENERAL_KNOWLEDGE_USER_NOTE,
        }

    async def _followup_v2(
        self,
        conversation_history: list[dict],
        candidate_response: str,
        *,
        company: str,
        role: str,
        question_number: int,
        max_questions: int,
        pacing: str,
        config: InterviewConfig,
    ) -> str:
        brief = build_brief(config, company)
        try:
            question = await self._ask_safely(
                self._chain_v2("followup", config.family.id),
                {
                    "role": role,
                    "company_note": render_company_note(brief),
                    "interviewer_brief": render_followup_brief(brief, question_number),
                    "history": self.format_history(conversation_history),
                    "candidate_response": candidate_response,
                    "question_number": question_number,
                    "max_questions": max_questions,
                    "pacing_note": pacing,
                },
                tidy=lambda text: self._speaker_free(text, brief),
            )
        except Exception as e:
            logger.error(f"InterviewAgent.followup (v2) LLM call failed: {e}")
            question = ""

        return self._with_speaker(
            question or FALLBACK_FOLLOWUP_V2, brief, question_number
        )

    def _chain_v2(self, kind: str, role_family: str | None) -> Any:
        """The chain for the opening ("start") or a later ("followup") question: the
        plain version 2 chain when the field gives no hint (or is unknown), otherwise
        the same prompt with the field's hint, built once for each field."""
        hint = family_hint(role_family)
        if kind == "start":
            plain, prompt, anchor = (
                self.start_chain_v2,
                INTERVIEW_PROMPT_V2,
                INTERVIEW_HINT_BEFORE,
            )
        else:
            plain, prompt, anchor = (
                self.followup_chain_v2,
                FOLLOWUP_PROMPT_V2,
                FOLLOWUP_HINT_BEFORE,
            )
        if not hint:
            return plain
        chain = self._family_chains.get((kind, hint))
        if chain is None:
            text = with_family_hint(prompt, role_family, before=anchor)
            chain = ChatPromptTemplate.from_template(text) | self.llm
            self._family_chains[(kind, hint)] = chain
        return chain

    def _retrieve_for_brief(self, brief: InterviewBrief, role: str) -> _Reference:
        """Sync: search the reviewed material that fits this interview.

        The brief lists the searches to try, most specific first (all filters, then the
        same without the level). The first one that finds something wins. A type that no
        reviewed material applies to is not searched at all. Any failure is swallowed, as
        in version 1: reviewed material is enrichment, never a requirement.
        """
        query = " ".join(
            part
            for part in (brief.company, role, brief.type_label, "questions")
            if part
        )
        for attempt in brief.retrieval_attempts():
            try:
                retrieval = retrieve_with_fallback(
                    query, COLLECTION, retriever=self.retriever, top_k=TOP_K, **attempt
                )
            except Exception as e:
                logger.warning(f"InterviewAgent: retrieval failed: {e}")
                return _Reference()
            if retrieval.grounded:
                return self._build_reference(retrieval)
            if retrieval.reason == REASON_RETRIEVAL_ERROR:
                break  # the store or the model is down: a second search would fail too
        return _Reference()

    @staticmethod
    def _canned_opener(role: str, brief: InterviewBrief) -> str:
        where = f" at {brief.company}" if brief.company else ""
        return (
            f"Thanks for joining. To start, could you walk me through your "
            f"background and what draws you to the {role} role{where}?"
        )

    @staticmethod
    def _speaker_free(question: str, brief: InterviewBrief) -> str:
        """The question without a panel member's name the model wrote in front of it
        (the name is chosen and added by `_with_speaker`, never by the model)."""
        if not brief.guide.voices or not question:
            return question
        names = "|".join(re.escape(v.name) for v in brief.guide.voices)
        return re.sub(rf"^\s*(?:{names})\s*:\s*", "", question, flags=re.I).strip()

    @staticmethod
    def _with_speaker(question: str, brief: InterviewBrief, number: int) -> str:
        """For a panel or board, "<member>: <question>" for question `number`; for a
        single interviewer, the question as it is."""
        voice = brief.guide.voice_for(number)
        return question if voice is None else f"{voice.name}: {question}"

    # ── Helpers ────────────────────────────────────────────────────────────

    @staticmethod
    def format_history(history: list[dict]) -> str:
        """Render the transcript as plain dialogue (cheaper and clearer for the LLM
        than a JSON dump). Roles are stored as 'ai' / 'human'."""
        lines = []
        for msg in (history or [])[-MAX_HISTORY_MESSAGES:]:
            speaker = "Interviewer" if msg.get("role") == "ai" else "Candidate"
            lines.append(f"{speaker}: {msg.get('content', '')}")
        return "\n".join(lines) if lines else "(no conversation yet)"

    def _retrieve_context(self, company: str, role: str) -> _Reference:
        """Sync: search the interview knowledge, return a compact block and its sources.

        Any failure (collection empty/missing, Chroma down) is swallowed — RAG here
        is a nice-to-have. Weak matches are already dropped by search() itself.
        """
        query = f"{company} {role} interview questions"
        try:
            retrieval = retrieve_with_fallback(
                query, COLLECTION, retriever=self.retriever, top_k=TOP_K
            )
        except Exception as e:
            logger.warning(f"InterviewAgent: retrieval failed: {e}")
            return _Reference()

        return self._build_reference(retrieval)

    @staticmethod
    def _build_reference(retrieval: Any) -> _Reference:
        """The capped prompt block and one source for each page, from a Retrieval."""
        blocks: list[str] = []
        sources: list[dict] = []
        listed: set[str] = set()
        used = 0

        for chunk in retrieval.chunks:
            text = (chunk.text or "").strip()
            if not text:
                continue
            citation = chunk.citation
            prefix = f"- {citation['title']}: "
            room = MAX_CONTEXT_CHARS - used - len(prefix)
            if room < MIN_CHUNK_CHARS:
                break  # the budget is spent

            block = prefix + text[: min(MAX_CHUNK_CHARS, room)]
            blocks.append(block)
            used += len(block) + 1  # +1 for the newline

            key = citation["url"] or chunk.id
            if key not in listed:
                listed.add(key)
                sources.append(citation)

        return _Reference(text="\n".join(blocks), sources=sources)

    async def _ask_safely(
        self,
        chain: Any,
        inputs: dict[str, Any],
        *,
        tidy: Callable[[str], str] | None = None,
    ) -> str:
        """Ask `chain` for a question and never return one that asks about a protected topic.

        A flagged question is asked for once more (the model is not deterministic, so a
        second try usually differs). If every try is flagged the result is "", and the
        caller uses its own fixed question, the same as when the model gives nothing.
        An empty question is not asked for again. `tidy` is applied before the check, so a
        panel member's name the model wrote in front is not part of what is checked.
        An error from the chain is not caught here: the callers already handle it.
        Only the topic ids are logged, never the question.
        """
        for attempt in range(1, MAX_ASKS + 1):
            response = await chain.ainvoke(inputs)
            question = self._clean(getattr(response, "content", response))
            if tidy is not None:
                question = tidy(question)
            topics = question_topics(question)
            if not topics:
                return question
            logger.warning(
                "InterviewAgent dropped a question about %s (try %d of %d)",
                ", ".join(topics),
                attempt,
                MAX_ASKS,
            )
        return ""

    @staticmethod
    def _clean(content: Any) -> str:
        """Strip labels/quotes/whitespace the LLM sometimes adds around a question."""
        text = str(content or "").strip()
        text = re.sub(r"^(interviewer|question)\s*\d*\s*:\s*", "", text, flags=re.I)
        return text.strip().strip('"').strip()
