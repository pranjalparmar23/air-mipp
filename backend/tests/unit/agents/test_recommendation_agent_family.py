"""HiringRecommendationAgent takes a role family (Phase 9, task 11, step 4).

What is pinned here:
  - With no family, `general` or an unknown family, the explanation runs on the agent's
    own chain, exactly as before.
  - With a known family, the explanation runs on a chain whose prompt carries the family's
    hint in front of the inputs.
  - The verdict, the confidence and the scores never depend on the family: the family only
    changes the prompt that writes the explanation.
  - When there is too little data to explain, no chain runs, family or not.

The model is replaced with a recorder, so nothing leaves the test.
"""

import pytest
from langchain_core.runnables import RunnableLambda

from app.agents.recruiter.recommendation_agent import HiringRecommendationAgent
from app.llm.prompts.recommendation_prompts import (
    HINT_BEFORE,
    RECOMMENDATION_PROMPT,
)
from app.registry import list_families
from tests.unit.agents._fakes import FakeChain, FakeMsg

FAMILIES = list_families()
NON_TECH = next(f for f in FAMILIES if f.track == "non_technical")
TECH = next(f for f in FAMILIES if f.track == "technical")

CANDIDATE = {"skills": ["Triage"], "experience_years": 4}
MATCH = {
    "match_score": 82.0,
    "skill_match": 80.0,
    "experience_match": 100.0,
    "semantic_match": 70.0,
    "matching_skills": ["Triage"],
    "missing_skills": ["BLS"],
}
JD = {"title": "Staff Nurse"}
EXPLANATION = '{"reasoning": "Good fit.", "strengths": ["Triage"], "risks": ["BLS"]}'


def capture_llm(agent) -> list[str]:
    seen: list[str] = []

    def fake(prompt_value):
        seen.append(prompt_value.to_string())
        return FakeMsg(EXPLANATION)

    agent.llm = RunnableLambda(fake)
    return seen


@pytest.fixture
def agent():
    return HiringRecommendationAgent()


async def recommend(agent, **kwargs):
    return await agent.recommend(CANDIDATE, MATCH, 8.0, jd_data=JD, **kwargs)


class TestWithoutFamily:
    @pytest.mark.parametrize("family", [None, "", "general", "no-such-family"])
    async def test_it_uses_the_original_chain(self, agent, family):
        fake = FakeChain(response=FakeMsg(EXPLANATION))
        agent.chain = fake
        seen = capture_llm(agent)

        await recommend(agent, role_family=family)

        assert len(fake.calls) == 1
        assert seen == []

    async def test_the_default_is_no_family(self, agent):
        fake = FakeChain(response=FakeMsg(EXPLANATION))
        agent.chain = fake

        await recommend(agent)

        assert len(fake.calls) == 1

    async def test_the_input_sent_does_not_depend_on_the_family(self, agent):
        none_chain = FakeChain(response=FakeMsg(EXPLANATION))
        agent.chain = none_chain
        await recommend(agent)
        general_chain = FakeChain(response=FakeMsg(EXPLANATION))
        agent.chain = general_chain
        await recommend(agent, role_family="general")

        assert none_chain.calls == general_chain.calls


class TestWithFamily:
    async def test_it_runs_a_chain_with_the_hint_before_the_inputs(self, agent):
        fake = FakeChain(response=FakeMsg(EXPLANATION))
        agent.chain = fake
        seen = capture_llm(agent)

        result = await recommend(agent, role_family=NON_TECH.id)

        assert fake.calls == []
        assert len(seen) == 1
        text = seen[0]
        assert "## Role context" in text
        assert NON_TECH.label in text
        assert text.index("## Role context") < text.index("Evidence:")
        assert result["reasoning_source"] == "llm"

    async def test_the_hint_follows_the_family(self, agent):
        seen = capture_llm(agent)

        await recommend(agent, role_family=TECH.id)
        await recommend(agent, role_family=NON_TECH.id)

        assert TECH.label in seen[0] and NON_TECH.label not in seen[0]
        assert NON_TECH.label in seen[1] and TECH.label not in seen[1]

    async def test_the_evidence_is_still_in_the_prompt(self, agent):
        seen = capture_llm(agent)

        await recommend(agent, role_family=NON_TECH.id)

        text = seen[0]
        assert "Decision: HIRE" in text
        assert "82.0 / 100" in text
        assert "BLS" in text
        assert "8.0 / 10" in text

    def test_the_chain_is_built_once_per_family(self, agent):
        first = agent._chain_for(NON_TECH.id)
        assert agent._chain_for(NON_TECH.id) is first
        assert agent._chain_for(TECH.id) is not first
        assert agent._chain_for(None) is agent.chain


class TestTheVerdictDoesNotDependOnTheFamily:
    @pytest.mark.parametrize("family", [None, "general", "healthcare", "sales", "data"])
    async def test_same_verdict_scores_and_flags(self, agent, family):
        capture_llm(agent)
        baseline = await recommend(agent)

        result = await recommend(agent, role_family=family)

        for key in (
            "recommendation",
            "confidence",
            "combined_score",
            "match_score",
            "interview_score",
            "flags",
        ):
            assert result[key] == baseline[key], key

    async def test_every_family_gives_the_same_verdict(self, agent):
        capture_llm(agent)
        baseline = await recommend(agent)

        for family in FAMILIES:
            result = await recommend(agent, role_family=family.id)
            assert result["recommendation"] == baseline["recommendation"], family.id
            assert result["confidence"] == baseline["confidence"], family.id


class TestNoChainWhenThereIsNothingToExplain:
    async def test_insufficient_data_never_reaches_a_chain(self, agent):
        fake = FakeChain(response=FakeMsg(EXPLANATION))
        agent.chain = fake
        seen = capture_llm(agent)

        result = await agent.recommend({}, None, None, role_family=NON_TECH.id)

        assert "insufficient_data" in result["flags"]
        assert result["reasoning_source"] == "template"
        assert fake.calls == [] and seen == []

    async def test_a_model_failure_still_falls_back_to_the_template(self, agent):
        def boom(prompt_value):
            raise RuntimeError("model down")

        agent.llm = RunnableLambda(boom)

        result = await recommend(agent, role_family=NON_TECH.id)

        assert result["reasoning_source"] == "template"
        assert result["recommendation"] == "HIRE"


class TestThePrompt:
    def test_the_anchor_appears_once_in_the_prompt(self):
        assert RECOMMENDATION_PROMPT.count(HINT_BEFORE) == 1

    def test_the_agent_names_its_prompt_and_anchor(self):
        assert HiringRecommendationAgent._PROMPT is RECOMMENDATION_PROMPT
        assert HiringRecommendationAgent._HINT_BEFORE == HINT_BEFORE
