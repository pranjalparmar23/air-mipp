"""Tests for the text built from a rubric (Phase 9, task 6, step 4)."""

import json

import pytest

from app.llm.prompts.rubric_block import render_json_shape, render_rubric
from app.registry import BANDS, get_registry, get_rubric, get_rubrics

LEVEL_IDS = tuple(lv.id for lv in get_registry().list_levels())
IDS = get_rubrics().ids()


class TestRenderRubric:
    @pytest.mark.parametrize("rubric_id", IDS)
    def test_every_dimension_is_listed_with_its_wording(self, rubric_id):
        rubric = get_rubric(rubric_id)
        text = render_rubric(rubric, "mid")
        for number, dimension in enumerate(rubric.dimensions, start=1):
            assert f"{number}. {dimension.key} ({dimension.label})" in text
            assert f"Measures: {dimension.definition}" in text
            assert f"Does not measure: {dimension.not_this}" in text
            for band, anchor in dimension.anchors:
                assert f"{band}: {anchor}" in text

    @pytest.mark.parametrize("rubric_id", IDS)
    def test_the_dimensions_come_in_the_rubrics_order(self, rubric_id):
        rubric = get_rubric(rubric_id)
        text = render_rubric(rubric)
        positions = [text.index(f". {key} (") for key in rubric.keys]
        assert positions == sorted(positions)

    @pytest.mark.parametrize("rubric_id", IDS)
    def test_the_bands_of_a_dimension_come_lowest_first(self, rubric_id):
        rubric = get_rubric(rubric_id)
        text = render_rubric(rubric)
        first = rubric.dimensions[0]
        positions = [
            text.index(f"   {band}: {first.anchors[i][1]}")
            for i, band in enumerate(BANDS)
        ]
        assert positions == sorted(positions)

    @pytest.mark.parametrize("rubric_id", IDS)
    def test_the_fairness_rules_are_all_there(self, rubric_id):
        rubric = get_rubric(rubric_id)
        text = render_rubric(rubric)
        assert "Fairness rules:" in text
        for note in rubric.fairness_notes:
            assert f"- {note}" in text

    @pytest.mark.parametrize("rubric_id", IDS)
    def test_the_weights_are_never_shown(self, rubric_id):
        rubric = get_rubric(rubric_id)
        text = render_rubric(rubric, "senior").lower()
        assert "weight" not in text
        for dimension in rubric.dimensions:
            assert f"{dimension.weight:.2f}" not in text
            assert f"{round(dimension.weight * 100)}%" not in text

    @pytest.mark.parametrize("rubric_id", IDS)
    def test_the_audience_is_stated(self, rubric_id):
        rubric = get_rubric(rubric_id)
        assert f"Rubric ({rubric.id}): {rubric.audience}" in render_rubric(rubric)

    @pytest.mark.parametrize("level_id", LEVEL_IDS)
    def test_the_level_line_names_the_level_and_gives_its_note(self, level_id):
        rubric = get_rubric("technical")
        text = render_rubric(rubric, level_id)
        label = get_registry().get_level(level_id).label  # type: ignore[union-attr]
        assert f"'{label}'" in text
        assert rubric.level_note(level_id) in text

    def test_only_the_chosen_levels_note_is_given(self):
        rubric = get_rubric("technical")
        text = render_rubric(rubric, "senior")
        for other in LEVEL_IDS:
            if other != "senior":
                assert rubric.level_note(other) not in text

    def test_the_level_line_says_the_anchors_are_for_a_mid_level_candidate(self):
        assert "typical mid-level candidate" in render_rubric(
            get_rubric("technical"), "lead"
        )

    @pytest.mark.parametrize("level", [None, "", "wizard"])
    def test_no_level_line_without_a_known_level(self, level):
        assert "Level:" not in render_rubric(get_rubric("technical"), level)

    def test_the_level_may_be_written_in_capitals(self):
        assert "Level:" in render_rubric(get_rubric("technical"), "  SENIOR ")

    def test_the_text_has_no_runs_of_blank_lines(self):
        assert "\n\n\n" not in render_rubric(get_rubric("case"), "mid")

    def test_the_same_input_gives_the_same_text(self):
        rubric = get_rubric("behavioral")
        assert render_rubric(rubric, "mid") == render_rubric(rubric, "mid")


class TestRenderJsonShape:
    @pytest.mark.parametrize("rubric_id", IDS)
    def test_it_is_valid_json_with_the_rubrics_keys_first(self, rubric_id):
        rubric = get_rubric(rubric_id)
        shape = json.loads(render_json_shape(rubric))
        assert list(shape) == [
            *rubric.keys,
            "strengths",
            "improvements",
            "summary",
        ]

    @pytest.mark.parametrize("rubric_id", IDS)
    def test_each_dimension_is_asked_for_as_a_number(self, rubric_id):
        shape = json.loads(render_json_shape(get_rubric(rubric_id)))
        for key in get_rubric(rubric_id).keys:
            assert shape[key] == 0

    def test_there_is_no_overall_score_in_the_reply(self):
        shape = json.loads(render_json_shape(get_rubric("technical")))
        assert not any("overall" in key for key in shape)

    def test_the_lists_are_asked_for_as_lists(self):
        shape = json.loads(render_json_shape(get_rubric("technical")))
        assert isinstance(shape["strengths"], list)
        assert isinstance(shape["improvements"], list)
        assert isinstance(shape["summary"], str)
