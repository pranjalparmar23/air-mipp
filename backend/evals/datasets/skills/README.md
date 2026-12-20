# Skill mapping set

**This set tells us whether the skills taxonomy got worse:** do the phrases people write on a resume or in a job description still map to the right skill, and does the mapper still say "no match" when no skill fits?

Part of Phase 9, task 2, step 4. Related: `docs/architecture/universal-interviews.md` (Decision 2, "How a phrase is mapped"), `backend/app/skills/` (the code and data), `backend/evals/run_skills.py` (the runner).

## Files

| File | What it is |
|---|---|
| `mapping.v1.jsonl` | The cases, one JSON object per line. Never edited once published. |
| `mapping.v1.baseline.json` | The scores of the first run, kept to compare later runs with. |
| `README.md` | This file. |

## A case

```json
{"id": "skm-004", "family": "software-engineering", "track": "technical",
 "phrase": "Docker containers", "shape": "named",
 "accept": [{"label": "Docker", "src": "onet"}],
 "tags": ["clear"], "split": "dev", "source": "hand-written", "added": "2026-12-20"}
```

| Key | Meaning |
|---|---|
| `phrase` | What a person would write, passed to `Taxonomy.resolve()` as it is. |
| `family`, `track` | The role family (from `backend/app/registry`, or `general` for phrases every role writes) and its track. They must agree with the registry. |
| `shape` | `named`: a tool, language or product (Python, Figma). `concept`: a domain skill (budgeting, triage). `soft`: a skill every role has (teamwork). |
| `accept` | Every skill a careful person would accept, as `label` plus `src` (`esco` or `onet`). **Empty means no skill in the taxonomy fits, so the right answer is "no match".** |
| `tags` | Exactly one of `clear` / `borderline`, and `no-match` exactly when `accept` is empty. |
| `note` | Required (20+ characters) on a `borderline` case: why the accepted skill is only close. |
| `split` | `dev` or `test` (a quarter are `test`). Tune on `dev`, look at `test` only to confirm. |

The phrases are invented. They are common skill words, not copied from any resume or job post, and no person's data is in the set.

## What a run measures

Each case gets one verdict:

| Verdict | Meaning | Counts as |
|---|---|---|
| `hit` | It answered with an accepted skill. | pass |
| `abstain` | It gave no answer, and "no match" was right. | pass |
| `missed` | It gave no answer (or "ambiguous"), but a skill was accepted. | fail |
| `wrong` | It answered with a skill that is not accepted. | fail |
| `false_hit` | It answered, but "no match" was right. | fail |

The report shows, for all cases, each split, each role family, each track, each shape and each tag:

| Metric | Meaning |
|---|---|
| `recall` | hits / cases that have an accepted skill |
| `precision` | hits / every case it answered |
| `false_hit` | false hits / cases where "no match" is right |
| `coverage` | answered / all cases |
| `accuracy` | (hits + right "no match") / all cases |

`wrong` and `false_hit` are the costly failures: the interview would be built on a skill the person never had. `missed` is a gap: the phrase stays unmapped. So read **precision and false_hit first**, then recall.

## Running it

From `backend/`. It is offline and takes about a second.

```
python -m evals.run_skills                      # whole set
python -m evals.run_skills --split dev --verbose
python -m evals.run_skills --family finance     # one role family (or general)
python -m evals.run_skills --no-aliases         # what the labels alone can do
python -m evals.run_skills --save               # write data/eval/results/skills_v1_<time>.json
python -m evals.run_skills --compare mapping.v1.baseline.json
python -m evals.run_skills --check              # only check the file
```

Every case that does not pass is listed with what it got and what was wanted. For each one decide: **is the label wrong, or is the mapper wrong?** Fix a wrong label in the next version and say why in the changelog. Never change a label to turn a run green.

`--check` verifies the file: ids are unique, every family and track match the registry, no phrase repeats, and every accepted skill exists in the extract (so an extract rebuild that drops a skill is caught here).

## Baseline

`mapping.v1.baseline.json` is the run of 2026-12-20 on ESCO 1.2.1, O*NET 31.1 and 63 aliases. After a change to the extract, the aliases or the text rules, run with `--compare mapping.v1.baseline.json`. No tolerance is agreed yet. The team agrees one from what the mapper actually does; see the numbers in `docs/architecture/universal-interviews.md`.

## Limits of this set

- 156 phrases is a small sample. A single family has 12, so a family number moves by 0.08 with one case. Read the overall and track numbers first, a family number only as a hint.
- The labels were chosen by hand from the taxonomy's own concept list, before the mapper was run on these phrases. The aliases file was written earlier, by the same author, and was not tuned to this set. It is still not an independent test of the aliases.
- English only. Exact matching only (no fuzzy or semantic step), so it measures that rule and nothing else. If a fuzzy step is added later (open item P9-7), this set is how to see what it adds and what it breaks.

## Changelog

- **v1 (2026-12-20):** 156 phrases, 12 for each of the 12 role families plus 12 general. 34 are "no match" cases.
  - Seven labels were corrected **before** v1 was frozen. The first run showed an answer I had not accepted, and in each case the concept really existed: my first hand search did not handle word endings and missed it. The corrections come from the taxonomy and the meaning of the phrase. The first run had 57 hits, 8 wrong, 1 false hit, 55 missed and 35 right "no match" answers. Six corrections turned a wrong or false answer into a hit. One (`skm-120`) turned a right "no match" into a miss, so it lowered the score. Every other miss was left as it was.
    - `skm-045` usability testing: added `usability engineering` (esco).
    - `skm-049` SEO: added `search engine optimisation` (esco).
    - `skm-074` budgeting: added `manage budgets` (esco).
    - `skm-124` electronic health records: added `Electronic health record EHR software` (onet).
    - `skm-061` lead generation: was "no match", now accepts `prospect new customers` (esco), borderline.
    - `skm-148` problem solving: added `create solutions to problems` (esco), borderline.
    - `skm-120` escalation management: was "no match", now accepts `perform escalation procedure` (esco), borderline.
  - Three answers stayed wrong because the matched label really is a looser concept: `skm-013` data analysis gives `statistics`, `skm-028` agile gives `ICT project management methodologies`, `skm-139` tutoring gives `instruct others`. They are the known weakness P9-10.