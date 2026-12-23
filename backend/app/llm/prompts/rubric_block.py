"""Turns a rubric into the text of the evaluation prompt (Phase 9, task 6).

Two pure functions, no model and no database:

  render_rubric(rubric, level_id)   the rubric as a block of plain text
  render_json_shape(rubric)         the JSON reply the model is asked for

Both are given to the prompt as *variables*, so a brace in a rubric file is only text and
cannot be read as a template field. The weights are left out on purpose: the model only
gives scores, and the overall score is worked out in code from them.
"""

from app.registry.roles import get_level
from app.registry.rubrics import Rubric


def render_rubric(rubric: Rubric, level_id: str | None = None) -> str:
    """The rubric as text: who is scored, each dimension with its score bands, the
    level note and the fairness rules."""
    lines = [f"Rubric ({rubric.id}): {rubric.audience}", ""]
    lines.append(
        "Score each dimension from 0 to 10. The anchors say what an answer in each "
        "score band looks like."
    )
    for number, dimension in enumerate(rubric.dimensions, start=1):
        lines += [
            "",
            f"{number}. {dimension.key} ({dimension.label})",
            f"   Measures: {dimension.definition}",
            f"   Does not measure: {dimension.not_this}",
        ]
        lines += [f"   {band}: {text}" for band, text in dimension.anchors]

    level = get_level(level_id)
    note = rubric.level_note(level_id)
    if level is not None and note:
        lines += [
            "",
            "Level: the anchors describe a typical mid-level candidate. This candidate "
            f"chose the level '{level.label}'. {note}",
        ]

    lines += ["", "Fairness rules:"]
    lines += [f"- {text}" for text in rubric.fairness_notes]
    return "\n".join(lines)


def render_json_shape(rubric: Rubric) -> str:
    """The reply shape: one number per dimension, in the rubric's order, then the lists."""
    scores = [f'  "{key}": 0,' for key in rubric.keys]
    return "\n".join(
        [
            "{",
            *scores,
            '  "strengths": ["..."],',
            '  "improvements": ["..."],',
            '  "summary": "..."',
            "}",
        ]
    )
