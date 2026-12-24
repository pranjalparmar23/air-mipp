"""What the interviewer needs for one interview, built from its set-up (Phase 9, task 7).

An interview that has a saved set-up (`InterviewConfig`) is run by an interviewer that
knows the interview type, the level and the field. This module turns the set-up into the
three things the interviewer needs, and nothing else. It is pure Python: no model, no
network, no database.

  build_brief(config, company)       the checked facts about this interview
  brief.retrieval_attempts()         the filters for the knowledge search, best first
  render_opening_brief(brief)        the text for the first question's prompt
  render_followup_brief(brief, n)    the text for question n's prompt
  render_company_note(brief)         what the interviewer may and may not say about the
                                     company

The text is given to the prompts (`INTERVIEW_PROMPT_V2`, `FOLLOWUP_PROMPT_V2`) as
*variables*, so a curly brace in it is only text.

Where the pieces come from, so each has one owner:
  - what the interview looks at: `focus` in interview_types.yaml
  - how the interviewer behaves, level by level, and who the panel members are: the guide
    in app/llm/interviewers/
  - what field the role is in: the family hint (app/llm/prompts/family_hint.py)
  - which knowledge to search: the registries, through `InterviewConfig`
"""

from dataclasses import dataclass
from typing import Any

from app.registry.interviewers import InterviewerGuide, get_interviewer_guide
from app.services.interview_config import InterviewConfig

# The interview service and the agent use this text when no company was given.
_NO_COMPANY_NAMES = frozenset({"", "the company"})
# A company name goes into a prompt, so it is kept to one short line.
MAX_COMPANY_LENGTH = 100


@dataclass(frozen=True)
class InterviewBrief:
    guide: InterviewerGuide
    type_id: str
    type_label: str
    focus: tuple[str, ...]
    family_id: str
    level_id: str
    level_label: str
    filters: dict[str, str | None]  # domain, role_family, level (None = do not filter)
    content_types: tuple[str, ...]  # empty = no knowledge applies to this type
    company: str  # "" when no company was named

    @property
    def uses_knowledge(self) -> bool:
        """Whether any reviewed material applies to this type at all."""
        return bool(self.content_types)

    def retrieval_attempts(self) -> tuple[dict[str, Any], ...]:
        """The keyword arguments for the knowledge search, most specific first.

        The first attempt uses every filter. The second drops the level and keeps the
        field and the content types, for when the knowledge base has nothing for that
        level. A level that was not set gives one attempt. A type with no content types
        gives none: an empty list must never reach the retriever as "no filter".
        """
        if not self.content_types:
            return ()
        full: dict[str, Any] = {k: v for k, v in self.filters.items() if v}
        full["content_type"] = self.content_types
        widened = {k: v for k, v in full.items() if k != "level"}
        return (full,) if widened == full else (full, widened)


def _clean_company(company: str | None) -> str:
    """One short line, or "" when no company was really named."""
    text = " ".join((company or "").split())[:MAX_COMPANY_LENGTH].strip()
    return "" if text.lower() in _NO_COMPANY_NAMES else text


def build_brief(config: InterviewConfig, company: str | None = None) -> InterviewBrief:
    """The facts the interviewer needs for the interview set up by `config`."""
    kind = config.type_info
    level = config.level_info
    return InterviewBrief(
        guide=get_interviewer_guide(kind.id),
        type_id=kind.id,
        type_label=kind.label,
        focus=tuple(kind.focus),
        family_id=config.family.id,
        level_id=level.id,
        level_label=level.label,
        filters=dict(config.filters),
        content_types=tuple(config.content_types),
        company=_clean_company(company),
    )


def render_company_note(brief: InterviewBrief) -> str:
    """What the interviewer may say about the company: its name, and nothing else the
    prompt does not give it."""
    if not brief.company:
        return (
            "No company was named. Do not mention or invent a company; ask about the "
            "role and the field."
        )
    return (
        f"The interview is for a role at {brief.company}. You may use the company's "
        "name, but you know nothing about it beyond what this prompt gives you: never "
        "state or imply anything about its products, culture, values, pay, size, news "
        "or interview process, and do not claim to speak for its real interviewers."
    )


def _common_lines(brief: InterviewBrief) -> list[str]:
    guide = brief.guide
    level = f"The candidate's level: {brief.level_label}."
    note = guide.level_note(brief.level_id)
    lines = [
        f"Interview type: {brief.type_label}. It looks at: {'; '.join(brief.focus)}.",
        f"Who you are: {guide.persona}",
        f"How you ask: {guide.style}",
        f"{level} {note}".strip(),
    ]
    if guide.voices:
        lines += ["", "The interviewers. You voice every one of them, one at a time:"]
        lines += [f"- {voice.name}: {voice.concern}" for voice in guide.voices]
    lines += ["", "Never do this:"]
    lines += [f"- {text}" for text in guide.avoid]
    return lines


def _speaker_lines(brief: InterviewBrief, question_number: int) -> list[str]:
    voice = brief.guide.voice_for(question_number)
    if voice is None:
        return []
    return [
        "",
        f"This question is asked by the {voice.name}. Their concern: "
        f"{voice.concern.rstrip('.')}. Write only what that person would say, with no "
        "name and no label: the name is added for you.",
    ]


def render_opening_brief(brief: InterviewBrief) -> str:
    """The interviewer's brief for the first question."""
    lines = _common_lines(brief)
    lines += ["", f"How to open: {brief.guide.opening}"]
    lines += _speaker_lines(brief, 1)
    return "\n".join(lines)


def render_followup_brief(brief: InterviewBrief, question_number: int) -> str:
    """The interviewer's brief for question `question_number` (counted from 1)."""
    lines = _common_lines(brief)
    lines += ["", f"How to choose the next question: {brief.guide.next_question}"]
    lines += _speaker_lines(brief, question_number)
    return "\n".join(lines)
