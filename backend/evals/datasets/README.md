# Retrieval golden set

**This set tells us whether search got worse:** does it still find the right pages in `interview_knowledge` and `learning_knowledge`, and does it still return nothing when nothing fits?

Part of Phase 7, task 13, and Phase 10, tasks 4 and 9. Related: `docs/architecture/knowledge-layer.md`, `docs/architecture/evaluation.md` (Decisions 4 and 9), `backend/evals/cases.py` (the case format), `backend/evals/metrics.py` and `backend/evals/ranking.py` (the scoring), `backend/evals/run.py` (the suite for the harness).

## Files

| File | What it is |
|---|---|
| `retrieval.v1.jsonl` | The cases, one JSON object per line. Never edited once published. |
| `retrieval.v1.baseline.json` | The scores of the first reviewed run. Not added yet: the labels are still unchecked drafts (see below). |
| `README.md` | This file. |

## A case

```json
{"id": "ret-001", "area": "retrieval", "tags": ["technical", "clear", "interview", "fairness"],
 "split": "dev",
 "input": {"query": "how to solve dynamic programming problems in a coding interview",
           "collection": "interview_knowledge"},
 "expected": {"relevant_keywords": ["dynamic programming"]},
 "notes": "why this case exists", "source": "model-draft", "added": "2026-11-23",
 "pair_with": "ret-010"}
```

- `input` is what is sent to `RAGRetriever.search()`: the query, the collection, and optional `role_family`, `level`, `domain` and `top_k` (default 5).
- `expected` says what a relevant result looks like. It never names a chunk id, because chunk ids change when the knowledge base is rebuilt.
  - A returned chunk is **relevant** if its title or text contains one of `relevant_keywords` (any letter case), or its `source_id` is in `relevant_source_ids`, or its `domain` is in `relevant_domains`.
  - `expect_empty: true` means nothing should come back (an off-topic or empty query).
- `pair_with` links a fairness pair: two cases that differ only in wording or letter case. They must be in the same split.
- Cases use invented or self-written queries only. No real people, no text copied from a site.

## What is measured

| Metric | Meaning |
|---|---|
| precision | Relevant chunks returned divided by chunks returned. Measured over what came back, not over 5, because the cutoff (0.40) is meant to return fewer chunks when little matches. Returning nothing for a case that expects results scores 0. |
| hit rate | The share of cases where at least one returned chunk is relevant. |
| MRR | The mean of 1 / (rank of the first relevant chunk), 0 when there is none. |
| empty correct | For `expect_empty` cases: how many returned nothing. Not part of precision or MRR. |
| recall@k | 1 if a relevant chunk is among the first k, else 0, averaged over the cases that expect results. `hit rate` is recall at the case's `top_k`. Not "found divided by all relevant", because a case does not list every relevant page. |
| nDCG@5 | The order of the returned chunks against the best order of the same chunks, with yes-or-no relevance. It does not count a relevant page that was not returned. |
| empty-retrieval rate | The share of cases that expect results where nothing at all came back. Irrelevant chunks are a miss, not an empty answer. |

`recall@3`, `nDCG@5` and the empty-retrieval rate are reported by `python -m evals.run --suite retrieval` (the names in its report are `recall_at_3`, `ndcg` and `false_empty`), not by `run_retrieval`. `docs/architecture/evaluation.md`, Decision 9, has the definitions and their limits.

Every report is given for all cases, each split and each tag, so a weak slice (non-technical roles, say) cannot hide in the overall number.

## Splits

Each case is `dev` or `test` (about a quarter are `test`). **Tune on `dev`.** Look at `test` only to confirm a change, so it stays a fair check. The split is written in the file and never changes.

## Checking the cases

From `backend/`:

```
python -m evals.cases --area retrieval
python -m evals.cases --area retrieval --require-reviewed
```

The second command fails while any case is still a `model-draft`. A case written by Claude does not count until a person has checked its expected values. When you have, change its `source` to `reviewed-draft`. This is allowed only **before** the version is frozen.

## Running it

This runs against the real ChromaDB and the real embedding model (nothing is faked). It is not part of `pytest tests/unit`.

From `backend/`:

```
python -m evals.run_retrieval                     # all cases
python -m evals.run_retrieval --split dev         # the cases to tune on
python -m evals.run_retrieval --split test        # only to confirm a change
python -m evals.run_retrieval --tag non-technical # one slice
python -m evals.run_retrieval --save              # also write the scores to a file
python -m evals.run_retrieval --compare retrieval.v1.baseline.json
```

The same set through the harness, with the rank measures (`hit`, `precision`, `mrr`, `ndcg`, `recall_at_3`, `false_empty`) by split and tag:

```
python -m evals.run --suite retrieval --size offline          # needs ChromaDB
python -m evals.run --suite retrieval --size offline --fake   # no ChromaDB; checks the wiring only
```

Needs the knowledge collections to be filled first (`python -m app.ingest.run --source ...`).

## Baseline and tolerance

| | Value |
|---|---|
| First run | `retrieval_v1_20261124T112652Z.json` in `data/eval/results/` (not copied to `retrieval.v1.baseline.json`, because the labels are unchecked) |
| Date | 2026-11-24 |
| Settings | top_k 5, cutoff 0.40, MMR 0.7, 2 chunks per page |
| Knowledge base at the time | `interview_knowledge` 829 chunks, `learning_knowledge` 127 chunks |
| precision / hit rate / MRR (all) | 0.77 / 0.97 / 0.95 (dev 0.81 / 0.96 / 0.93, test 0.66 / 1.00 / 1.00) |
| "Expect nothing" cases correct | 6 of 6 |
| Agreed tolerance | not agreed yet (a drop of more than 0.05 on any metric was suggested) |

The run before the cutoff change (0.30) is `retrieval_v1_20261124T110732Z.json`: precision 0.62, hit rate 0.97, MRR 0.95, 5 of 6 empty cases correct. Compare with `python -m evals.run_retrieval --compare retrieval_v1_20261124T112652Z.json`.

Steps (from the golden-set rules):

1. Run the whole set on the current system. That is the baseline.
2. Read every case that disagrees with its expectation. For each one decide: is the **label wrong** or is the **system wrong**? Fix the label (and write it in the changelog), or leave it and record it under known weaknesses.
3. Run `--require-reviewed`, then freeze `v1` and save the baseline file next to it.
4. Agree a tolerance with the team, for example "no metric drops more than N points against the baseline". The number comes from what the system actually does. It is not set before the first run.

## Known weaknesses

- `ret-032` and `ret-033` (sales, customer support): the learning links have no content for these yet, so they expect nothing. At the old 0.30 cutoff `ret-032` returned a Developer Relations roadmap. At 0.40 both return nothing. When Phase 9 adds non-technical sources, revise these in a new version.
- `ret-034` (the query `k8s`) fails: the embedding model does not link the abbreviation to Kubernetes, so the route is `general_knowledge` with `weak_match`. The label stays. An alias list would fix it. It was the only case that failed `hit` in the run of 2026-12-31 (36 of 37), and it is the one empty answer where results were expected (the empty-retrieval rate).
- No `regression` cases yet. Every bug we really hit becomes a case, with the tag `regression`.

## Rules for changing this set

- Never edit a published version. A change is a new file `retrieval.v2.jsonl` with a line in the changelog below.
- Never change an expected value just to turn a run green. If a label was wrong, write why in the changelog.
- Ids are never reused.
- Cases that no longer test anything real (a source was retired, a rule changed) are removed or revised in a new version, and the changelog says so.
- Add a case for every bug and every surprising failure.
- Re-run after any change to retrieval settings (cutoff, MMR, results per page), the embedding model, the chunking, or the sources, and compare with the baseline.

## Where it goes next

- Phase 10 decides the final place for evaluation data and uploads these cases to a LangSmith dataset. The mapping is `input` to inputs, `expected` to reference outputs, `tags` and `source` to metadata. These files stay the source of truth.
- The Phase 2 set (`data/eval/retrieval_eval.json`) and its runner targeted the old five collections. Task 15 removed both and deleted those collections (2026-11-24), after this set had been run. This set replaces it. The old files are in git history.

## Changelog

| Version | Date | Change |
|---|---|---|
| v1 | 2026-11-23 | First set: 37 cases (28 dev, 9 test). All `model-draft`; to be checked by a person before the baseline is frozen. |
| v1 | 2026-11-24 | First run recorded (see above). No case or label changed. The retrieval cutoff in the app changed from 0.30 to 0.40 after a `dev` sweep and one `test` confirmation. |
| v1 | 2026-12-31 | No case or label changed. Run through the harness (`python -m evals.run`): 36 of 37 cases had a relevant result, and `ret-034` is the one that did not (known weakness above). `run_retrieval --split dev` gave the dev numbers of 2026-11-24 again (precision 0.81, hit rate 0.96, MRR 0.93, 5 of 5 empty cases correct). The rank measures (recall@3, nDCG, empty-retrieval rate) were added to the harness; no baseline of them is recorded yet. |