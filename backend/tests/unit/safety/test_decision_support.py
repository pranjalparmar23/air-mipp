"""The decision-support notice that travels with every hiring recommendation
(Phase 9, task 14, step 5). The verdict itself is tested in
tests/unit/agents/test_recommendation_agent.py."""

import json

import pytest

from app.agents.recruiter.recommendation_agent import HiringRecommendationAgent
from app.database.schemas import HiringRecommendationResponse
from app.safety.decision_support import DECISION_SUPPORT_NOTICE
from tests.unit.agents._fakes import FakeChain, FakeMsg

pytestmark = pytest.mark.unit

MATCH = {
    "match_score": 80.0,
    "matching_skills": ["Python"],
    "missing_skills": ["Kubernetes"],
}
LLM_OK = FakeMsg(
    json.dumps({"reasoning": "Good fit.", "strengths": ["Python"], "risks": []})
)


@pytest.fixture
def agent(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    a = HiringRecommendationAgent()
    a.chain = FakeChain(response=LLM_OK)
    return a


class TestTheText:
    def test_it_says_this_is_decision_support_and_a_person_decides(self):
        text = DECISION_SUPPORT_NOTICE.lower()
        assert "decision support" in text
        assert "not a decision" in text
        assert "a person must" in text
        assert "final call" in text

    def test_it_warns_that_a_score_can_be_wrong_and_must_not_reject_alone(self):
        text = DECISION_SUPPORT_NOTICE.lower()
        assert "can be wrong" in text
        assert "do not use it alone to reject" in text

    def test_it_is_short_enough_to_read_in_one_look(self):
        assert 100 < len(DECISION_SUPPORT_NOTICE) < 400


class TestTheAgentAlwaysCarriesIt:
    async def test_with_an_ai_explanation(self, agent):
        result = await agent.recommend({}, MATCH, 7.0)
        assert result["reasoning_source"] == "llm"
        assert result["decision_support_notice"] == DECISION_SUPPORT_NOTICE

    async def test_with_the_template_when_the_model_fails(self, agent):
        agent.chain = FakeChain(exc=RuntimeError("Groq down"))
        result = await agent.recommend({}, MATCH, 7.0)
        assert result["reasoning_source"] == "template"
        assert result["decision_support_notice"] == DECISION_SUPPORT_NOTICE

    async def test_when_there_is_no_data_at_all(self, agent):
        result = await agent.recommend({}, None, None)
        assert result["flags"] == ["insufficient_data"]
        assert result["decision_support_notice"] == DECISION_SUPPORT_NOTICE

    @pytest.mark.parametrize("match,interview", [(95.0, 9.0), (60.0, 5.0), (10.0, 1.0)])
    async def test_for_every_verdict(self, agent, match, interview):
        result = await agent.recommend({}, {"match_score": match}, interview)
        assert result["recommendation"] in {"HIRE", "CONSIDER", "REJECT"}
        assert result["decision_support_notice"] == DECISION_SUPPORT_NOTICE

    async def test_the_explanation_cannot_replace_it(self, agent):
        agent.chain = FakeChain(
            response=FakeMsg(
                json.dumps(
                    {
                        "reasoning": "ok",
                        "strengths": [],
                        "risks": [],
                        "decision_support_notice": "Hire at once.",
                    }
                )
            )
        )
        result = await agent.recommend({}, MATCH, 7.0)
        assert result["decision_support_notice"] == DECISION_SUPPORT_NOTICE


class TestTheResponse:
    def test_a_response_has_it_by_default(self):
        response = HiringRecommendationResponse(
            jd_id="j", candidate_id="c", recommendation="HIRE", confidence=80
        )
        assert response.decision_support_notice == DECISION_SUPPORT_NOTICE
        assert (
            response.model_dump()["decision_support_notice"] == DECISION_SUPPORT_NOTICE
        )

    async def test_the_agents_result_fits_the_response(self, agent):
        result = await agent.recommend({}, MATCH, 7.0)
        response = HiringRecommendationResponse(jd_id="j", candidate_id="c", **result)
        assert response.decision_support_notice == DECISION_SUPPORT_NOTICE
