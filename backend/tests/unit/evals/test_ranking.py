"""Tests for evals.ranking: recall@k, nDCG and the false-empty answer."""

import itertools
import math

import pytest

from evals import ranking
from evals.cases import load_dataset
from evals.metrics import Hit, score_retrieval
from evals.ranking import false_empty, ndcg_at, recall_at, relevance
from evals.run import fake_search
from tests.unit.evals._builders import retrieval_case

KEYWORD = "graphs"


def case_of(*, top_k: int = 5, **expected):
    return retrieval_case(
        "ret-001", expected=expected or {"relevant_keywords": [KEYWORD]}, top_k=top_k
    )


def hits_of(pattern: str) -> list[Hit]:
    """'RNR' is a relevant result, one that is not, and a relevant one."""
    return [Hit(title=KEYWORD if c == "R" else "cooking") for c in pattern]


EMPTY_CASE = retrieval_case("ret-002", expected={"expect_empty": True})

# ── relevance ────────────────────────────────────────────────


def test_the_flags_follow_the_results_in_order():
    assert relevance(case_of(), hits_of("RNR"), 5) == [True, False, True]


def test_only_the_first_k_results_count():
    assert relevance(case_of(), hits_of("NNR"), 2) == [False, False]


def test_the_cases_own_top_k_is_a_limit_too():
    assert relevance(case_of(top_k=2), hits_of("NNR"), 5) == [False, False]


def test_k_larger_than_the_results_gives_what_there_is():
    assert relevance(case_of(), hits_of("R"), 5) == [True]


def test_no_results_give_no_flags():
    assert relevance(case_of(), [], 3) == []


def test_a_source_or_a_domain_is_relevant_too():
    by_source = case_of(relevant_source_ids=["guide-7"])
    by_domain = case_of(relevant_domains=["backend"])
    assert relevance(by_source, [Hit(source_id="guide-7")], 1) == [True]
    assert relevance(by_domain, [Hit(domain="backend")], 1) == [True]


@pytest.mark.parametrize("k", [0, -1, 2.5, "3", None, True])
def test_a_k_that_is_not_a_whole_number_of_at_least_one_is_refused(k):
    with pytest.raises(ValueError, match="k must be a whole number of at least 1"):
        relevance(case_of(), hits_of("R"), k)


# ── recall@k ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    "pattern, k, expected",
    [
        ("RNN", 1, 1.0),
        ("NRN", 1, 0.0),
        ("NRN", 2, 1.0),
        ("NRN", 3, 1.0),
        ("NNR", 2, 0.0),
        ("NNR", 3, 1.0),
        ("NNN", 5, 0.0),
        ("", 5, 0.0),
    ],
)
def test_recall_is_one_when_a_relevant_result_is_among_the_first_k(
    pattern, k, expected
):
    assert recall_at(case_of(), hits_of(pattern), k) == expected


def test_recall_does_not_look_past_the_cases_top_k():
    assert recall_at(case_of(top_k=2), hits_of("NNR"), 5) == 0.0


def test_recall_is_none_for_a_case_that_expects_nothing():
    assert recall_at(EMPTY_CASE, hits_of("R"), 3) is None
    assert recall_at(EMPTY_CASE, [], 3) is None


def test_recall_refuses_a_bad_k():
    with pytest.raises(ValueError):
        recall_at(case_of(), hits_of("R"), 0)


# ── nDCG ─────────────────────────────────────────────────────


def test_a_perfect_order_is_one():
    assert ndcg_at(case_of(), hits_of("RRN")) == pytest.approx(1.0)


def test_every_result_relevant_is_one():
    assert ndcg_at(case_of(), hits_of("RRRRR")) == pytest.approx(1.0)


def test_a_relevant_result_at_rank_two_is_discounted():
    assert ndcg_at(case_of(), hits_of("NR")) == pytest.approx(1 / math.log2(3))


def test_a_relevant_result_at_rank_three_is_discounted_more():
    assert ndcg_at(case_of(), hits_of("NNR")) == pytest.approx(0.5)


def test_a_gap_between_two_relevant_results_costs_a_little():
    # DCG 1 + 1/log2(4) = 1.5; the best order of the same results gives 1 + 1/log2(3).
    assert ndcg_at(case_of(), hits_of("RNR")) == pytest.approx(0.9197207891481876)


def test_two_relevant_results_late_cost_more():
    expected = (1 / math.log2(3) + 1 / math.log2(4)) / (1 + 1 / math.log2(3))
    assert ndcg_at(case_of(), hits_of("NRR")) == pytest.approx(expected)


def test_nothing_relevant_is_zero():
    assert ndcg_at(case_of(), hits_of("NNN")) == 0.0


def test_no_results_is_zero():
    assert ndcg_at(case_of(), []) == 0.0


def test_only_the_first_k_results_are_ordered():
    assert ndcg_at(case_of(), hits_of("NR"), k=1) == 0.0
    assert ndcg_at(case_of(), hits_of("RN"), k=1) == pytest.approx(1.0)


def test_the_default_k_is_five():
    assert ranking.DEFAULT_NDCG_K == 5
    assert ndcg_at(case_of(), hits_of("NNNNNR")) == 0.0


def test_the_cases_top_k_limits_the_order_too():
    assert ndcg_at(case_of(top_k=2), hits_of("NNR")) == 0.0


def test_ndcg_is_none_for_a_case_that_expects_nothing():
    assert ndcg_at(EMPTY_CASE, hits_of("R")) is None


def test_ndcg_refuses_a_bad_k():
    with pytest.raises(ValueError):
        ndcg_at(case_of(), hits_of("R"), k=0)


def test_moving_a_relevant_result_up_never_lowers_ndcg():
    case = case_of()
    for pattern in map("".join, itertools.product("RN", repeat=5)):
        for index in range(1, 5):
            if pattern[index] == "R" and pattern[index - 1] == "N":
                better = list(pattern)
                better[index - 1], better[index] = "R", "N"
                assert (
                    ndcg_at(case, hits_of("".join(better)))
                    >= ndcg_at(case, hits_of(pattern)) - 1e-12
                )


def test_ndcg_stays_between_zero_and_one():
    case = case_of()
    for pattern in map("".join, itertools.product("RN", repeat=5)):
        assert 0.0 <= ndcg_at(case, hits_of(pattern)) <= 1.0 + 1e-12


# ── false-empty ──────────────────────────────────────────────


def test_no_results_for_a_case_that_expects_results_is_a_false_empty():
    assert false_empty(case_of(), []) is True


def test_results_that_are_all_irrelevant_are_a_miss_not_an_empty_answer():
    assert false_empty(case_of(), hits_of("NNN")) is False


def test_a_relevant_result_is_not_empty():
    assert false_empty(case_of(), hits_of("R")) is False


def test_false_empty_is_none_for_a_case_that_expects_nothing():
    assert false_empty(EMPTY_CASE, []) is None
    assert false_empty(EMPTY_CASE, hits_of("R")) is None


# ── the same as the measures that already exist ──────────────


def test_recall_at_the_cases_top_k_is_the_hit_of_score_retrieval():
    case = case_of()
    for pattern in map("".join, itertools.product("RN", repeat=5)):
        hits = hits_of(pattern)
        assert recall_at(case, hits, 5) == float(score_retrieval(case, hits).hit)


def test_recall_at_one_is_one_exactly_when_the_reciprocal_rank_is_one():
    case = case_of()
    for pattern in map("".join, itertools.product("RN", repeat=4)):
        hits = hits_of(pattern)
        assert (recall_at(case, hits, 1) == 1.0) == (
            score_retrieval(case, hits).reciprocal_rank == 1.0
        )


def test_the_fake_search_is_perfect_for_every_case_of_the_real_set():
    for case in load_dataset("retrieval"):
        hits = fake_search(case).hits
        if case.expected.expect_empty:
            assert recall_at(case, hits, 1) is None
            assert ndcg_at(case, hits) is None
            assert false_empty(case, hits) is None
        else:
            assert recall_at(case, hits, 1) == 1.0, case.id
            assert ndcg_at(case, hits) == pytest.approx(1.0), case.id
            assert false_empty(case, hits) is False, case.id
