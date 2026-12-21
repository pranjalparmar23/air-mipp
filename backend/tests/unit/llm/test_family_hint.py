"""Tests for the role-family hint and for the shape of the five audited prompts.

The hint (app/llm/prompts/family_hint.py) is added to a prompt only when a role family
is known. These tests also check that every prompt still builds, still takes the same
inputs, and that the worked examples inside the prompts are valid JSON.
"""

import json
from importlib import import_module
from types import SimpleNamespace

import pytest
from langchain_core.prompts import ChatPromptTemplate

from app.llm.prompts import family_hint as hint_module
from app.llm.prompts.family_hint import HEADING, family_hint, with_family_hint
from app.registry import get_family, list_families

# prompt module -> (constant name, the input variables the agents pass today)
PROMPTS = {
    "resume_prompts": ("RESUME_PARSE_PROMPT", {"resume_text"}),
    "ats_prompts": ("ATS_CHECK_PROMPT", {"resume", "job_description"}),
    "skill_prompts": ("SKILL_GAP_PROMPT", {"candidate_skills", "jd_skills"}),
    "jd_prompts": ("JD_PARSE_PROMPT", {"jd_text"}),
    "question_prompts": (
        "QUESTION_GEN_PROMPT",
        {"count", "jd", "resume", "skill_gaps"},
    ),
}
FAMILY_IDS = [f.id for f in list_families()]


def prompt_and_anchor(module_name: str) -> tuple[str, str]:
    module = import_module(f"app.llm.prompts.{module_name}")
    return getattr(module, PROMPTS[module_name][0]), module.HINT_BEFORE


def variables(template: str) -> set[str]:
    return set(ChatPromptTemplate.from_template(template).input_variables)


# ── the hint itself ──────────────────────────────────────────


@pytest.mark.parametrize("family_id", [None, "", "  ", "no-such-family", "general"])
def test_no_hint_when_there_is_no_usable_family(family_id):
    assert family_hint(family_id) == ""


@pytest.mark.parametrize("family_id", FAMILY_IDS)
def test_every_family_gets_a_short_hint_built_from_the_registry(family_id):
    family = get_family(family_id)
    text = family_hint(family_id)
    assert text.startswith(HEADING)
    assert family.label in text
    assert family.description in text
    assert family.example_roles[0] in text
    assert len(text) < 700  # a hint is a few lines, never a page


def test_the_track_changes_the_last_line():
    technical = family_hint("software-engineering")
    non_technical = family_hint("healthcare")
    assert "tools, languages, platforms and methods" in technical
    assert "licences and certifications" in non_technical
    assert "Do not expect a software stack" in non_technical
    assert "Do not expect a software stack" not in technical


def test_the_family_id_is_matched_the_way_the_registry_matches_it():
    assert family_hint(" Healthcare ") == family_hint("healthcare")


def test_braces_in_registry_text_stay_literal(monkeypatch):
    odd = SimpleNamespace(
        selectable=True,
        label="Odd {family}",
        description="Uses {curly} braces.",
        example_roles=("Role {A}",),
        track="technical",
    )
    monkeypatch.setattr(hint_module, "get_family", lambda _id: odd)
    template = "Before\n\nANCHOR\n\nInput: {value}"
    built = with_family_hint(template, "odd", before="ANCHOR")
    rendered = ChatPromptTemplate.from_template(built).format(value="x")
    assert "Odd {family}" in rendered and "Uses {curly} braces." in rendered
    assert variables(built) == {"value"}


# ── putting it into a prompt ─────────────────────────────────


def test_the_hint_goes_in_front_of_the_anchor_and_nothing_else_changes():
    template = "Rules\n\n## Inputs\n\n{value}\n"
    built = with_family_hint(template, "healthcare", before="## Inputs")
    hint = family_hint("healthcare")
    assert built == f"Rules\n\n{hint}\n\n## Inputs\n\n{{value}}\n"
    assert built.replace(f"{hint}\n\n", "") == template


def test_no_family_returns_the_prompt_unchanged():
    template = "Rules\n\n## Inputs\n\n{value}\n"
    assert with_family_hint(template, None, before="## Inputs") is template


@pytest.mark.parametrize("family_id", [None, "healthcare"])
@pytest.mark.parametrize("template", ["no anchor here", "## Inputs\n## Inputs"])
def test_a_missing_or_repeated_anchor_is_an_error_even_without_a_family(
    template, family_id
):
    with pytest.raises(ValueError, match="exactly once"):
        with_family_hint(template, family_id, before="## Inputs")


# ── the five prompts ─────────────────────────────────────────


@pytest.mark.parametrize("module_name", PROMPTS)
def test_each_prompt_keeps_the_inputs_the_agents_pass(module_name):
    prompt, _ = prompt_and_anchor(module_name)
    assert variables(prompt) == PROMPTS[module_name][1]


@pytest.mark.parametrize("module_name", PROMPTS)
def test_each_prompt_has_one_insertion_point(module_name):
    prompt, anchor = prompt_and_anchor(module_name)
    assert prompt.count(anchor) == 1


@pytest.mark.parametrize("family_id", FAMILY_IDS)
@pytest.mark.parametrize("module_name", PROMPTS)
def test_a_hint_never_changes_a_prompts_inputs(module_name, family_id):
    prompt, anchor = prompt_and_anchor(module_name)
    built = with_family_hint(prompt, family_id, before=anchor)
    assert variables(built) == PROMPTS[module_name][1]
    assert built.index(HEADING) < built.index(anchor)


def worked_examples(rendered: str) -> list[str]:
    """Every JSON object that follows the words 'Expected output:' in a prompt."""
    found = []
    decoder = json.JSONDecoder()
    start = 0
    while (at := rendered.find("Expected output:", start)) != -1:
        brace = rendered.index("{", at)
        _, end = decoder.raw_decode(rendered[brace:])
        found.append(rendered[brace : brace + end])
        start = brace + end
    return found


@pytest.mark.parametrize(
    ("module_name", "count"),
    [
        ("resume_prompts", 2),
        ("ats_prompts", 2),
        ("skill_prompts", 2),
        ("jd_prompts", 2),
    ],
)
def test_the_worked_examples_are_valid_json(module_name, count):
    """Each of these prompts has a technical example and a non-technical one."""
    prompt, _ = prompt_and_anchor(module_name)
    inputs = {name: "x" for name in variables(prompt)}
    rendered = ChatPromptTemplate.from_template(prompt).format(**inputs)
    assert len(worked_examples(rendered)) == count


def test_the_second_ats_example_follows_its_own_rubric():
    """27 of 40 (skills, from responsibilities) + 20 + 15 + 12 + 10 = 84."""
    prompt, _ = prompt_and_anchor("ats_prompts")
    rendered = ChatPromptTemplate.from_template(prompt).format(
        resume="x", job_description="x"
    )
    second = json.loads(worked_examples(rendered)[1])
    assert second["ats_score"] == 27 + 20 + 15 + 12 + 10


# ── the audit fixes are in the text ──────────────────────────


def test_the_jd_prompt_no_longer_limits_skills_to_technical_ones():
    prompt, _ = prompt_and_anchor("jd_prompts")
    assert "technical skills, tools, frameworks, languages" not in prompt
    assert "skills, tools, methods, certifications or licences" in prompt
    assert '"Staff" in a title such as "Staff Nurse"' in prompt


def test_the_ats_prompt_says_what_to_do_without_required_skills():
    prompt, _ = prompt_and_anchor("ats_prompts")
    assert "lists no required skills" in prompt
    assert "technical stack" not in prompt
    assert "no project details" not in prompt


def test_the_skill_gap_prompt_is_not_a_technical_recruiter_and_has_other_fields():
    prompt, _ = prompt_and_anchor("skill_prompts")
    assert "technical recruiter" not in prompt
    for pair in ('"P&L" ↔ "Profit and Loss"', '"Accounting" ↔ "Auditing"'):
        assert pair in prompt
    assert "give no learning time" in prompt


def test_the_resume_prompt_has_a_non_technical_skills_example():
    prompt, _ = prompt_and_anchor("resume_prompts")
    assert '"Patient assessment", "Budgeting"' in prompt
    assert "licences, registrations and certificates in `certifications`" in " ".join(
        prompt.split()
    )


def test_the_question_prompt_explains_the_technical_category():
    prompt, _ = prompt_and_anchor("question_prompts")
    assert "not only software" in prompt
