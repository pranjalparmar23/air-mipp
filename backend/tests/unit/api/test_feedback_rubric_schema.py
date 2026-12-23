"""The feedback response carries the rubric that scored it (Phase 9, task 6, step 5)."""

import pytest
from pydantic import ValidationError

from app.agents.shared.evaluation_agent import EvaluationAgent
from app.database.schemas import InterviewFeedbackResponse
from app.registry import get_rubric, get_rubrics

LEGACY = {
    "scores": {
        "communication": 8.0,
        "technical_knowledge": 6.0,
        "problem_solving": 7.0,
        "confidence": 7.0,
    },
    "overall_score": 7.0,
    "strengths": ["Clear"],
    "improvements": ["Be specific"],
    "summary": "Good.",
}


def _scored(rubric_id: str) -> dict:
    rubric = get_rubric(rubric_id)
    return {
        **LEGACY,
        "scores": {key: 7.0 for key in rubric.keys},
        "rubric": EvaluationAgent._rubric_info(rubric),
    }


class TestFeedbackSchema:
    def test_feedback_saved_before_rubrics_has_no_rubric(self):
        response = InterviewFeedbackResponse(**LEGACY)
        assert response.rubric is None
        assert response.model_dump()["rubric"] is None

    @pytest.mark.parametrize("rubric_id", get_rubrics().ids())
    def test_feedback_from_every_rubric_is_accepted(self, rubric_id):
        response = InterviewFeedbackResponse(**_scored(rubric_id))
        rubric = get_rubric(rubric_id)
        assert response.rubric is not None
        assert response.rubric.id == rubric_id
        assert response.rubric.version == rubric.version
        assert response.rubric.ref == rubric.ref
        assert [d.key for d in response.rubric.dimensions] == list(response.scores)

    def test_the_weights_and_labels_come_through(self):
        response = InterviewFeedbackResponse(**_scored("technical"))
        dimensions = response.model_dump()["rubric"]["dimensions"]
        assert dimensions[0] == {
            "key": "field_knowledge",
            "label": "Knowledge of the field",
            "short": "Knowledge",
            "weight": 0.30,
        }
        assert sum(d["weight"] for d in dimensions) == pytest.approx(1.0)

    def test_the_result_the_agent_gives_on_failure_is_accepted(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "test-key")
        failed = EvaluationAgent()._fallback(get_rubric("case"))
        failed.pop("_parse_error")
        response = InterviewFeedbackResponse(**failed, parse_error=True)
        assert response.rubric is not None and response.rubric.id == "case"
        assert response.overall_score == 0.0

    @pytest.mark.parametrize("missing", ["id", "version", "ref"])
    def test_a_rubric_entry_needs_its_identity(self, missing):
        data = _scored("technical")
        del data["rubric"][missing]
        with pytest.raises(ValidationError):
            InterviewFeedbackResponse(**data)

    def test_a_dimension_needs_its_short_name(self):
        data = _scored("technical")
        del data["rubric"]["dimensions"][0]["short"]
        with pytest.raises(ValidationError):
            InterviewFeedbackResponse(**data)

    def test_the_version_is_a_whole_number(self):
        data = _scored("technical")
        data["rubric"]["version"] = "second"
        with pytest.raises(ValidationError):
            InterviewFeedbackResponse(**data)

    def test_the_field_is_in_the_published_schema_and_is_optional(self):
        schema = InterviewFeedbackResponse.model_json_schema()
        assert "rubric" in schema["properties"]
        assert "rubric" not in schema.get("required", [])
