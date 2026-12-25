"""CandidateGraph — orchestrates the candidate analysis pipeline via LangGraph.

The graph has two entry patterns:
  1. Full pipeline (parse → ATS → gap → roadmap) — for /resume/upload followed by
     analysis, though currently we run analyses on-demand via the run_* methods.
  2. Individual sub-runs (ATS only, skill-gap only, roadmap only) — for the three
     dedicated endpoints. Each takes already-parsed resume_data and jd_data.

Both interview and evaluation live in Phase 4 — imported here for wiring but the
graph doesn't yet include them as nodes.
"""

import logging
from typing import Any

from langgraph.graph import END, StateGraph

from app.agents.candidate.ats_agent import ATSAgent
from app.agents.candidate.resume_parser import ResumeParserAgent
from app.agents.candidate.roadmap_agent import RoadmapAgent
from app.agents.candidate.skill_gap_agent import SkillGapAgent
from app.graphs.graph_state import AirMippState
from app.registry import FALLBACK_FAMILY, resolve_family
from app.services.declared_profile import source_of

logger = logging.getLogger(__name__)


def candidate_skills(resume_data: Any) -> list[str]:
    """What the skill-gap agent is told the candidate can do.

    The resume's `skills`, then its `certifications` (a nurse's "RN licence" or an
    accountant's "CPA" is listed there, and a JD asks for it as a required skill). A
    certificate that repeats a skill (same words, any case) is left out, and the skills
    keep their order and their content. Anything that is not a list of text is ignored,
    the same as the agent does with its input.
    """
    if not isinstance(resume_data, dict):
        return []
    skills = resume_data.get("skills")
    result = list(skills) if isinstance(skills, list) else []
    seen = {s.strip().lower() for s in result if isinstance(s, str)}

    certificates = resume_data.get("certifications")
    for certificate in certificates if isinstance(certificates, list) else []:
        if not isinstance(certificate, str):
            continue
        name = certificate.strip()
        if name and name.lower() not in seen:
            seen.add(name.lower())
            result.append(name)
    return result


class CandidateGraph:
    """Orchestrates the candidate-side agent flow.

    Usage:
        graph = CandidateGraph()

        # Individual analyses (what the routes call today):
        ats = await graph.run_ats_check(resume_data, jd_data, user_id)
        gap = await graph.run_skill_gap(resume_data, jd_data, user_id)
        plan = await graph.run_learning_plan(resume_data, jd_data, user_id)
    """

    def __init__(self):
        self.parser = ResumeParserAgent()
        self.ats = ATSAgent()
        self.skill_gap = SkillGapAgent()
        self.roadmap = RoadmapAgent()
        self.graph = self._build()

    # ── Graph definition ─────────────────────────────────────────────────

    def _build(self):
        """Define the full pipeline as a LangGraph.

        Currently used mostly for its ainvoke() semantics + typed state; individual
        endpoints call the underlying agents directly via the run_* helpers below.
        The full graph exists for future 'run everything in one shot' use cases.
        """
        g = StateGraph(AirMippState)

        g.add_node("parse_resume", self._parse_resume)
        g.add_node("ats_check", self._ats_check)
        g.add_node("skill_gap_analysis", self._skill_gap_analysis)
        g.add_node("generate_roadmap", self._generate_roadmap)

        g.set_entry_point("parse_resume")
        g.add_edge("parse_resume", "ats_check")
        g.add_edge("ats_check", "skill_gap_analysis")
        g.add_edge("skill_gap_analysis", "generate_roadmap")
        g.add_edge("generate_roadmap", END)

        return g.compile()

    # ── Node implementations ─────────────────────────────────────────────

    async def _parse_resume(self, state: AirMippState) -> dict[str, Any]:
        parsed = await self.parser.parse(state.get("raw_resume_text", ""))
        return {"resume_data": parsed}

    async def _ats_check(self, state: AirMippState) -> dict[str, Any]:
        result = await self.ats.analyze(
            state.get("resume_data") or {},
            state.get("jd_data") or {},
        )
        return {
            "ats_score": result.get("ats_score", 0),
            "ats_feedback": result,
        }

    async def _skill_gap_analysis(self, state: AirMippState) -> dict[str, Any]:
        result = await self.skill_gap.analyze(
            candidate_skills(state.get("resume_data")),
            (state.get("jd_data") or {}).get("skills_required", []),
        )
        return {
            "skill_gap": result.get("missing_skills", []),
            "skill_gap_details": result,
        }

    async def _generate_roadmap(self, state: AirMippState) -> dict[str, Any]:
        target_role = (state.get("jd_data") or {}).get("title") or "target role"
        plan = await self.roadmap.generate(
            state.get("skill_gap", []),
            target_role,
        )
        return {"learning_plan": plan}

    # ── Public run methods (called by routes) ────────────────────────────

    async def run_ats_check(
        self,
        *,
        resume_data: dict,
        jd_data: dict,
        user_id: str,
    ) -> dict[str, Any]:
        """Run just the ATS scoring step against already-parsed inputs.

        Returns dict shaped for ATSScoreResponse (minus resume_id/jd_id which the
        route adds). `basis` says what was scored: "resume", or "declared" for a profile
        the candidate typed because they have no resume yet.
        """
        result = await self.ats.analyze(resume_data, jd_data)
        return {
            "basis": source_of(resume_data),
            "ats_score": result.get("ats_score", 0),
            "matching_keywords": result.get("matching_keywords", []),
            "missing_keywords": result.get("missing_keywords", []),
            "formatting_issues": result.get("formatting_issues", []),
            "recommendations": result.get("recommendations", []),
            "summary": result.get("summary"),
        }

    async def run_skill_gap(
        self,
        *,
        resume_data: dict,
        jd_data: dict,
        user_id: str,
    ) -> dict[str, Any]:
        """Run just the skill-gap analysis. Returns dict shaped for SkillGapResponse.

        The resume's certificates and licences count as skills here (see
        `candidate_skills`).
        """
        resume_skills = candidate_skills(resume_data)
        jd_skills = jd_data.get("skills_required", []) or []

        result = await self.skill_gap.analyze(resume_skills, jd_skills)

        # Ensure the response shape is always complete even if the LLM dropped fields
        return {
            "missing_skills": result.get("missing_skills", []),
            "matching_skills": result.get("matching_skills", []),
            "gap_percentage": float(result.get("gap_percentage") or 0.0),
        }

    async def run_learning_plan(
        self,
        *,
        resume_data: dict,
        jd_data: dict,
        user_id: str,
        hours_per_week: int | None = None,
        free_only: bool = True,
    ) -> dict[str, Any]:
        """Run skill-gap → roadmap in one call.

        The roadmap needs to know what skills to teach (gap), so we always compute
        the gap first even if the caller only wants the plan.

        `hours_per_week` is the most the candidate can give a week, and `free_only`
        keeps the plan to free resources (see RoadmapAgent.generate). The role family
        comes from the JD's title through the registry; a title that matches no family,
        or matches two equally well, gives `general` and the plan has no role hint.

        Besides the weeks, the result carries `sources` (the reviewed pages the plan
        links to) and `notice` (set when the plan is not based on any reviewed source),
        both straight from the roadmap agent, and the settings the plan was made with.
        """
        resume_skills = candidate_skills(resume_data)
        jd_skills = jd_data.get("skills_required", []) or []
        target_role = jd_data.get("title") or "target role"

        gap = await self.skill_gap.analyze(resume_skills, jd_skills)
        priority_skills = (
            gap.get("priority_missing") or gap.get("missing_skills", [])[:5]
        )

        family = resolve_family(jd_data.get("title"))
        role_family = family.id if family is not None else FALLBACK_FAMILY

        plan = await self.roadmap.generate(
            priority_skills,
            target_role,
            role_family=role_family,
            hours_per_week=hours_per_week,
            free_only=free_only,
        )

        weeks = plan.get("weeks", [])
        return {
            "target_role": target_role,
            "role_family": role_family,
            # Counted from the weeks, so a plan that failed (no weeks) says 0 weeks
            "total_weeks": len(weeks),
            "total_hours": plan.get("total_hours", 0),
            "hours_per_week": plan.get("hours_per_week"),
            "free_only": plan.get("free_only", free_only),
            "weeks": weeks,
            "summary": plan.get("summary"),
            "sources": plan.get("sources", []),
            "notice": plan.get("notice"),
        }
