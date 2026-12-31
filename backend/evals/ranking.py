"""Rank measures for the retrieval suite: recall@k, nDCG and the share of empty answers.

`evals/metrics.py` already scores a search with precision, hit and MRR (`score_retrieval`).
This file adds the measures the tracker names for Task 9 and that file lacks. It does not
change that file, so saved runs and `--compare` keep working.

What the cases can and cannot say:

- A returned result is relevant when it matches ANY keyword, source or domain of the case
  (`metrics.is_relevant`). The case does not list every relevant page, so the number of
  relevant results in the knowledge base is not known.
- So **recall@k is "a relevant result is among the first k"**: 1 or 0 for a case, and a
  share over many cases. Recall@5 for a default search is the hit rate.
- So **nDCG compares the order of what came back with the best order of the same results.**
  It does not punish a relevant page that was not returned at all (that is recall's job), and
  it is 1.0 when every returned result is relevant. Relevance is yes or no.
- A case that expects nothing has no recall, no nDCG and no false-empty answer: each of the
  three functions gives `None` for it. Whether it returned nothing is `score_retrieval(...).ok`.

Only the first `top_k` results of the case count, as in `score_retrieval`.
"""

import math
from collections.abc import Sequence

from evals.cases import RetrievalCase
from evals.metrics import Hit, is_relevant

DEFAULT_NDCG_K = 5


def _check_k(k: int) -> None:
    if isinstance(k, bool) or not isinstance(k, int) or k < 1:
        raise ValueError("k must be a whole number of at least 1")


def relevance(case: RetrievalCase, hits: Sequence[Hit], k: int) -> list[bool]:
    """Which of the first results are relevant: at most `k`, and at most the case's `top_k`."""
    _check_k(k)
    shown = list(hits)[: min(k, case.input.top_k)]
    return [is_relevant(hit, case.expected) for hit in shown]


def recall_at(case: RetrievalCase, hits: Sequence[Hit], k: int) -> float | None:
    """1.0 if a relevant result is among the first `k`, else 0.0. `None` if nothing is expected."""
    if case.expected.expect_empty:
        return None
    return 1.0 if any(relevance(case, hits, k)) else 0.0


def _gain_sum(count: int) -> float:
    """The discounted gain of `count` relevant results placed first."""
    return sum(1 / math.log2(rank + 1) for rank in range(1, count + 1))


def ndcg_at(
    case: RetrievalCase, hits: Sequence[Hit], k: int = DEFAULT_NDCG_K
) -> float | None:
    """The order of the first `k` results against the best order of the same results.

    Yes-or-no relevance, a gain of 1 divided by log2(rank + 1). 0.0 when nothing relevant
    came back. `None` if nothing is expected.
    """
    if case.expected.expect_empty:
        return None
    flags = relevance(case, hits, k)
    found = sum(flags)
    if not found:
        return 0.0
    dcg = sum(1 / math.log2(rank + 1) for rank, ok in enumerate(flags, start=1) if ok)
    return dcg / _gain_sum(found)


def false_empty(case: RetrievalCase, hits: Sequence[Hit]) -> bool | None:
    """True when the case expects results and nothing came back at all.

    A result that is not relevant is not an empty answer: it is a miss, and recall shows it.
    `None` if nothing is expected.
    """
    if case.expected.expect_empty:
        return None
    return len(hits) == 0
