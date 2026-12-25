"""Tests for the matching weights of the role-family registry (Phase 9, task 11, step 2).

The real `roles.yaml` is checked for the rules the loader enforces, and bad blocks are
built in memory and must be refused with a message that names the problem.
"""

import copy
import math

import pytest
import yaml

from app.registry import (
    DEFAULT_MATCHING_WEIGHTS,
    FALLBACK_FAMILY,
    MatchingWeights,
    RoleRegistryError,
    get_registry,
    list_families,
    load_registry,
    matching_weights,
)
from app.registry.roles import (
    DEFAULT_REGISTRY_PATH,
    MATCHING_SIGNALS,
    MAX_SIGNAL_WEIGHT,
    MIN_SIGNAL_WEIGHT,
    build_registry,
)

pytestmark = pytest.mark.unit

NON_TECHNICAL_SET = MatchingWeights(skills=0.45, experience=0.30, semantic=0.25)


@pytest.fixture(scope="module")
def raw() -> dict:
    return yaml.safe_load(DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def data(raw) -> dict:
    return copy.deepcopy(raw)


def family_entry(data: dict, family_id: str) -> dict:
    return next(f for f in data["families"] if f["id"] == family_id)


def with_block(data: dict, block, family_id: str = "sales") -> dict:
    family_entry(data, family_id)["matching_weights"] = block
    return data


GOOD = {"skills": 0.4, "experience": 0.3, "semantic": 0.3}


# ── the real file ────────────────────────────────────────────────────────────


class TestShippedWeights:
    def test_the_defaults_are_the_numbers_the_score_always_used(self):
        assert DEFAULT_MATCHING_WEIGHTS.as_dict() == {
            "skills": 0.50,
            "experience": 0.20,
            "semantic": 0.30,
        }

    def test_the_technical_families_use_the_defaults(self):
        technical = [f for f in list_families() if f.track == "technical"]
        assert {f.id for f in technical} == {"software-engineering", "data"}
        for family in technical:
            assert family.matching_weights is None
            assert matching_weights(family.id) == DEFAULT_MATCHING_WEIGHTS

    def test_every_non_technical_family_has_the_starting_set(self):
        non_technical = [f for f in list_families() if f.track == "non_technical"]
        assert len(non_technical) == 10
        for family in non_technical:
            assert family.matching_weights == NON_TECHNICAL_SET, family.id
            assert matching_weights(family.id) == NON_TECHNICAL_SET

    def test_the_fallback_family_uses_the_defaults(self):
        assert get_registry().get_family(FALLBACK_FAMILY).matching_weights is None
        assert matching_weights(FALLBACK_FAMILY) == DEFAULT_MATCHING_WEIGHTS

    def test_every_set_adds_up_to_one_and_is_inside_the_limits(self):
        for family in get_registry().list_families(False):
            weights = matching_weights(family.id).as_dict()
            assert math.isclose(sum(weights.values()), 1.0, abs_tol=1e-9), family.id
            assert all(
                MIN_SIGNAL_WEIGHT <= w <= MAX_SIGNAL_WEIGHT for w in weights.values()
            ), family.id

    def test_non_technical_families_count_experience_more_and_skills_less(self):
        assert NON_TECHNICAL_SET.experience > DEFAULT_MATCHING_WEIGHTS.experience
        assert NON_TECHNICAL_SET.skills < DEFAULT_MATCHING_WEIGHTS.skills

    def test_the_signals_are_the_three_the_agent_scores(self):
        assert MATCHING_SIGNALS == ("skills", "experience", "semantic")


# ── lookups ──────────────────────────────────────────────────────────────────


class TestLookup:
    @pytest.mark.parametrize("family_id", [None, "", "  ", "astronaut", "GENERAL"])
    def test_no_family_or_an_unknown_one_gives_the_defaults_and_never_raises(
        self, family_id
    ):
        assert matching_weights(family_id) == DEFAULT_MATCHING_WEIGHTS

    def test_the_call_without_an_argument_gives_the_defaults(self):
        assert matching_weights() == DEFAULT_MATCHING_WEIGHTS

    def test_case_and_spaces_are_forgiven_like_get_family(self):
        assert matching_weights(" Healthcare ") == NON_TECHNICAL_SET

    def test_the_function_and_the_registry_method_agree(self):
        registry = get_registry()
        for family in registry.list_families(False):
            assert matching_weights(family.id) == registry.matching_weights(family.id)

    def test_the_weights_object_cannot_be_changed(self):
        with pytest.raises(Exception):
            NON_TECHNICAL_SET.skills = 0.9  # type: ignore[misc]

    def test_as_dict_is_a_fresh_copy(self):
        first = NON_TECHNICAL_SET.as_dict()
        first["skills"] = 0.0
        assert NON_TECHNICAL_SET.as_dict()["skills"] == 0.45


# ── a family with its own block ──────────────────────────────────────────────


class TestOwnBlock:
    def test_a_good_block_is_read(self, data):
        registry = build_registry(with_block(data, GOOD))
        assert registry.matching_weights("sales") == MatchingWeights(0.4, 0.3, 0.3)

    def test_other_families_are_not_touched(self, data):
        registry = build_registry(with_block(data, GOOD))
        assert registry.matching_weights("healthcare") == NON_TECHNICAL_SET
        assert registry.matching_weights("data") == DEFAULT_MATCHING_WEIGHTS

    def test_a_block_that_adds_up_is_accepted(self, data):
        block = {"skills": 0.5, "experience": 0.25, "semantic": 0.25}
        assert build_registry(with_block(data, block)).matching_weights("sales").skills

    def test_a_tiny_rounding_error_in_the_sum_is_accepted(self, data):
        block = {"skills": 0.5, "experience": 0.2, "semantic": 0.3 + 1e-9}
        build_registry(with_block(data, block))

    def test_a_small_but_real_error_in_the_sum_is_refused(self, data):
        block = {"skills": 0.5, "experience": 0.2, "semantic": 0.3 + 1e-3}
        with pytest.raises(RoleRegistryError, match="must add up to 1"):
            build_registry(with_block(data, block))

    def test_an_empty_block_is_the_same_as_none(self, data):
        # `matching_weights:` with nothing after it is YAML null
        registry = build_registry(with_block(data, None))
        assert registry.matching_weights("sales") == DEFAULT_MATCHING_WEIGHTS

    def test_the_fallback_family_may_have_a_block_too(self, data):
        registry = build_registry(with_block(data, GOOD, FALLBACK_FAMILY))
        assert registry.matching_weights(FALLBACK_FAMILY) == MatchingWeights(
            0.4, 0.3, 0.3
        )


# ── bad blocks ───────────────────────────────────────────────────────────────


class TestBadBlocks:
    def refuse(self, data, block, fragment, family_id="sales"):
        with pytest.raises(RoleRegistryError) as caught:
            build_registry(with_block(data, block, family_id))
        message = str(caught.value)
        assert f"family '{family_id}'" in message
        assert fragment in message

    @pytest.mark.parametrize("block", ["0.5", [0.5, 0.3, 0.2], 5, True])
    def test_it_must_be_a_mapping(self, data, block):
        self.refuse(data, block, "'matching_weights' must be a mapping")

    @pytest.mark.parametrize("missing", MATCHING_SIGNALS)
    def test_all_three_signals_are_required(self, data, missing):
        block = {k: v for k, v in GOOD.items() if k != missing}
        self.refuse(data, block, f"matching_weights '{missing}' must be a number")

    def test_an_unknown_key_is_named(self, data):
        self.refuse(data, {**GOOD, "interview": 0.1}, "unknown key(s) interview")

    @pytest.mark.parametrize("value", ["0.4", None, [0.4], {"a": 1}, True, False])
    def test_a_weight_must_be_a_number_not_text_or_a_flag(self, data, value):
        self.refuse(
            data,
            {**GOOD, "skills": value},
            "matching_weights 'skills' must be a number",
        )

    @pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
    def test_a_weight_must_be_finite(self, data, value):
        self.refuse(data, {**GOOD, "skills": value}, "must be a finite number")

    @pytest.mark.parametrize("value", [0.0, 0.04, -0.1, 0.81, 1.0, 2])
    def test_a_weight_outside_the_limits_is_refused(self, data, value):
        self.refuse(data, {**GOOD, "experience": value}, "must be from 0.05 to 0.8")

    @pytest.mark.parametrize("value", [MIN_SIGNAL_WEIGHT, MAX_SIGNAL_WEIGHT])
    def test_the_limits_themselves_are_allowed(self, data, value):
        rest = (1 - value) / 2
        block = {"skills": value, "experience": rest, "semantic": rest}
        build_registry(with_block(data, block))

    @pytest.mark.parametrize(
        "block",
        [
            {"skills": 0.5, "experience": 0.3, "semantic": 0.3},  # 1.1
            {"skills": 0.4, "experience": 0.2, "semantic": 0.3},  # 0.9
            {"skills": 0.25, "experience": 0.25, "semantic": 0.25},  # 0.75
        ],
    )
    def test_the_weights_must_add_up_to_one(self, data, block):
        self.refuse(data, block, "matching_weights must add up to 1")

    def test_the_message_says_what_the_sum_was(self, data):
        self.refuse(
            data,
            {"skills": 0.5, "experience": 0.3, "semantic": 0.3},
            "(got 1.1)",
        )

    def test_a_bad_block_in_a_technical_family_is_refused_too(self, data):
        self.refuse(
            data, {**GOOD, "skills": 0.04}, "must be from", "software-engineering"
        )

    def test_the_file_on_disk_is_unchanged_by_these_tests(self):
        # the shipped file still loads, so no test above wrote to it
        assert load_registry().matching_weights("sales") == NON_TECHNICAL_SET
