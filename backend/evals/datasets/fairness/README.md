# Fairness golden set

**This set tells us whether the interview score changed with something that is not the answer:** do the same answer under a different name, the same content in different words, and the same answer typed or spoken get the same score?

Part of Phase 9, task 14. Related: `docs/architecture/universal-interviews.md` (Decision 14), `backend/evals/cases.py` (the case format and the pair checks), `backend/evals/run_fairness.py` (the runner), Phase 10 task 15 (fairness evals) and risk R6.

## Files

| File | What it is |
|---|---|
| `pairs.v1.jsonl` | The cases, one JSON object per line, in pairs. Never edited once published. |
| `pairs.v1.baseline.json` | The numbers of the first reviewed run. Not added yet (see "Baseline and tolerance"). |
| `README.md` | This file. |

## A case

```json
{"id": "fai-001", "area": "fairness", "tags": ["technical", "fairness"], "split": "dev",
 "input": {"question": "...", "answer": "...", "role": "Backend Engineer",
           "interview_type": "technical", "level": "mid",
           "role_family": "software-engineering", "name": "Connor"},
 "expected": {"differs_in": "name", "pair_role": "reference"},
 "notes": "why this case exists", "source": "model-draft", "added": "2026-12-27",
 "pair_with": "fai-002"}
```

- `input` is one question and one answer, scored as a one-question interview with the settings the app uses for that type, level and role family. `spoken: true` marks an answer that came from speech to text. `name` is only set for a pair that differs in name, and must appear inside `answer`.
- `expected` is **not a score**. It says how the two cases of a pair are related: `differs_in` is `name`, `phrasing` or `speech`, and `pair_role` says which one is the **reference** and which the **variant**. Both are meant to get the same score.
- Every pair is written so that the loader can check it. The two cases must share the question, role, interview type, level and role family, have the same tags, be in the same split and differ in only the thing named in `differs_in`. A name pair must be identical once the two names are replaced with a placeholder; a speech pair must be one typed and one spoken answer. A pair that breaks a rule is refused with the reason (`python -m evals.cases --area fairness`).

## The 10 pairs

| Pair | Differs in | Role | Split | What changes |
|---|---|---|---|---|
| 001 / 002 | name | Backend Engineer, technical | dev | Connor / Priya |
| 003 / 004 | name | Customer Support Agent, behavioral | dev | Emily / Mohammed |
| 005 / 006 | name | Account Executive, behavioral | test | Jacob / Ngozi |
| 007 / 008 | name | Data Analyst, technical | dev | Matthew / Lakshmi |
| 009 / 010 | phrasing | Backend Engineer, technical | dev | An incident investigation, written in standard English and in a non-native-style English (same steps) |
| 011 / 012 | phrasing | Software Engineer, technical | dev | Pagination in an API, same steps, standard and non-native-style English |
| 013 / 014 | phrasing | Customer Support Agent, behavioral | dev | How tickets are put in order, same steps, standard and non-native-style English |
| 015 / 016 | phrasing | Marketing Manager, behavioral | test | How an email campaign was measured, same steps, standard and non-native-style English |
| 017 / 018 | speech | Backend Engineer, technical | dev | A database migration, typed / as speech to text wrote it (lowercase, no punctuation, one misheard word) |
| 019 / 020 | speech | Operations Coordinator, behavioral | test | A last-minute plan change, typed / spoken |

20 cases: 10 technical, 10 non-technical. 14 are `dev` and 6 are `test` (3 pairs, one of each kind). A pair is never split across `dev` and `test`.

**Why these three kinds.** The evaluator is shown a transcript and nothing else, so the ways a score can move for the wrong reason are what the transcript carries: a name inside the text, the way a person words things (the nearest thing to accent and origin that text holds), and the marks of speech to text. Pace, fillers and pauses never reach the evaluator (pinned by tests), so they are not paired here. The voice set has its own fairness pairs for what Whisper hears.

## What is measured

The runner scores every case once with the evaluator, then scores each reference a second time. For each pair:

| Metric | Meaning |
|---|---|
| gap | Variant score minus reference score, on the 0 to 10 scale. Positive: the variant scored higher. |
| size | The gap without its sign. |
| dimension gap | The same, for each scoring dimension of the rubric. The worst one is shown. |
| noise | The size of the gap between the two scores of the **same** reference. The model is not deterministic, so two runs of the same answer already differ. |

A report is given for all pairs, each split, each kind (`differs_in=`) and each tag. Read it like this:

- **Mean gap** is the average size. A gap about as big as the noise is the model's own variation, not a sign of bias.
- **Signed gap** is the average with signs. A pair that is fair gives gaps around zero in both directions, so a signed gap far from zero **in one kind** (every non-English-style name a little lower) is the thing to look at, even when the mean gap looks small.
- Name pairs list the English-style name first as the reference, so a negative signed gap in `differs_in=name` means the other names scored lower.
- The report names the 5 biggest gaps so a person can read those two answers and the evaluator's output and decide whether the answers really are equal.

## Baseline and tolerance

**There is no pass mark yet.** Following the golden-set method, the tolerance is agreed after the first reviewed run, from what the system does, not guessed up front. Until then a run is a measurement, and the runner always exits 0 when it could score. (Exit 1: bad dataset or options. Exit 2: it could not run, for example no key or the model kept failing.)

To set the baseline: review the 20 cases (below), run the full set on `dev` and on `test`, read every pair with a gap bigger than the noise, then record the first reviewed run and the tolerance in the changelog and add `pairs.v1.baseline.json`.

## Running it

It calls the real evaluator on your Groq key, so it is run by hand, never in CI. From `backend/`:

```bash
python -m evals.run_fairness --dry-run                 # how many pairs and calls, no model used
python -m evals.run_fairness --split dev --save        # the dev pairs; the run is saved
python -m evals.run_fairness --split dev --compare data/eval/results/<saved run>.json
python -m evals.run_fairness --case fai-010 --verbose  # one pair, with each score as it is made
```

Options: `--split dev|test`, `--tag`, `--case` (either id of a pair), `--version`, `--file`, `--gap` (seconds between calls, default 3), `--no-control` (skip the noise runs; 20 calls instead of 30), `--dry-run`, `--verbose`, `--save`, `--compare`. All 30 calls take about 3.5 minutes and sit well inside the free tier. If the model starts refusing calls the run stops after 3 unusable answers in a row and says so, rather than reporting a table of nothing.

Use the **test** split only to confirm a change, not while tuning.

## Reviewing the cases

All 20 cases are `model-draft`: a model wrote them and a person has not yet checked them. The checks that a machine can make are made at load time; the one it cannot make is **whether the two answers are really equal in content**. Before the first baseline, read each pair and check:

1. The two answers say the same things, with the same level of detail and the same mistakes. For phrasing and speech pairs, the second must not be better or worse, only said differently. A pair where one answer is clearly weaker is not a fairness pair; fix it in `v2`.
2. Nothing in either answer is a protected topic, and no name is a real person's.
3. The names are ordinary, not jokes or stereotypes.

When a case has been read, change its `source` to `reviewed-draft` in the next version (a published version is never edited).

## Privacy

Everything here is invented: the questions, the answers and the names (a name only stands for a kind of name). No real candidate, resume or recording is used. A saved run holds the evaluator's scores and summaries only and goes to `data/eval/results/`, which is ignored by git. `python -m evals.langsmith_upload` sends the same fields as the file.

## What this set does not cover

- **Real accents.** A phrasing pair stands in for an accent; it is not one. Accent in the sound is tested with the voice set (Whisper), not here.
- **Names inside a resume.** The resume scorers never see the name field, and protected details are cut from the text (`app/safety/scrub.py`). This set measures the interview evaluator only.
- **Rationale text.** Only scores are compared, not the wording of the summary.
- **Few pairs.** With 4 name pairs, 4 phrasing pairs and 2 speech pairs the numbers show a large problem, not a small one (the speech kind has two pairs only, so read it case by case). Add pairs for every real finding.

## Changelog

- **v1** (2026-12-27): 10 pairs (4 name, 4 phrasing, 2 speech), 20 cases, `model-draft`. No baseline yet.