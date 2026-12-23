"""EvaluationAgent — scores a mock interview transcript via Groq.

Output shape matches the InterviewFeedbackResponse schema:
    {
      "scores": {communication, technical_knowledge, problem_solving, confidence},
      "overall_score": float,        # computed in code, never trusted from the LLM
      "strengths": [str], "improvements": [str], "summary": str
    }
On any failure returns a zeroed fallback with `_parse_error: True`. Never raises.

Two ways to score (Phase 9, task 6):

  - With no rubric (an interview with no saved set-up): the four fixed dimensions above
    and the prompt the agent has always used. Nothing about this path has changed.
  - With a rubric (app/llm/rubrics/<type>.yaml): the dimensions, anchors and fairness
    rules come from the rubric, and `scores` has one entry per rubric dimension. The
    overall score is the weighted mean of those scores, with the weights from the file,
    worked out here. The model never sees the weights and never gives an overall score.
    The result also carries a `rubric` entry (id, version, dimensions) so that the
    feedback says how it was scored.
"""

import copy
import logging
from collections.abc import Collection
from typing import Any

from langchain_core.prompts import ChatPromptTemplate

from app.llm.models import get_llm
from app.llm.prompts.evaluation_prompts import (
    EVALUATION_PROMPT,
    EVALUATION_PROMPT_V2,
    RUBRIC_HINT_BEFORE,
    SPOKEN_ANSWERS_NOTE,
)
from app.llm.prompts.family_hint import family_hint, with_family_hint
from app.llm.prompts.rubric_block import render_json_shape, render_rubric
from app.registry.rubrics import Rubric
from app.utils.json_parser import parse_llm_json

logger = logging.getLogger(__name__)


DIMENSIONS = ("communication", "technical_knowledge", "problem_solving", "confidence")
MAX_LIST_ITEMS = 4

_FEEDBACK_FALLBACK: dict[str, Any] = {
    "scores": {d: 0.0 for d in DIMENSIONS},
    "overall_score": 0.0,
    "strengths": [],
    "improvements": [],
    "summary": "Feedback unavailable — please try again.",
    "_parse_error": True,
}


class EvaluationAgent:
    """Usage:
    agent = EvaluationAgent()
    feedback = await agent.evaluate_interview(history, company="Amazon", role="SDE II")

    `spoken_answers` are the numbers (1 is the first) of the candidate's answers that
    were spoken. They are marked in the transcript and the prompt gets a note that the
    text came from speech recognition. Nothing about how they sounded is passed on.

    `rubric` (with the candidate's `level` and `role_family`) scores the interview by that
    rubric instead of the four fixed dimensions. Without a rubric, `level` and
    `role_family` are not used.
    """

    def __init__(self):
        self.llm = get_llm(temperature=0, max_tokens=1500)
        self.prompt = ChatPromptTemplate.from_template(EVALUATION_PROMPT)
        self.chain = self.prompt | self.llm
        # The rubric version of the prompt, and one chain for each role-family hint.
        self.rubric_prompt = ChatPromptTemplate.from_template(EVALUATION_PROMPT_V2)
        self.rubric_chain = self.rubric_prompt | self.llm
        self._family_chains: dict[str, Any] = {}

    async def evaluate_interview(
        self,
        conversation_history: list[dict],
        *,
        company: str = "the company",
        role: str = "the role",
        spoken_answers: Collection[int] = (),
        rubric: Rubric | None = None,
        level: str | None = None,
        role_family: str | None = None,
    ) -> dict[str, Any]:
        answers = sum(1 for m in conversation_history or [] if m.get("role") != "ai")
        spoken = {n for n in spoken_answers if 1 <= n <= answers}
        variables = {
            "company": company,
            "role": role,
            "history": self._format_history(conversation_history, spoken),
            "spoken_note": SPOKEN_ANSWERS_NOTE if spoken else "",
        }
        if rubric is None:
            chain = self.chain
        else:
            chain = self._rubric_chain(role_family)
            variables["rubric_block"] = render_rubric(rubric, level)
            variables["json_shape"] = render_json_shape(rubric)

        try:
            response = await chain.ainvoke(variables)
            raw = getattr(response, "content", response)
            data = parse_llm_json(str(raw), fallback={})
        except Exception as e:
            logger.error(f"EvaluationAgent LLM call failed: {e}")
            return self._fallback(rubric)

        if not isinstance(data, dict) or not data:
            return self._fallback(rubric)

        if rubric is None:
            return self._normalize(data)
        return self._normalize_with_rubric(data, rubric)

    # ── Helpers ────────────────────────────────────────────────────────────

    def _rubric_chain(self, role_family: str | None) -> Any:
        """The chain for the rubric prompt: with the role-family hint when the family is
        known (built once for each family), otherwise `self.rubric_chain`."""
        hint = family_hint(role_family)
        if not hint:
            return self.rubric_chain
        chain = self._family_chains.get(hint)
        if chain is None:
            text = with_family_hint(
                EVALUATION_PROMPT_V2, role_family, before=RUBRIC_HINT_BEFORE
            )
            chain = ChatPromptTemplate.from_template(text) | self.llm
            self._family_chains[hint] = chain
        return chain

    @staticmethod
    def _rubric_info(rubric: Rubric) -> dict[str, Any]:
        """How the interview was scored, for the feedback: which rubric and version, and
        each dimension with its label, short name and weight (so a screen need not know
        them)."""
        return {
            "id": rubric.id,
            "version": rubric.version,
            "ref": rubric.ref,
            "dimensions": [
                {"key": d.key, "label": d.label, "short": d.short, "weight": d.weight}
                for d in rubric.dimensions
            ],
        }

    def _fallback(self, rubric: Rubric | None) -> dict[str, Any]:
        """The zeroed result for a failure. Never shared between calls."""
        if rubric is None:
            return copy.deepcopy(_FEEDBACK_FALLBACK)
        result = copy.deepcopy(_FEEDBACK_FALLBACK)
        result["scores"] = {key: 0.0 for key in rubric.keys}
        result["rubric"] = self._rubric_info(rubric)
        return result

    @staticmethod
    def _format_history(history: list[dict], spoken: Collection[int] = ()) -> str:
        lines = []
        answer = 0
        for msg in history or []:
            if msg.get("role") == "ai":
                speaker = "Interviewer"
            else:
                answer += 1
                speaker = "Candidate (spoken)" if answer in spoken else "Candidate"
            lines.append(f"{speaker}: {msg.get('content', '')}")
        return "\n".join(lines) if lines else "(empty transcript)"

    @staticmethod
    def _to_score(value: Any) -> float | None:
        """Coerce to a float clamped to [0, 10]; None if not numeric."""
        try:
            return round(max(0.0, min(10.0, float(value))), 1)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _to_str_list(value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        items = [str(v).strip() for v in value if v is not None and str(v).strip()]
        return items[:MAX_LIST_ITEMS]

    def _normalize(self, data: dict[str, Any]) -> dict[str, Any]:
        # Accept both flat keys and a nested "scores" object from the LLM.
        source = data.get("scores") if isinstance(data.get("scores"), dict) else data
        found = {d: self._to_score(source.get(d)) for d in DIMENSIONS}
        present = [v for v in found.values() if v is not None]

        if not present:
            return copy.deepcopy(_FEEDBACK_FALLBACK)

        # A missing dimension takes the mean of the others rather than an unfair 0.
        fill = round(sum(present) / len(present), 1)
        scores = {d: (v if v is not None else fill) for d, v in found.items()}
        overall = round(sum(scores.values()) / len(scores), 1)

        summary = str(data.get("summary") or "").strip()
        return {
            "scores": scores,
            "overall_score": overall,
            "strengths": self._to_str_list(data.get("strengths")),
            "improvements": self._to_str_list(data.get("improvements")),
            "summary": summary or None,
        }

    def _normalize_with_rubric(
        self, data: dict[str, Any], rubric: Rubric
    ) -> dict[str, Any]:
        """The rubric version of `_normalize`: one score for each rubric dimension, and an
        overall score that is the weighted mean of them, computed here."""
        source = data.get("scores") if isinstance(data.get("scores"), dict) else data
        found = {d.key: self._to_score(source.get(d.key)) for d in rubric.dimensions}
        weight = {d.key: d.weight for d in rubric.dimensions}
        present = {key: value for key, value in found.items() if value is not None}

        if not present:
            return self._fallback(rubric)

        # A dimension with no score (null, missing or not a number) takes the weighted
        # mean of the others rather than an unfair 0, so it neither helps nor hurts.
        fill = round(
            sum(weight[k] * v for k, v in present.items())
            / sum(weight[k] for k in present),
            1,
        )
        scores = {key: (v if v is not None else fill) for key, v in found.items()}
        overall = round(sum(weight[k] * v for k, v in scores.items()), 1)

        summary = str(data.get("summary") or "").strip()
        return {
            "scores": scores,
            "overall_score": overall,
            "strengths": self._to_str_list(data.get("strengths")),
            "improvements": self._to_str_list(data.get("improvements")),
            "summary": summary or None,
            "rubric": self._rubric_info(rubric),
        }
