# Calibration golden set

**This set tells us whether the interview evaluator scores answers the way a careful person does:** when a person rates an answer on each dimension of the rubric, does the evaluator land close to that rating, and does it rank the answers in the same order?

Part of Phase 9, task 16. Related: `docs/architecture/universal-interviews.md` (Decision 16), `backend/evals/cases.py` (the case format), `backend/evals/agreement.py` (the ratings sheet and the numbers), `backend/evals/export_ratings.py` (the blank sheet), `backend/evals/run_calibration.py` (the runner), the fairness set (`../fairness/`, which asks a different question: whether the score moves for a reason that is not the answer) and Phase 10 task 16 (the annotation queue in LangSmith).

## Files

| File | What it is |
|---|---|
| `transcripts.v1.jsonl` | The 60 answers, one JSON object per line. Never edited once published. |
| `ratings.v1.csv` | The person's ratings. **Made by you** with `export_ratings` and filled in by hand (see "Rating the answers"). Kept on your computer and ignored by git (`.gitignore`), so it never reaches GitHub. |
| `transcripts.v1.baseline.json` | The numbers of the first reviewed run. Not added yet (see "Baseline and tolerance"). |
| `README.md` | This file. |

The answers and the ratings are kept apart on purpose. The published answers are never edited, and a rating can be redone (or a second set made) without touching them.

## A case

```json
{"id": "cal-001", "area": "calibration", "tags": ["technical", "calibration", "clear"], "split": "dev",
 "input": {"question": "...", "answer": "...", "role": "Backend Engineer",
           "interview_type": "technical", "level": "mid",
           "role_family": "software-engineering"},
 "expected": {"intended_quality": "weak"},
 "notes": "why this case exists", "source": "model-draft", "added": "2026-12-29"}
```

- `input` is one question and one answer, scored as a one-question interview with the settings the app uses for that type, level and role family (the same call as the fairness set). `spoken: true` marks an answer that came from speech to text. A `company` can be set; none is.
- `expected.intended_quality` is **not a score and not the truth**. It says what the answer was written to be (`weak`, `middling` or `strong`), so that the set covers the whole range in every family. The truth is the person's rating. The loader refuses a score here.
- Tags: `technical` or `non-technical` (the track of the role family), `calibration`, and `clear` (weak or strong) or `borderline` (middling). `messy` marks an answer written as speech to text.
- Each answer is about 250 to 960 characters (the loader allows 40 to 2000), so that one person can read and rate it in one go.

## The 60 answers

Five answers for each of the 12 role families, and for each family at least one weak, one middling and one strong. Weak answers are weak in realistic ways (vague, generic, wrong on a basic point, defensive, no example), not absurd. Strong answers are specific, honest about trade-offs and have a next step.

| Role family | Types used |
|---|---|
| software-engineering (`technical`) | technical, behavioral |
| data (`technical`) | technical, situational, behavioral |
| product | behavioral, case, panel, situational |
| design | phone-screen, technical, behavioral, case, situational |
| marketing | behavioral, technical, case, situational |
| sales | phone-screen, situational, behavioral, case |
| finance | campus-hr, technical, board, situational |
| hr | behavioral, campus-hr, situational, panel |
| operations | phone-screen, technical, situational, case, panel |
| support | campus-hr, phone-screen, situational, behavioral |
| healthcare | behavioral, situational, campus-hr, board |
| education | campus-hr, technical, board, situational, behavioral |

All 8 selectable interview types are present (technical 14, situational 14, behavioral 11, case 6, campus-hr 5, phone-screen 4, panel 3, board 3). Levels run from intern to lead. Quality: 18 weak, 24 middling, 18 strong. 10 answers are `technical`, 50 `non-technical`. 45 are `dev` and 15 are `test` (25%); the test split holds every quality and both kinds of role. Use **test** only to confirm a change, not while tuning.

## Rating the answers

You are the only rater. Rate **blind**: before the first run, never look at the evaluator's scores for these answers, and do not open `transcripts.v1.jsonl` (it holds `intended_quality`). The sheet is made so that you do not need it.

1. From `backend/`, write the blank sheet: `python -m evals.export_ratings`. It makes `evals/datasets/calibration/ratings.v1.csv`, one row for each answer and dimension (the 60 answers come to 283 rows), and refuses to overwrite a file that exists. The first row of each answer holds the setup, the question and the answer; every row says what its dimension measures and what it does not.
2. Read the rubric's score bands once for each interview type before you start (`backend/app/llm/rubrics/<type>.yaml`, the `anchors` of each dimension: 0-2, 3-4, 5-6, 7-8, 9-10). The evaluator is given the same words.
3. For each answer, give **every dimension** a score from 0 to 10 (a decimal point, one decimal is enough), judged on that dimension alone. Do not decide an overall impression first and then spread it over the dimensions: the overall is worked out for you, in code, the way the app works out the evaluator's (weighted mean of the dimensions).
4. Write `n/a` when **one question and one answer cannot show the dimension**, and not because it is hard to judge. Examples: `consistency` and `follow_ups` in a panel (they need more than one answer), a `phone-screen` question that does not ask about start date or pay (`logistics`), a `campus-hr` question that is not about the employer (`company_motivation`). A dimension marked `n/a` takes the weighted mean of the others, so it neither raises nor lowers the answer's overall. An answer where every dimension is `n/a` is refused.
5. Use `note` for anything worth keeping, for example "answer is correct but cuts off". Leave a score blank only for an answer you have not reached yet. Blank means **not rated yet**: an answer rated only in part is left out of a run and listed.
6. Save the file as CSV (UTF-8), in the same place and with the same name. Rate in two or three sittings, not one; the first answers set a standard you will drift from if you rate for hours.

The loader checks the sheet: scores are numbers from 0 to 10 or `n/a`; every row names an answer in the set and a dimension of that answer's rubric; no answer and dimension appears twice. A mistake is reported with its row number, as a spreadsheet shows it.

Optional, a week later: export a retest sheet for about 10 answers (`python -m evals.export_ratings --case cal-004 --case cal-017 ... --out retest.csv`), rate them again without looking at the first ratings, and compare. A person who disagrees with themselves by more than the evaluator disagrees with the person has set a limit on what this set can show. The comparison is `agreement.consistency()`; the printout is not built yet (open item).

## What is measured

For every rated answer the runner scores it with the real evaluator (and scores it a second time, to measure noise) and compares the evaluator's overall with the person's. A **gap** is the evaluator's overall minus the person's, so above zero means the evaluator scored higher.

| Metric | Meaning |
|---|---|
| mean error | The average size of the gap, ignoring its sign. |
| bias | The average gap with its sign. Far from zero: the evaluator is too generous or too harsh. |
| within | The share of answers where the gap is at most 1 point (the tolerance used for the `ok` flag in a saved run). |
| worst | The biggest gap. |
| pearson | How closely the two sets of scores move together (-1 to 1). |
| spearman | The same for the order of the answers. If the evaluator ranks answers as the person does but is a point too generous, this stays high and bias shows the offset. |
| human sd | How much the person's own scores vary. Correlations mean little when this is small. |
| noise | How far apart two scorings of the same answer are. A gap no bigger than the noise is the model disagreeing with itself. |

The report is given for all answers, each split, role family, interview type and tag, and also for each dimension (`technical:field_knowledge`: mean error and bias), so that a weak dimension is not hidden in a good overall. It names the 5 biggest gaps so that you can read each answer and decide: is the evaluator wrong, or is the rating?

## Baseline and tolerance

**There is no pass mark yet.** Following the golden-set method, the tolerance is agreed after the first reviewed run, from what the system does, and not guessed up front. Until then a run is a measurement, and the runner exits 0 whenever it could score. (Exit 1: bad dataset, ratings sheet or options. Exit 2: it could not run, for example no key, or some answers could not be scored.)

To set the baseline:

1. Rate all 60 answers (above).
2. Run the `dev` split and read the report and the biggest gaps. For every gap of 2 points or more, read the answer, your ratings and the evaluator's per-dimension scores (`--verbose`). If your rating was wrong, fix it in the sheet and say why in the changelog; if the evaluator was wrong, record it as a known weakness. Never change a rating only to improve a number.
3. Run the `test` split once, to see that the dev numbers hold.
4. Agree a tolerance with the team (for example "mean error no more than N points higher than the baseline, bias not outside plus or minus M"), save the run (`--save`), copy it here as `transcripts.v1.baseline.json`, and record the numbers and the tolerance in the changelog.

## Running it

It calls the real evaluator on your Groq key, so it is run by hand, never in CI. From `backend/`:

```bash
python -m evals.run_calibration --dry-run                  # which answers are rated, how many calls; no model used
python -m evals.run_calibration --split dev --save         # the dev answers; the run is saved
python -m evals.run_calibration --split dev --compare transcripts.v1.baseline.json
python -m evals.run_calibration --case cal-007 --verbose   # one answer, each dimension (person -> evaluator)
python -m evals.run_calibration --tag non-technical        # one slice
```

Options: `--split dev|test`, `--tag`, `--case`, `--version`, `--file` (another file of calibration cases), `--ratings` (another sheet), `--gap` (seconds between calls, default 3), `--no-control` (skip the noise run: 60 calls instead of 120), `--dry-run`, `--verbose`, `--save`, `--compare`. The full set is 120 calls and takes about 14 minutes; it sits well inside the free tier. The run stops after 3 unusable answers in a row (a rate limit, a bad key) and lists what was not run.

Only answers that are fully rated are run. Answers with no rating, or only some, are named at the top of the output and left out, so you can start with a part of the set.

## Reviewing the cases

All 60 answers are `model-draft`: a model wrote them, and nobody has checked them yet. Rating them is the review, and it is the part that matters. While you rate, note any answer that is unusable: it contains a real name or company, an answer that is not about its question, or two answers that are nearly the same. Record it as an open item and replace it in `v2`; do not edit `v1`. When the set has been read, give the cases in `v2` the source `reviewed-draft`.

The model that wrote the answers is a different one from the evaluator, but both are language models and a model's idea of a "weak" answer is cleaner than a real one. That is a limit on what this set can show (below).

## Privacy

Everything here is invented: the questions, the answers and the roles. No real candidate, resume, recording or company is used, and no name appears in any answer. The ratings sheet holds your scores and notes only. A saved run holds the evaluator's scores and summaries and goes to `data/eval/results/`, which is ignored by git.

## What this set does not cover

- **A whole interview.** One question and one answer is not an interview. Dimensions that need several answers (panel `consistency` and `follow_ups`, much of `composure` and `record`) are marked `n/a` or are only partly judgeable, so the set says little about how the evaluator scores them. The real interview is scored on the whole transcript.
- **One rater.** The ratings are one person's. They show where the evaluator differs from that person, not where it differs from "correct". A second rater would show how much people differ among themselves.
- **Real answers.** The answers are written, not recorded. Real answers are messier, longer and more varied; the voice set covers what speech to text does to them.
- **Other languages.** English only. A Hindi or mixed-language answer needs its own set.
- **Few answers.** Five a family: the numbers show a large problem, not a small one, and a family-level number is not reliable. Read per-family rows case by case.
- **Drift.** The evaluator's model changes when Groq retires models. Re-run and compare with the baseline after any change of model, prompt or rubric (the saved run records the model, the prompt and the rubric versions).

## Changelog

- **v1** (2026-12-29): 60 answers (12 families, 5 each; 18 weak, 24 middling, 18 strong), `model-draft`. No ratings and no baseline yet.