"""Pins the exact text of the audited prompts (Phase 9, task 3, step 4; roadmap added in task 9).

Before this file, nothing failed when one of these prompts changed, so a reword could
change what the model sees without anyone noticing (audit finding X-3). Each prompt now
has a fingerprint (SHA-256 of its full text). Any edit, even one character, fails the test
for that prompt and prints the new fingerprint.

When you change a prompt on purpose:
  1. Read the diff and check the prompt still takes the same inputs.
  2. Check the effect on the golden sets (Task 16) if a model run is possible.
  3. Paste the new fingerprint from the failure message into PINS below.

These tests do not say the text is *good*. They say it did not change by accident.
"""

import hashlib
from importlib import import_module

import pytest

from app.llm.prompts.family_hint import with_family_hint

# prompt module -> (constant name, SHA-256 of the text; the first five as of 2026-12-21
# (Phase 9 task 3), the roadmap prompt as of 2026-12-25 (Phase 9 task 9, step 3), the recommendation
# prompt as of 2026-12-25 (Phase 9 task 11, step 4; its text was not changed then). The question
# prompt was changed on 2026-12-27 (Phase 9 task 14, step 2: a rule against protected topics).)
PINS = {
    "resume_prompts": (
        "RESUME_PARSE_PROMPT",
        "e968a6b31871059791bf4bfcafa5e3cbb48920bb1061a55a6de6fefc42b26cbc",
    ),
    "ats_prompts": (
        "ATS_CHECK_PROMPT",
        "01c1a7040ffa2f1921fd0300145e8d5f2fdcf228303ab45bbc4db71fa92f3888",
    ),
    "skill_prompts": (
        "SKILL_GAP_PROMPT",
        "b15f09888204e987a1826f7956995d9745479682dd959ef9c4094ddbd3ff4e4b",
    ),
    "jd_prompts": (
        "JD_PARSE_PROMPT",
        "f11eca4ea940b07e7ee64e5c4ae732c5c8dc93b04bbdd67433680122ebef6f05",
    ),
    "question_prompts": (
        "QUESTION_GEN_PROMPT",
        "caf26d18bf073d37277759809d13e0cfb2ed3c062770c8b3777e5a9f571c877a",
    ),
    "roadmap_prompts": (
        "ROADMAP_PROMPT",
        "5e0d470f5c0d0c66b18d87cb8e4a4801732360e48af9eb241f0ed783b37bd050",
    ),
    "recommendation_prompts": (
        "RECOMMENDATION_PROMPT",
        "cbcd6401b01421f02646a49d9249b55e58fb2ced6ea0b4699cb68f35883c4309",
    ),
}

# Wording the audit found and removed. A later edit that brings one back is probably a
# mistake: each assumes the person is a software engineer.
REMOVED_PHRASES = [
    "technical recruiter",
    "technical stack",
    "technical skills, tools, frameworks",
    "same tech",
    "no project details",
    "no skills section",
    "BS in CS",
]


def load(module_name: str) -> tuple[object, str]:
    module = import_module(f"app.llm.prompts.{module_name}")
    return module, getattr(module, PINS[module_name][0])


@pytest.mark.parametrize("module_name", sorted(PINS))
def test_the_prompt_text_has_not_changed(module_name):
    _, text = load(module_name)
    expected = PINS[module_name][1]
    actual = hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert actual == expected, (
        f"The text of {PINS[module_name][0]} changed ({len(text)} characters).\n"
        f"If this was on purpose, review the diff and set the fingerprint in PINS to:\n"
        f"    {actual}"
    )


@pytest.mark.parametrize("module_name", sorted(PINS))
def test_with_no_family_the_text_sent_is_the_pinned_text(module_name):
    module, text = load(module_name)
    for family in (None, "", "general", "no-such-family"):
        assert with_family_hint(text, family, before=module.HINT_BEFORE) == text


@pytest.mark.parametrize("module_name", sorted(PINS))
@pytest.mark.parametrize("phrase", REMOVED_PHRASES)
def test_wording_the_audit_removed_has_not_come_back(module_name, phrase):
    _, text = load(module_name)
    assert phrase.lower() not in text.lower()


def test_every_pinned_prompt_is_one_the_agents_use():
    # If an agent starts using another prompt, it must be added to PINS, so the
    # protection does not quietly stop covering a prompt that matters.
    from app.agents.candidate.ats_agent import ATSAgent
    from app.agents.candidate.resume_parser import ResumeParserAgent
    from app.agents.candidate.roadmap_agent import RoadmapAgent
    from app.agents.candidate.skill_gap_agent import SkillGapAgent
    from app.agents.recruiter.jd_analyzer import JDAnalyzerAgent
    from app.agents.recruiter.question_agent import QuestionGenerationAgent
    from app.agents.recruiter.recommendation_agent import HiringRecommendationAgent

    used = {
        agent._PROMPT
        for agent in (
            ResumeParserAgent,
            RoadmapAgent,
            ATSAgent,
            SkillGapAgent,
            JDAnalyzerAgent,
            QuestionGenerationAgent,
            HiringRecommendationAgent,
        )
    }
    pinned = {load(name)[1] for name in PINS}
    assert used == pinned
