"""ATSAgent — scores a resume against a job description using Groq."""

import json
import logging
from typing import Any

from langchain_core.prompts import ChatPromptTemplate

from app.agents._family_chain import FamilyChainMixin
from app.llm.models import get_llm
from app.llm.prompts.ats_prompts import ATS_CHECK_PROMPT, DECLARED_NOTE, HINT_BEFORE
from app.llm.prompts.family_hint import family_hint, with_family_hint
from app.safety.scrub import redact, scrub_education
from app.services.declared_profile import DECLARED, source_of
from app.utils.json_parser import parse_llm_json

logger = logging.getLogger(__name__)


# Fallback returned when the LLM output is unparseable — keeps the pipeline moving.
_ATS_FALLBACK: dict[str, Any] = {
    "ats_score": 0,
    "matching_keywords": [],
    "missing_keywords": [],
    "formatting_issues": [],
    "recommendations": ["Analysis unavailable — please try again"],
    "summary": "Analysis failed. Please retry.",
    "_parse_error": True,
}


class ATSAgent(FamilyChainMixin):
    """Compares a parsed resume against a parsed JD and returns an ATS score + feedback.

    Usage:
        agent = ATSAgent()
        result = await agent.analyze(resume_data, jd_data)
        # result["ats_score"] in [0, 100]

    Pass `role_family` (a registry family id) to add a short note on the field.

    A profile the candidate typed because they have no resume yet (`source: "declared"` in
    the resume data) is scored on the parts it can have: the prompt gets a note that
    leaves out formatting and title alignment, and the answer has no formatting issues.
    A resume is scored exactly as before.

    The resume the model sees has no protected details (Phase 9, task 14): the education
    keeps the institution, degree, field and grade but not the dates, and a clause that
    states an age, a marital status or the like is cut from the work highlights.
    """

    _PROMPT = ATS_CHECK_PROMPT
    _HINT_BEFORE = HINT_BEFORE

    def __init__(self):
        self.llm = get_llm(temperature=0)
        self.prompt = ChatPromptTemplate.from_template(ATS_CHECK_PROMPT)
        self.chain = self.prompt | self.llm

    async def analyze(
        self,
        resume_data: dict,
        jd_data: dict,
        *,
        role_family: str | None = None,
    ) -> dict:
        """Score the resume against the JD.

        Args:
            resume_data: Output of ResumeParserAgent (or dict with skills/experience_years).
            jd_data: Output of JDAnalyzerAgent (or dict with skills_required/experience_years_min).
            role_family: Optional registry family id, for example "nursing".

        Returns:
            Dict matching the ATS schema in ats_prompts.py. On failure returns the
            fallback dict with `_parse_error: True` — never raises.
        """
        if not resume_data or not jd_data:
            logger.warning("ATSAgent called with empty resume_data or jd_data")
            return {**_ATS_FALLBACK, "_error_reason": "empty_input"}

        # Trim resume_data to what the LLM actually uses. Full parsed resumes can
        # be 2000+ tokens; we don't need to send raw work highlights for scoring.
        trimmed_resume = self._trim_resume_for_scoring(resume_data)
        trimmed_jd = self._trim_jd_for_scoring(jd_data)
        declared = source_of(resume_data) == DECLARED

        try:
            response = await self._chain_for_profile(role_family, declared).ainvoke(
                {
                    "resume": json.dumps(trimmed_resume, ensure_ascii=False),
                    "job_description": json.dumps(trimmed_jd, ensure_ascii=False),
                }
            )
        except Exception as e:
            logger.exception("Groq call failed in ATSAgent")
            return {**_ATS_FALLBACK, "_error_reason": str(e)[:200]}

        parsed = parse_llm_json(response.content, fallback=_ATS_FALLBACK)

        # Enforce score bounds even if the LLM ignored the rubric
        raw_score = parsed.get("ats_score", 0)
        try:
            score = int(raw_score)
        except (TypeError, ValueError):
            score = 0
        parsed["ats_score"] = max(0, min(100, score))

        # Ensure list fields are actually lists (LLMs sometimes return strings)
        for key in (
            "matching_keywords",
            "missing_keywords",
            "formatting_issues",
            "recommendations",
        ):
            if not isinstance(parsed.get(key), list):
                parsed[key] = []

        if declared:
            # There is no file to check, so there is nothing to flag, whatever the model said
            parsed["formatting_issues"] = []

        return parsed

    def _chain_for_profile(self, role_family: str | None, declared: bool) -> Any:
        """The chain to run: the family's chain, with the declared note when it applies.

        A resume gets `_chain_for` as before. A declared profile gets the same prompt
        with the note added in front of the inputs (after the family hint, if any), built
        once per hint and kept.
        """
        if not declared:
            return self._chain_for(role_family)

        hint = family_hint(role_family)
        cache: dict[str, Any] = self.__dict__.setdefault("_declared_chains", {})
        chain = cache.get(hint)
        if chain is None:
            text = with_family_hint(self._PROMPT, role_family, before=self._HINT_BEFORE)
            text = text.replace(
                self._HINT_BEFORE, f"{DECLARED_NOTE}\n{self._HINT_BEFORE}", 1
            )
            chain = ChatPromptTemplate.from_template(text) | self.llm
            cache[hint] = chain
        return chain

    # ── Internal helpers ─────────────────────────────────────────────────

    def _trim_resume_for_scoring(self, resume: dict) -> dict:
        """Send only the fields the scoring rubric actually consumes, with no protected
        details (education without its dates, highlights without a clause that states one).
        """
        return {
            "skills": resume.get("skills", []),
            "experience_years": resume.get("experience_years", 0),
            "experience": [
                {
                    "role": e.get("role"),
                    "company": e.get("company"),
                    "highlights": self._clean_highlights(e.get("highlights")),
                }
                for e in resume.get("experience", [])[:5]  # cap to 5 most recent
            ],
            "education": scrub_education(resume.get("education")),
            # Licences and certificates can be the main requirement (RN, CPA, teaching
            # certificate), so the scorer needs to see them.
            "certifications": self._clean_certifications(resume.get("certifications")),
            "projects": [
                {"name": p.get("name"), "tech_stack": p.get("tech_stack", [])}
                for p in resume.get("projects", [])[:5]
            ],
        }

    @staticmethod
    def _clean_highlights(value: Any) -> list[Any]:
        """The first three highlights, each without a clause that states a protected
        detail. A highlight that is only such a statement is left out."""
        if not isinstance(value, list):
            return []
        cleaned = [redact(h) for h in value[:3]]
        return [h for h in cleaned if h or not isinstance(h, str)]

    @staticmethod
    def _clean_certifications(value: Any) -> list[str]:
        """Certification names as a short list of strings; anything else is dropped."""
        if not isinstance(value, list):
            return []
        names = [c.strip() for c in value if isinstance(c, str) and c.strip()]
        return names[:10]

    def _trim_jd_for_scoring(self, jd: dict) -> dict:
        """Send only fields the scoring rubric consumes.

        When the JD lists no required skills, the skills score is worked out from the
        duties and qualifications instead (the prompt says so), so those are sent too.
        Otherwise they are left out to keep the input small.
        """
        skills_required = jd.get("skills_required") or []
        trimmed = {
            "title": jd.get("title"),
            "role_level": jd.get("role_level"),
            "experience_years_min": jd.get("experience_years_min"),
            "skills_required": skills_required,
            "skills_preferred": jd.get("skills_preferred", []),
        }
        if not skills_required:
            trimmed["responsibilities"] = self._first_strings(
                jd.get("responsibilities")
            )
            trimmed["qualifications"] = self._first_strings(jd.get("qualifications"))
        return trimmed

    @staticmethod
    def _first_strings(value: Any, limit: int = 6) -> list[str]:
        if not isinstance(value, list):
            return []
        return [s.strip() for s in value if isinstance(s, str) and s.strip()][:limit]
