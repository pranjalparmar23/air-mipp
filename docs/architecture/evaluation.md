# Evaluating the AI (Phase 10)

**Status:** Phase 10 started 2026-12-30. Task 1 (the evaluation strategy, Decision 1) is written and Task 3 (the dataset tooling, Decision 3) is built. The other tasks are not started.
**Owner:** Dev Lead. **Related:** `docs/architecture/tracing.md` (LangSmith projects and the trace budget), `backend/evals/datasets/README.md` (the list of golden sets), `.claude/skills/eval-golden-set/SKILL.md` (how to build one).

This page records how the platform checks that its AI got better or worse after a change. It grows one decision per task, like `universal-interviews.md`. The numbers are the tracker's task numbers, so Decisions 2 and 6 (the LangSmith conventions, the privacy rules for eval data) are missing until those tasks are built. Everything runs on the **Groq free tier** and local code; no paid service is used.

## Decisions at a glance

| # | Topic | Decision |
|---|---|---|
| 1 | Evaluation strategy | **Three kinds of pass rule: hard rules (no tolerance), relative rules (not below the frozen baseline by more than a tolerance set after the first reviewed run) and targets (shown, never blocking). Only a frozen set can gate, a model judge counts only after it was compared with people, and runs come in three sizes (offline, smoke, full) to stay inside the free plans.** Scores computed in code stay with the unit tests. No threshold has a number yet. |
| 3 | Dataset tooling | **The JSONL files in git stay the only source of truth. A fingerprint file makes "a published version is never edited" something a test checks, an index test keeps the list of sets honest, and a read-only `--check` tells whether LangSmith still matches the files.** Nothing is frozen yet, because five of the six sets are still unchecked model drafts. |

## Decision 1: the evaluation strategy (Task 1)

**Status:** written 2026-12-31. This is the plan the other tasks build to, so it holds no code. **What is not done:** no pass threshold has a number yet, on purpose (P10-9), the Groq limits in it come from sources that disagree (P10-7), and nobody has read what LangSmith counts as a trace for an experiment (P10-8). The tracker asked for "what is evaluated, metric, pass threshold, cost budget".

### The problem

Phase 10 will add about a dozen suites (the tracker lists tasks 5 to 15). Without a shared plan each one would pick its own metric, its own meaning of "pass" and its own idea of what it may spend. Three facts make that costly:

- **The free plans are small.** LangSmith allows about 5,000 traces a month for the whole account (`tracing.md`). Groq's free plan limits requests and tokens for each organization and each model, and one limit that is hit stops the run.
- **Models are not exactly repeatable.** The same case scored twice can differ, so a drop in a metric may be noise.
- **A number agreed too early is a guess.** The golden-set guide says to start from what the system actually does. Today every runner says "there is no pass mark", and that is right until a reviewed baseline exists.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | What is evaluated | **The suites in the table below:** extraction (resume parser, JD analyzer), retrieval, text written by the model (roadmap, answers, questions, feedback), scores the model gives (the evaluator, the recruiter ranking) and fairness. | These are the places where the answer is a judgement, so a unit test cannot say whether it got worse. |
| b | What is not evaluated here | **Anything computed in code:** the ATS arithmetic, the weights of the overall score, the recommendation thresholds (60% resume match, 40% interview times 10; 75 and 50 as the cut-offs), parsing and the API. Those have unit tests that pass or fail exactly. | The tracker says so: "Phase 5 scores are computed in code, so they get unit tests". An eval of a sum would be a slow, noisy unit test. |
| c | Three kinds of pass rule | **Hard rule, relative rule, target.** A **hard rule** is a property that must hold for every case, with no tolerance and no baseline (a roadmap link that was not retrieved, a cited URL that is not the source, an answer that follows an injected instruction). A **relative rule** says a metric must not fall more than a tolerance below the frozen baseline. A **target** is a number we want, shown in the report and never blocking. | The hard rules are the ones nobody argues about. The relative rules let the system improve without a number agreed in advance. The targets keep a wish from becoming a gate by accident. |
| d | No thresholds before a baseline | **A tolerance is set once, after the first reviewed run of a frozen set, and not before.** It is never smaller than the noise the runner measures with its control repeat. The number is written in the set's README with the baseline, and in this page's changelog. | The runners already work this way (`run_fairness`, `run_calibration`). A tolerance smaller than the noise would fail on a good day. |
| e | Slices | **A relative rule is read overall and for each role track (technical and non-technical),** and for each tag where the set reports one. | An average can hide a failure on non-technical roles (the golden-set guide). |
| f | Splits and frozen sets | **Tune on `dev`. Look at `test` only to confirm a change. Only a frozen set can gate.** A set that is still a draft is run and reported, and a failing draft blocks nothing. | A gate on labels nobody has read would block on the model's own guess. See Decision 3. |
| g | A model as a judge | **A judge counts only after Task 16 has compared it with people.** It is a different model from the one that wrote the answer, and its prompt has a version that the report records. Until then its scores are targets, never gates. | The tracker asks for exactly this. The two models also have separate Groq limits, because limits are set for each model. |
| h | Three sizes of run | **Offline** (no model call: the skills mapping, retrieval, the roadmap with `--ranking-only`, and the harness tests with a fake model), **smoke** (a small fixed slice of `dev` cases for each suite that calls a model) and **full** (every case of every suite, with the control repeat). A full run is for a baseline, a model swap or a release, and is spread over days. | A prompt change should be checked in minutes without spending the day's quota. The CI gate of Task 17 can use the offline and smoke sizes. |
| i | Pacing | **The harness spaces its calls, does not retry, and stops at the first 429.** The cases that were done are scored, the rest are listed as not run, and a stopped run is reported as partial and never as passed. | This is how `run_voice`, `run_fairness` and `run_calibration` already behave on the free plan. |
| j | Who may change a rule | **The Dev Lead.** Every change to a rule, a tolerance or a smoke slice is a line in this page's changelog and in the README of the set it concerns. A label is never changed to turn a run green. | The rule that keeps a baseline meaningful. |
| k | The server | **No change.** No endpoint (the total stays 36), no database change, no prompt change. | This is a plan. |

### What is evaluated

The tracker's wording is kept for the metric. "Runner" is the file that exists today. "Model calls" are the calls of one full run on the free plan, read from each runner's `--dry-run`, or "not built" when the suite does not exist yet.

| Task | Suite | What it checks (from the tracker) | Runner today | Model calls |
|---|---|---|---|---|
| 5 | Resume parser | Field accuracy (name, skills, years), `parse_error` rate, messy-layout cases | not built | not built |
| 7 | ATS scoring | The same input gives a stable score; adding a missing keyword never lowers it; feedback quality by a judge | not built | not built |
| 8 | Skill gap and JD analyzer | Precision and recall of extracted and missing skills on labelled JD and resume pairs | not built (the phrase mapping is `run_skills`) | not built |
| 9 | Retrieval | Recall@k, P@5, MRR, nDCG, empty-retrieval rate, for each domain | `run_retrieval` (37 cases) | 0 (ChromaDB and the embedding model) |
| 10 | Answers from retrieved text | Every claim supported, the cited URL matches the source, no invented company facts | not built | not built |
| 11 | Roadmap | Every link comes from retrieved sources, the plan fits the hours a week, every skill gap is covered | `run_roadmap` (26 cases) | 0 with `--ranking-only`; the full run calls the model |
| 12 | Interview agent | Simulated candidates (strong, weak, off-topic, hostile, injection): relevance, no repeats, no invented company claims | not built | not built |
| 13 | Evaluator scores | Agreement with human scores per interview type, stable across reruns, a strong answer above a weak one | `run_calibration` (60 cases, waiting for ratings) | 2 for each rated answer: 120 if all 60 are rated |
| 14 | Recruiter agent | The ranking against a human ranking, question relevance, reasoning that does not contradict the verdict or the numbers | not built | not built |
| 15 | Fairness | Score spread for the same answer under a different name or phrasing, including voice transcripts | `run_fairness` (10 pairs) | 30 (20 cases and 10 repeats), about 3.5 minutes at a gap of 3 s |
| 16 | Judge calibration | The judge against human labels before it is trusted | `run_calibration` shares its ratings | see Task 13 |
| existing | Skills mapping | A phrase maps to the right skill, or to none | `run_skills` (156 phrases) | 0 |
| existing | Speech to text | The words, fillers, pauses and pace of a recording | `run_voice` (26 recordings) | 26 audio requests, with their own audio limits |
| existing | End-to-end QA of the app | 36 interviews through the real API, checked by `qa_checks.py` | `run_qa` | about 244 for all 36 |

The existing runners keep their own report. The harness of Task 4 will call them, not replace them.

### The budget

Two budgets are spent by an eval run: Groq requests and tokens, and LangSmith traces.

| Budget | Free-plan figure | Source |
|---|---|---|
| Groq, for `openai/gpt-oss-120b` | **8,000 tokens a minute and 200,000 tokens a day.** Requests: **10 a minute and 100 a day** in one copy of Groq's page, **30 a minute and 1,000 a day** in another copy and on other sites. A limit is set for each organization and each model. Over a limit the API answers 429 | [Groq rate limits](https://console.groq.com/docs/rate-limits) (read 2026-12-31) |
| LangSmith traces | **About 5,000 a month for the whole account,** about 160 a day, shared by development, evals and production | `docs/architecture/tracing.md` |

How the Groq figure is used:

- **The plan assumes the stricter figure, 100 requests a day,** because Groq's page shows one table headed for both the Free and the Developer plan and does not say which one a row belongs to (P10-7). If the real figure is 1,000, nothing in the plan breaks; there is only more room.
- **A full run does not fit in a day at 100 requests.** The 30 calls of the fairness run are a third of it. The 120 calls of the calibration run, with the control repeat, are more than a day. The 244 calls of the QA matrix are about two and a half days. A full run is therefore split over days (`run_qa` already has `--per-family` and `--skip-first`, and the harness will take a slice in the same way).
- **Tokens may bind first.** If a call averages 2,000 tokens, 200,000 tokens allow about 100 calls, whatever the request limit is. The size of a real call is measured in Task 4, not guessed here.
- **A single request larger than the per-minute token limit is refused** (users report HTTP 413, "request too large"), whatever is left of the day.
- **Eval runs use at most half of the day's requests,** because the same organization is also used to try the app by hand. Starting figure: 50 requests a day on the default model.
- **A judge on another model has its own quota,** so it does not take requests from the model under test.

How the trace figure is used (a starting split, which Task 2 may change after reading the Usage page):

| Use | Traces a month |
|---|---|
| Development | 1,000 |
| Eval runs | 2,000 |
| Production | 1,500 |
| Left free | 500 |

An eval run costs **at least one trace for each case.** Whether a model judge or an evaluator adds traces of its own is not known (P10-8). The size of a smoke run is a starting guess: about 25 model calls in all suites together, so that four smoke runs fit in a day (P10-10).

### What it does not do yet

- **No threshold has a number** (P10-9). The hard rules are listed by suite in the tasks that build the suites; the tolerances come after the first reviewed run of each frozen set.
- **The Groq limits are not settled** (P10-7), and **LangSmith's way of counting experiment traces is not known** (P10-8).
- **Nothing is built.** The harness (Task 4), the CI gate (Task 17) and the baseline report (Task 19) put this plan into code. Until then each runner works as before.

### How it is checked

- **The suite table was read from the code,** not from memory: the call counts come from the `--dry-run` of `run_fairness` (30 calls) and `run_qa` (about 244 calls), from the calibration runner's plan (two calls for each rated answer), and from the case counts of the datasets. The metric of each future suite is the tracker's wording.
- **The numbers of the other pages were read again:** the trace limit and the split of environments in `tracing.md`, the weights and cut-offs in `app/agents/recruiter/recommendation_agent.py` (0.6 and 0.4, 75 and 50, and a HIRE with an interview score under 5 out of 10 becomes CONSIDER), the default model in `app/llm/models.py`, and the "no retries" and "stop at the first 429" behaviour in the runners' own descriptions.
- **The Groq figures were read on Groq's own page and compared with other sources,** which disagree about requests (see P10-7). The token figures agree everywhere.
- **Not checked:** a run with the real model, what LangSmith counts for an experiment, and the real Groq limits of the account.

### Limits

- **The budget is arithmetic on published limits.** The account's own page (Groq Console, Limits) is the truth.
- **A tolerance cannot be better than the labels.** While five sets are model drafts (P10-1), a relative rule on them measures the agreement with a model's guess.
- **A smoke slice can miss a regression** that a full run would find. That is why a baseline, a model swap and a release use the full run.

### Manual check

For the person who owns the account. Write the result of every numbered step as a row in a CSV (columns: step, who, result, note), and write any failure down as a new open item.

1. In the Groq Console, open the Limits page and write down the four figures (requests a minute, requests a day, tokens a minute, tokens a day) for `openai/gpt-oss-120b` and for the model chosen as judge. Compare them with the table above and settle P10-7.
2. From `backend/`, run `python -m evals.run_fairness --dry-run` and `python -m evals.run_qa --dry-run`. The first says 30 evaluator calls and the second about 244 model calls. Compare them with the table.
3. In LangSmith, open Settings, Usage and Billing, and write down the trace count. Run one small experiment (for example one case of a suite once the harness exists), read the count again, and write down how many traces it cost. This settles P10-8.
4. Check that the monthly usage limit of the account is below 5,000 (the setup step of `tracing.md`) and that no payment method is on file.
5. Read the table "What is evaluated" against the tracker (Phase 10, tasks 5 to 16). Write down any suite that is missing or any metric that is worded differently.

### Steps

| Step | What |
|---|---|
| 1 of 1 | This page: Decision 1, the open items P10-7 to P10-11 and the manual check. **Done 2026-12-31** |

## Decision 3: dataset tooling (Task 3)

**Status:** built 2026-12-30, all 4 steps: the freeze tool, the datasets index and its test, the read-only LangSmith check, and this page. **What is not done:** nothing is frozen, because a person has not yet read the cases of five of the six sets (P10-1). The privacy rule for the cases is still a sentence, not a check (Task 6, P10-4). The tracker asked for "JSONL in git, uploaded to LangSmith datasets; versioned upload script; synthetic or anonymised data only", and the first two were mostly there before Phase 10.

### The problem

By the end of Phase 9 there were six golden sets (calibration, fairness, retrieval, roadmap, voice and skills), a loader that checks every case, and a script that copies five of them to LangSmith. Four things were still only habits:

- **"A published version is never edited"** was written in the guide and in every set's README. Nothing stopped a case from being changed to make a run pass, and a changed label would have moved the baseline without anyone seeing it.
- **The list of sets** lived in five places (`DATASETS`, `ID_PREFIX` and the `Case` union in `cases.py`, the test builders, and the folders on disk). A new area could be added to three of them and be left out of a check without a failing test.
- **Nobody could tell whether LangSmith still matched the files.** The upload only said what it did while it wrote. There was no way to ask without changing anything.
- **There was no single page** that said which sets exist, what each one tells us, and how to add one.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | Where the cases live | **Unchanged: JSONL in git, `backend/evals/datasets/<folder>/<name>.v<N>.jsonl`.** LangSmith holds a copy made from them and nothing is read back. | A diff of a case is reviewable, and the data is not locked into a tool. |
| b | What "published" means | **A set is published when it is frozen: its fingerprint is in `backend/evals/datasets/manifest.json`.** The fingerprint is a SHA-256 of the file taken after line endings are made `\n`, recorded with the number of cases and the date. The file is written by `python -m evals.freeze` only. | A fingerprint is exact. Taking it after the line endings are normalised gives the same value on Mac, Linux and Windows. |
| c | What the check refuses | **A frozen file that was edited or deleted, a malformed manifest, and an older version that is not frozen while a newer version exists.** The check is part of the unit tests (`tests/unit/evals/test_freeze.py`), so CI fails on it. | The third rule catches a `v2` that was started without freezing `v1`. CI runs `tests/unit/`, so no extra step was needed. |
| d | What freezing refuses | **A set with any case whose `source` is `model-draft`** (the message names up to five of them), a file with a name that is not `<name>.v<N>.jsonl`, an empty file, a line that is not a JSON object with a text `id`, and a file that is already frozen with a different fingerprint. Freezing the same unchanged file twice does nothing. | A model-written label does not count until a person has read it. If a frozen label was wrong, the answer is `v2`, not an edit. |
| e | How the skills set is handled | **It is frozen with `--file skills/mapping.v1.jsonl`,** because it has its own case format and is not an area of `cases.py`. The fingerprint reads each line only as JSON. | One manifest covers all six sets. |
| f | The index | **`backend/evals/datasets/README.md`:** a table of the six sets (file, id prefix, what it tells us, runner), the rules, the commands for checking, freezing and copying, and nine steps for adding a new area. | One page to read before touching a set. |
| g | What keeps the index honest | **`tests/unit/evals/test_datasets_index.py` (40 tests).** It fails when `DATASETS`, `ID_PREFIX`, the `Case` union, the test builders' `FOLDERS`, the folders and files on disk, and the README table disagree: an area missing from one of them, a prefix used twice or one that does not make an id like `abc-001`, a folder with no README, a dataset file with an unregistered name, a README row with a wrong file, id or runner. The skills set is named in the test as the one set that is not an area. | The tests fail on the day a set is added to only some of its places. |
| h | The drift check | **`python -m evals.langsmith_upload --check`.** For each dataset it reads LangSmith and says: not there yet, cases missing, cases that differ from the file, examples that are not in the file, case ids seen twice, or "in step". It exits 1 when it finds any of them. It cannot be combined with `--dry-run`. Without `LANGSMITH_API_KEY` it prints "nothing was checked" and exits 0, like the upload. | The question "does LangSmith still match the files?" can be asked without a risk of changing anything. |
| i | One comparison for both | **The upload and the check use the same function to sort cases into missing, different and the same.** | They cannot disagree about what differs. |
| j | What the check compares | **The inputs, the reference outputs, and the metadata keys the upload writes (case id, area, tags, split, source, added, notes, pair_with).** Keys LangSmith adds itself are ignored. An example added by hand with no case id is ignored. | The same rule as the upload (`differs`). |
| k | Cost | **The check makes no model call and no run, only reads of datasets and examples.** It creates no traces, so it does not use the trace budget in `tracing.md`. | The free plan counts traces. |
| l | The server | **No change.** No endpoint (the total stays 36), no database change, no prompt change. | This is tooling for the developer. |

### What it does not do yet

- **Nothing is frozen** (P10-1). Five sets (169 cases) are `model-draft`, so freezing refuses them. The skills set (156 cases, `hand-written`) could be frozen today; that is a decision for its owner.
- **The privacy rule is still a sentence** (P10-4). The README says "synthetic data only", and nothing checks a case for a real name or an email address. That is Task 6.
- **The skills set is not copied to LangSmith** (P10-5), because the upload copies the five areas of `cases.py`.
- **The check was never run against real LangSmith** (P10-3). It is tested with a fake client that fails the test if anything is written.
- **The check does not look at LangSmith's own split field** (P10-6), only at the `split` in the metadata.

### How it is checked

- **Backend, new tests (181):** `test_freeze.py` (110), `test_datasets_index.py` (40) and 31 new tests in `test_langsmith_upload.py` (74 in the file). The freeze tests also read the real datasets folder, so an edit to a frozen file fails the unit tests.
- **Mutation-checked, by the three steps.** The freeze tool: 58 breaks, all caught after three tests were added for survivors (a folder reached through a link, a folder named like a dataset file, exactly five drafts). The index: 17 breaks of the data (a README row renamed or given a wrong id, file or runner, a duplicate prefix, an extra area, a union that drops an area, a renamed folder, an unregistered folder, a missing folder README, a stray dataset file, a missing runner) and 23 breaks of its own helpers; one survived (a dataset file in an unregistered folder) and a test was added. The check: 34 breaks of the new code, all caught.
- **A bug found by the tests:** a date written without dashes (`20261231`) was accepted as a freeze date, because Python reads it as a date. The manifest now requires `YYYY-MM-DD`.
- **The README was read against the repo.** The phase of each set, the id prefixes, the runner flags and the skill path were checked in the files before the page was written. Two descriptions that were written from memory (the voice set and the roadmap set) were wrong and were replaced by the sentence in each set's own README.
- **Not checked:** a real LangSmith account, and how the README tables look on GitHub.

### Limits

- **A fingerprint proves a file was not edited. It does not prove its labels are right.** Only a person who reads the cases can say that.
- **Anyone can edit `manifest.json`.** The check compares the file with the manifest, so a person who changes both in one commit passes the tests. The protection is the review of that commit.
- **The check says "different", not what is different.** It reports the case ids; the person opens them. With `--verbose` it lists each id.
- **An upload never deletes.** An example that is in LangSmith and not in the file is reported by `--check` and left alone by the upload; it has to be deleted by hand in LangSmith.

### Manual check

For the person who owns the sets. Write the result of every numbered step as a row in a CSV (columns: step, who, result, note), and write any failure down as a new open item.

1. In `backend/`, run `python -m evals.freeze --list`: all six sets are listed with their case counts, and none says "frozen" with a date (until the owner freezes the skills set).
2. In a **copy** of the repository (not the real one), mark every case of one small set as `reviewed-draft` and run `python -m evals.freeze --area <area>`. The manifest gains one entry. Change one character in that file and run `python -m evals.freeze --check`: it fails and names the file. Put the character back: it passes.
3. In the same copy, create `v2` of that set by copying the file, and run `--check`: it passes (`v2` is the newest, so it need not be frozen yet). Remove the entry of `v1` from the manifest: it fails and says `v1` is not frozen while a newer version exists.
4. Set `LANGSMITH_API_KEY` in `backend/.env`. Run `python -m evals.langsmith_upload --dry-run`, then `--area roadmap`, then `--check`. The last one says "in step" for roadmap and "not in LangSmith yet" for the others, and exits 1.
5. Upload the rest, run `--check`: every dataset is "in step" and the exit code is 0.
6. In LangSmith, delete one example of the roadmap dataset by hand, and add one example with no `case_id`. `--check` says one case is missing and ignores the added one. Run the upload to put the deleted case back, then `--check` again.
7. In a copy of the repository, change one expected value of one case. `--check --verbose` says "1 different" and names the case. Do not upload from the copy.
8. In LangSmith, open the dataset's page and confirm that `--check` created nothing (the number of examples did not change).
9. Open `README.md` and `backend/evals/datasets/README.md` on GitHub: the tables render and the link to the new page opens.

### Steps

| Step | What |
|---|---|
| 1 of 4 | `backend/evals/freeze.py`, `datasets/manifest.json` and `test_freeze.py`. **Done 2026-12-30** (1 commit) |
| 2 of 4 | `backend/evals/datasets/README.md` and `test_datasets_index.py`. **Done 2026-12-30** (1 commit) |
| 3 of 4 | `--check` in `langsmith_upload.py` and its tests. **Done 2026-12-30** (1 commit) |
| 4 of 4 | This page, the README row and the open items P10-1 to P10-6. **Done 2026-12-30** |

## Open items

| # | Item | When it matters |
|---|---|---|
| P10-1 | **Nothing is frozen.** The calibration, fairness, retrieval, roadmap and voice sets (169 cases) are `model-draft`, so `freeze` refuses them. A person has to read each case, change its `source` to `reviewed-draft` or `hand-written`, and only then freeze it. The skills set (156 cases, `hand-written`) can be frozen now with `python -m evals.freeze --file skills/mapping.v1.jsonl`; the owner decides when. | Before the first baseline is trusted (Task 19), and before the CI gate (Task 17) |
| P10-2 | **Freezing is a manual step.** Nothing reminds the owner to freeze a set after its first reviewed run. The set's README says a version is published after review, but the date is not written anywhere. | When a baseline file is first added to a set |
| P10-3 | **`--check` and the upload were never run against real LangSmith.** They are tested with a fake client. The first real run (manual check, steps 4 to 8) may find a difference in what the real client returns, for example in the metadata. | The first time a key is set |
| P10-4 | **"Synthetic data only" is a sentence, not a check.** A real email or phone number in a case would pass every test. | Task 6 (eval data privacy rules) |
| P10-5 | **The skills set is not copied to LangSmith,** because it has its own format and the upload copies the five areas of `cases.py`. Whether it should be (so the mapper can be evaluated there) is open. | Task 8 (skill-gap and JD analyzer evals) |
| P10-6 | **The check ignores LangSmith's own split field.** It compares the `split` in the metadata, which the upload writes. A split changed by hand in LangSmith's screen is not noticed. | If splits are ever edited in LangSmith |
| P10-7 | **The free-plan limits of Groq are not settled.** The page shows one table for the Free and the Developer plan and does not say which one it describes. One copy of the page gives 10 requests a minute and 100 a day for `openai/gpt-oss-120b`; another copy and other sites give 30 and 1,000. Both agree on 8,000 tokens a minute and 200,000 a day. The plan assumes 100 a day. | Before the first real run (manual check, step 1) |
| P10-8 | **What LangSmith counts for an experiment is not known.** One trace for each case is a lower bound. A model judge or an evaluator may add traces of its own, and the budget split cannot be fixed until this is read on the Usage page. | The first experiment run (manual check, step 3), and Task 2 |
| P10-9 | **No pass threshold has a number.** Tolerances are set after the first reviewed run of each frozen set, and the hard rules are listed in the task that builds the suite. | Task 19, and each suite task |
| P10-10 | **The size of a smoke run (about 25 model calls in all suites) and the share of the day for evals (half) are starting guesses.** | When the harness (Task 4) can count real calls and tokens |
| P10-11 | **The judge model is not chosen.** It must differ from `openai/gpt-oss-120b`, have a quota of its own, and be one that Groq keeps (models are retired every few months). | Task 16, and the model-swap check of Task 19 |

## Changelog

| Date | Change |
|---|---|
| 2026-12-30 | First version: Decision 3 (dataset tooling, Task 3, all 4 steps): the freeze tool and manifest, the datasets index and its test, the read-only `--check`, and open items P10-1 to P10-6. Added the page to the README |
| 2026-12-31 | Added Decision 1 (the evaluation strategy, Task 1): three kinds of pass rule, the suite table, the three sizes of run, the budget on the free plans, and open items P10-7 to P10-11. Status line, glance table and intro updated |