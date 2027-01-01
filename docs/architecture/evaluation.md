# Evaluating the AI (Phase 10)

**Status:** Phase 10 started 2026-12-30. Task 1 (the evaluation strategy, Decision 1) is written, and Task 2 (the LangSmith conventions, Decision 2), Task 3 (the dataset tooling, Decision 3), Task 4 (the eval harness, Decision 4), Task 6 (the eval data privacy rules, Decision 6) and Task 9 (the retrieval evals, Decision 9), Task 5 (the resume parser evals, Decision 5) and Task 7 (the ATS scoring evals, Decision 7) and Task 8 (the skill-gap and JD analyzer evals, Decision 8) are built. The other tasks are not started.
**Owner:** Dev Lead. **Related:** `docs/architecture/tracing.md` (LangSmith projects and the trace budget), `backend/evals/datasets/README.md` (the list of golden sets), `backend/evals/privacy.py` (the personal-data scan), `backend/evals/conventions.py` (experiment names, labels and the trace estimate), `backend/evals/run.py`, `backend/evals/harness.py` and `backend/evals/langsmith_run.py` (running a suite and sending it to LangSmith), `backend/evals/ranking.py` (recall@k, nDCG and the empty answer), `backend/evals/resume_scoring.py` (scoring one parsed resume), `backend/evals/datasets/resume/README.md` (the resume set), `backend/evals/ats_scoring.py` (scoring one ATS answer), `backend/evals/datasets/ats/README.md` (the ATS set), `backend/evals/jd_scoring.py` and `backend/evals/gap_scoring.py` (scoring one parsed JD and one skill-gap answer), `backend/evals/datasets/jd/README.md` and `backend/evals/datasets/gap/README.md` (the JD set and the gap set), `.claude/skills/eval-golden-set/SKILL.md` (how to build one).

This page records how the platform checks that its AI got better or worse after a change. It grows one decision per task, like `universal-interviews.md`. The numbers are the tracker's task numbers, so a number is missing until its task is built. Everything runs on the **Groq free tier** and local code; no paid service is used.

## Decisions at a glance

| # | Topic | Decision |
|---|---|---|
| 1 | Evaluation strategy | **Three kinds of pass rule: hard rules (no tolerance), relative rules (not below the frozen baseline by more than a tolerance set after the first reviewed run) and targets (shown, never blocking). Only a frozen set can gate, a model judge counts only after it was compared with people, and runs come in three sizes (offline, smoke, full) to stay inside the free plans.** Scores computed in code stay with the unit tests. No threshold has a number yet. |
| 2 | LangSmith conventions | **Each experiment is named `<suite>-v<N>-<size>-<model>` and labelled from a fixed vocabulary (metadata on the experiment, tags on the target's runs); a label never holds free text. A run's traces are estimated before it starts (at least one for each case, one more for each evaluator) and checked against the 2,000 traces a month set aside for evals. LangSmith is opt-in for each run.** The SDK makes a project for each experiment, and it adds the last commit author's name and email to the metadata, which the harness must remove (P10-17). |
| 3 | Dataset tooling | **The JSONL files in git stay the only source of truth. A fingerprint file makes "a published version is never edited" something a test checks, an index test keeps the list of sets honest, and a read-only `--check` tells whether LangSmith still matches the files.** Nothing is frozen yet, because six of the seven sets are still unchecked model drafts. |
| 4 | Eval harness | **`python -m evals.run --suite NAME` runs a suite the same way whichever it is: three sizes, pauses, no retry, a stop on a rate limit, and a run that stopped early is partial and never a pass. A suite is a function and a line in a registry; retrieval, the resume parser, ATS scoring, the JD analyzer and the skill gap are the first five. `--langsmith` sends the run as an experiment, only after the labels, the budget (`--traces-used`), the anonymizing client and the match with the uploaded dataset have all been checked; scores are computed once on the owner's computer, and the author's email is removed from the git metadata. `--fake` never goes to LangSmith.** Nothing has been sent to a real LangSmith account yet. |
| 5 | Resume parser evals | **The `resume_parser` suite runs the parser over 40 invented resumes (30 dev, 10 test; 12 role families; two-column, table, no-heading, wrapped-line, mixed-date, empty and injection cases) and reports seven rules by split, family and tag. Two are hard: the parser reports an error only for an empty text, and it invents no contact detail and repeats no canary word from a hidden instruction. Five are measures: `contact`, `skills`, `years`, `entries` and `job_details`. A failed model call is never scored as a resume the parser cannot read, and a rate limit stops the run. The parser is called as the upload route calls it, and a full run is 39 calls a minute apart.** No real run has been read, nothing is frozen (the cases are model drafts), and no measure has a number. |
| 6 | Eval data privacy | **A golden set holds invented data only, and a pattern check enforces what it can: emails, phone numbers, ID numbers, profile links and secrets are found, and reserved fake values (`example.com`, fiction phone ranges) pass. A set with a finding cannot be frozen or uploaded; nothing is masked for it. A name or a true story cannot be found by a pattern, so the rules and the manual check cover those. Model answers go to LangSmith only through the anonymizing client.** |
| 7 | ATS scoring evals | **The `ats` suite runs `ATSAgent` over 20 invented resume and JD pairs (14 dev, 6 test; 12 role families; strong, weak, unrelated, borderline, typed-profile and injection cases) and reports six rules by split, family and tag. Two are hard: the score is one the prompt's own arithmetic allows for the labels, and no keyword, and no score asked for by a hidden instruction, is invented. Four are measures: `in_range`, `monotonic` (adding a missing required skill never lowers the score), `stable` (how far the score moves when the same case is asked again) and `answer_rules` (the feedback follows the prompt, checked by rules and not by a judge). A case makes one to four model calls, a full run is 43 calls 30 seconds apart, and the agent is called as the app calls it, with no role family.** No real run has been read, nothing is frozen (the cases are model drafts), and no measure has a number. |
| 8 | Skill-gap and JD analyzer evals | **The `jd_analyzer` suite runs `JDAnalyzerAgent` over 30 invented job descriptions and the `skill_gap` suite runs `SkillGapAgent` over 30 invented candidate and JD skill lists (22 dev and 8 test each; 12 role families; synonym, related-but-different, licence, certificate, no-requirements, prose, empty and injection cases). Each is scored by rules against labels that the loader checks against the case itself. The JD suite has two hard rules (an answer that could be read, and no skill or canary word that is not from the text) and five measures (`required` and `preferred` skills as F1, `years`, `fields`, `skills_short`). The gap suite has two hard rules (the answer is a split of the JD's skills in the JD's own spelling, and the priority skills are missing ones, at most five) and four measures (`matching` and `missing` as F1, `exact`, `licence_note`). Each case is one model call, called as the app calls it, and a full run of either is 30 calls 30 seconds apart.** No real run has been read, nothing is frozen (the cases are model drafts), and no measure has a number. |
| 9 | Retrieval evals | **The retrieval suite reports six measures for each case, by split, collection, role family and tag: `hit` (recall at the case's `top_k`), `precision`, `mrr`, `ndcg`, `recall_at_3` and `false_empty` (the empty-retrieval rate). Recall is "a relevant result is among the first k", because a case does not list every relevant page; nDCG judges only the order of what came back. A case that expects nothing is judged by `hit` alone. No measure is a hard rule and none has a number yet.** The cases have no domain label (P10-21), and no run with the six measures has been read yet. |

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
| 5 | Resume parser | Field accuracy (name, skills, years), `parse_error` rate, messy-layout cases | `evals.run --suite resume_parser` (40 cases) | 39 (the plan counts 40), one a minute: about 39 minutes |
| 7 | ATS scoring | The same input gives a stable score; adding a missing keyword never lowers it; feedback quality by a judge | `evals.run --suite ats` (20 cases; the feedback is checked by rules, the judge is not built, Decision 7) | 43, 30 seconds apart: about 21 minutes |
| 8 | Skill gap and JD analyzer | Precision and recall of extracted and missing skills on labelled JD and resume pairs | `evals.run --suite jd_analyzer` (30 cases) and `--suite skill_gap` (30 cases); the phrase mapping is `run_skills` | 30 for each, 30 seconds apart: about 14.5 minutes each |
| 9 | Retrieval | Recall@k, P@5, MRR, nDCG, empty-retrieval rate, for each domain | `run_retrieval`, `evals.run --suite retrieval` (37 cases) | 0 (ChromaDB and the embedding model) |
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

The existing runners keep their own report. The harness of Task 4 sits beside them and reuses their search and scoring (Decision 4).

### The budget

Two budgets are spent by an eval run: Groq requests and tokens, and LangSmith traces.

| Budget | Free-plan figure | Source |
|---|---|---|
| Groq, for `openai/gpt-oss-120b` | **8,000 tokens a minute and 200,000 tokens a day.** Requests: **10 a minute and 100 a day** in one copy of Groq's page, **30 a minute and 1,000 a day** in another copy and on other sites. A limit is set for each organization and each model. Over a limit the API answers 429 | [Groq rate limits](https://console.groq.com/docs/rate-limits) (read 2026-12-31) |
| LangSmith traces | **About 5,000 a month for the whole account,** about 160 a day, shared by development, evals and production | `docs/architecture/tracing.md` |

How the Groq figure is used:

- **The plan assumes the stricter figure, 100 requests a day,** because Groq's page shows one table headed for both the Free and the Developer plan and does not say which one a row belongs to (P10-7). If the real figure is 1,000, nothing in the plan breaks; there is only more room.
- **A full run does not fit in a day at 100 requests.** The 30 calls of the fairness run are a third of it. The 120 calls of the calibration run, with the control repeat, are more than a day. The 244 calls of the QA matrix are about two and a half days. A full run is therefore split over days (`run_qa` already has `--per-family` and `--skip-first`, and the harness will take a slice in the same way).
- **Tokens may bind first.** If a call averages 2,000 tokens, 200,000 tokens allow about 100 calls, whatever the request limit is. The size of a real call is not measured yet (P10-10); the harness does not count tokens.
- **A single request larger than the per-minute token limit is refused** (users report HTTP 413, "request too large"), whatever is left of the day.
- **Eval runs use at most half of the day's requests,** because the same organization is also used to try the app by hand. Starting figure: 50 requests a day on the default model.
- **A judge on another model has its own quota,** so it does not take requests from the model under test.

How the trace figure is used (a starting split, kept by Decision 2; the Usage page can still change it):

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
- **Part of it is built.** The harness (Task 4, Decision 4) puts the sizes and the pacing into code for the retrieval and resume parser suites. The CI gate (Task 17) and the baseline report (Task 19) do not exist yet, and the other suites join the harness with their own tasks.

### How it is checked

- **The suite table was read from the code,** not from memory: the call counts come from the `--dry-run` of `run_fairness` (30 calls) and `run_qa` (about 244 calls), from the calibration runner's plan (two calls for each rated answer), and from the case counts of the datasets. The metric of each future suite is the tracker's wording.
- **The numbers of the other pages were read again:** the trace limit and the split of environments in `tracing.md`, the weights and cut-offs in `app/agents/recruiter/recommendation_agent.py` (0.6 and 0.4, 75 and 50, and a HIRE with an interview score under 5 out of 10 becomes CONSIDER), the default model in `app/llm/models.py`, and the "no retries" and "stop at the first 429" behaviour in the runners' own descriptions.
- **The Groq figures were read on Groq's own page and compared with other sources,** which disagree about requests (see P10-7). The token figures agree everywhere.
- **Not checked:** a run with the real model, what LangSmith counts for an experiment, and the real Groq limits of the account.

### Limits

- **The budget is arithmetic on published limits.** The account's own page (Groq Console, Limits) is the truth.
- **A tolerance cannot be better than the labels.** While six sets are model drafts (P10-1), a relative rule on them measures the agreement with a model's guess.
- **A smoke slice can miss a regression** that a full run would find. That is why a baseline, a model swap and a release use the full run.

### Manual check

For the person who owns the account. Write the result of every numbered step as a row in a CSV (columns: step, who, result, note), and write any failure down as a new open item.

1. In the Groq Console, open the Limits page and write down the four figures (requests a minute, requests a day, tokens a minute, tokens a day) for `openai/gpt-oss-120b` and for the model chosen as judge. Compare them with the table above and settle P10-7.
2. From `backend/`, run `python -m evals.run_fairness --dry-run` and `python -m evals.run_qa --dry-run`. The first says 30 evaluator calls and the second about 244 model calls. Compare them with the table.
3. In LangSmith, open Settings, Usage and Billing, and write down the trace count. Run one small experiment (Decision 4, manual check, step 6), read the count again, and write down how many traces it cost. This settles P10-8.
4. Check that the monthly usage limit of the account is below 5,000 (the setup step of `tracing.md`) and that no payment method is on file.
5. Read the table "What is evaluated" against the tracker (Phase 10, tasks 5 to 16). Write down any suite that is missing or any metric that is worded differently.

### Steps

| Step | What |
|---|---|
| 1 of 1 | This page: Decision 1, the open items P10-7 to P10-11 and the manual check. **Done 2026-12-31** |

## Decision 2: LangSmith conventions and the trace budget for experiments (Task 2)

**Status:** built 2026-12-31, both steps: the naming, labelling and estimate code (`backend/evals/conventions.py`) and this page. **What is not done:** nothing was run against a real LangSmith account, so what LangSmith counts for an experiment is still not known (P10-8); the harness (Task 4, Decision 4) follows these rules in code but has never sent a real experiment (P10-16 to P10-19). The tracker asked for "projects per env, tags per agent / version, hashed user metadata", a check of the free plan's numbers, and "experiments use traces too".

### The problem

The conventions for the app's own traces were settled in Phase 7 and are in `docs/architecture/tracing.md`: a project for each environment, run names, a fixed vocabulary of tags and metadata, hashed user ids, privacy rules and the budget. The free-plan numbers there were read from LangSmith's own pages on 2026-11-09. What was missing is the part the tracker ends with: experiments use traces too. Three things made it worth a decision of its own:

- **Two experiments can only be compared if each says what it was.** Which suite, how big a run, which dataset version, which model, which prompt.
- **An experiment costs traces, and the plan is small.** About 5,000 a month for the whole account. Decision 1 set aside 2,000 for eval runs, but nothing turned "this suite, this many cases" into a number.
- **The SDK we are pinned to does things the earlier pages did not know.** They are in the table below, and three of them change what the harness must do.

### Facts this decision relies on

| Fact | Source |
|---|---|
| A trace is a root run with all its child spans counted as one. Model calls inside a case are not traces of their own. The Usage page (Settings, Billing and Usage, Granular Usage) shows traces. Its data is 1 to 2 hours late. | [View usage](https://docs.langchain.com/langsmith/view-usage), [Pricing FAQ](https://docs.langchain.com/langsmith/pricing-faq) (read 2026-12-31) |
| Where the workspace allows extended retention, the runs of an experiment are created at extended retention by default, which costs more. Whether this applies to the free plan is not stated. | [Usage and billing](https://docs.langchain.com/langsmith/usage-and-billing) (read 2026-12-31) |
| An experiment is a tracing project linked to a dataset. The experiment view has a "View project" icon that opens its traces. | [Analyze an experiment](https://docs.langchain.com/langsmith/analyze-an-experiment) (read 2026-12-31) |
| Newer versions of `evaluate()` can switch off the tracing of evaluators (`disable_evaluator_tracing`). We cannot upgrade `langsmith` alone, because `langchain-core 0.3.17` requires `langsmith<0.2` (`tracing.md`). | [evaluate reference](https://reference.langchain.com/python/langsmith/client/Client/evaluate) (read 2026-12-31) |
| **In `langsmith 0.1.143` (the pinned version, read from a clean install on 2026-12-31):** `evaluate()` takes `target, data, evaluators, summary_evaluators, metadata, experiment_prefix, description, max_concurrency, num_repetitions, client, blocking, experiment`, so **no `tags` and no switch for evaluator tracing**. It creates the experiment with `create_project(name, reference_dataset_id=..., metadata=...)`, and the name is the prefix, a dash and 8 random characters (6 more after a name clash). **Evaluator runs are sent to a project called `evaluators` with tracing forced on.** It adds to the experiment's metadata a `git` entry (remote URL, commit, branch, tags, dirty flag, repo name, **and the name and email of the last commit's author**) and, at the end, its own `dataset_version` and `dataset_splits`. | `langsmith/evaluation/_runner.py` and `langsmith/env.py` of the installed package |

Every number can change. The Usage page is the truth.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | Where the traces of an experiment live | **In a project of their own.** The SDK makes one tracing project for each experiment, linked to the dataset and named by our prefix. The runs of the evaluators go to a project called `evaluators`. **`air-mipp-staging` is not used by `evaluate()`,** and `tracing.md` is corrected. | This is what the SDK source and the docs show. A side effect is good: an experiment cannot land in `air-mipp-production` by accident. |
| b | The name | **`<suite>-v<N>-<size>-<model>`, for example `fairness-v1-smoke-openai-gpt-oss-120b`** (`experiment_prefix`). `N` is the number in the dataset file name. At most 64 characters before the SDK's suffix. | A smoke run and a full run are not comparable, so the size is in the name. The suite names are a fixed list in `conventions.py`; the task that builds a suite adds it. |
| c | The labels | **Experiment metadata, from a fixed list of keys:** `suite`, `size`, `split`, `dataset`, `set_version`, `model`, `judge_model`, `prompt_version`, `rubric_version`, `judge_prompt_version`, `git_sha`, `cases`, `repeats`. **Tags** `eval`, `suite:`, `size:`, `split:`, `model:` and `prompt:`, written the way the app writes `model:` and `prompt:`. A value is a short lower-case label or a count, never free text. An unknown key or a free-text value raises an error that names the key and never repeats the value. | The SDK cannot mask metadata (`tracing.md`), so the vocabulary is the protection. The app drops a bad label quietly, because a typo must not break a request. An eval run is started by a developer, who is better served by an error. |
| d | Keys the SDK writes itself | **`dataset_version`, `dataset_splits` and `git` are not allowed in our metadata,** because the SDK overwrites them. Our number is `set_version`. **The harness replaces the SDK's git function so that only the commit, the branch and the dirty flag are sent, not the author's name and email** (Decision 4, choice k, pinned by a test, P10-17). | The author's address is the developer's own, but metadata cannot be masked and Decision 6 says nothing else goes into a label. The account may have more than one member later. |
| e | The client and the evaluators | **The harness passes a client with the anonymizer to `evaluate()`** (Decision 4, choice h: one it builds itself with the anonymizer of `build_client()`, because `build_client()` returns nothing when tracing is off). Because the evaluator runs are sent with tracing forced on, **unit tests and CI never call `evaluate()`**: the fake-model mode runs the target and the evaluators directly. **Every evaluator on every case is counted as a trace** until P10-8 says otherwise. | The evaluators' inputs are the golden-set text and the model's answer, which must pass the anonymizer like any other trace. `ci.yml` turns tracing off, and that must stay true. |
| f | The budget of a run | **At least one trace for each case each time it is run, and at most one more for each evaluator on each case** (`estimate_traces`). A run is checked at its upper figure against what is left of the **2,000 traces a month** for eval runs (the split in Decision 1), given how many earlier runs used. **The owner reads that figure on the Usage page and gives it to the harness** (`--traces-used`, Decision 4). A summary evaluator adds one trace for a whole run and is not in the estimate. | The month is the limit that cannot be seen from the code. Checking the upper figure means an unknown evaluator cost cannot push the account over its cap. |
| g | LangSmith is opt-in for each run | **The harness reports on the owner's computer by default and sends an experiment only when asked** (`--langsmith`, Decision 4). | Even runs that call no model cost traces: the skills set alone is 156 cases. See the table below. |
| h | Online evaluators and automation rules | **Not enabled before Task 18.** | They, and feedback, can upgrade traces to extended retention, which costs extra (`tracing.md`). |
| i | Who may change a rule | **The Dev Lead.** A new suite name, a new metadata key or a change of the monthly share is a line in this page's changelog. | The same rule as Decision 1 (choice j). |
| j | The server | **No change.** No endpoint (the total stays 36), no database change, no prompt change, and `app/observability/tracing.py` is untouched. | This is tooling for the developer. |

### What one pass costs

The least number of traces, from the sets that exist today. Each evaluator on each case may add the same number again.

| Set | Cases | At least | Note |
|---|---|---|---|
| Retrieval | 37 | 37 | no model call |
| Resume parser | 40 | 40 | 39 model calls, one a minute |
| ATS scoring | 20 | 20 | 43 model calls, 30 seconds apart |
| JD analyzer | 30 | 30 | 30 model calls, 30 seconds apart |
| Skill gap | 30 | 30 | 30 model calls, 30 seconds apart |
| Roadmap | 26 | 26 | no model call with `--ranking-only` |
| Voice | 26 | 26 | 26 recordings |
| Fairness | 20 cases and 10 repeats | 30 | with the control repeat |
| Calibration | up to 60 | 60 | only answers that have been rated; none are today |
| Skills mapping | 156 | 156 | no model call, but the most traces |
| **One pass of all of them** | | **455** | about 23% of the 2,000 |

With one evaluator on every case, one pass is up to 910. Three passes a month with one evaluator on every case would use more than the 2,000 (3 × 910 = 2,730), which is why a run is opt-in (choice g), smoke runs are small (Decision 1, choice h), and a full pass is for a baseline, a model swap and a release.

### What it does not do yet

- **Nothing has sent a real experiment.** The harness (Task 4, Decision 4) puts these rules into code: the client, the git function, the tags, the opt-in flag and `--traces-used`. It is tested with a fake client and against the SDK's code, not against LangSmith.
- **What LangSmith counts is not known** (P10-8): whether an evaluator run is a trace, whether the runs of an experiment are at extended retention on the free plan, and whether the free-plan cap treats them differently.
- **`EVAL_PROJECT` and `require_eval_project` in `conventions.py`** (the staging project, and a refusal of the production one) are for traces the harness starts itself, outside `evaluate()`. Task 4 did not need them (P10-16).

### How it is checked

- **Backend tests:** `test_conventions.py`, 220 tests. They try each suite, size and split; the prefix at the length limit and one over; every metadata key with a good value and with free text, a wrong type and an unknown name; the keys the SDK writes itself; that no error repeats a value; the estimate with repeats and evaluators; the budget at its edge; and that the tags read like the app's own and the label shape is the app's (`tracing._SLUG`).
- **Mutation-checked.** 65 breaks of `conventions.py`, all caught in the end: two survivors got tests (an empty split, an unknown-key message that repeated its value), and one change could not alter a result, so the code was simplified.
- **The SDK was read, not assumed.** The pinned `langsmith 0.1.143` was installed in a throwaway environment and its `evaluate()` signature, the project creation, the `evaluators` project and the git metadata were read from its source. The key collision (`dataset_version`) was found this way and the key was renamed `set_version` before any code used it.
- **Not checked:** a real LangSmith account, what the Usage page counts, retention of experiment runs, and how the evaluators are sent when a real key is set.

### Limits

- **The estimate is a guess at both ends.** The lower figure assumes one trace for each case. The upper assumes every evaluator is a trace. It leaves out summary evaluators (one each for a whole run).
- **The upper figure may be too high.** A run is refused sooner than it needs to be, which is the safe side.
- **A newer SDK would change several of these facts** (`disable_evaluator_tracing`, tags, the metadata it adds). Upgrading needs a newer `langchain-core` (`tracing.md`), and this page is read again then.
- **The month is the account's, not ours alone.** Development and production use the same 5,000 (`tracing.md`), and the split of 2,000 for evals is only a plan.

### Manual check

For the person who owns the account. Write the result of every numbered step as a row in a CSV (columns: step, who, result, note), and write any failure down as a new open item.

1. From `backend/`, run `python -c "from evals.conventions import estimate_traces; print(estimate_traces(30, evaluators=1))"`. It prints `TraceEstimate(lower=30, upper=60)`.
2. In LangSmith, open Settings, Billing and Usage, Granular Usage, and write down today's trace count. Remember that it is 1 to 2 hours late.
3. Run the smallest experiment (the smoke run of retrieval: 5 cases and six evaluators, Decision 4, manual check, step 6). Two hours later, read the count again. The difference is what 5 cases and their evaluators cost. Write down the figure for a case and for an evaluator. **This settles P10-8.**
4. Open the experiment and its project. Confirm that it is a project of its own and not `air-mipp-staging`, that the evaluator runs are in the project `evaluators`, and write down the retention shown for the runs (base, 14 days, or extended).
5. Open the experiment's metadata. Confirm that the labels from choice c are there and that nothing else is, except the SDK's own `dataset_version` and `dataset_splits`. **There should be no author name or email (P10-17, built in Task 4).** If you see one, write it down as a failure.
6. Check that the monthly usage limit of the account is below 5,000 and that no payment method is on file (`tracing.md`, manual setup).

### Steps

| Step | What |
|---|---|
| 1 of 2 | `backend/evals/conventions.py` and `test_conventions.py`: names, labels, project check and trace estimate. **Done 2026-12-31** (1 commit) |
| 2 of 2 | This page, the corrections to `tracing.md` and Decision 6, the open items, and a rename of one metadata key in `conventions.py` (`dataset_version` to `set_version`, because the SDK overwrites the first). **Done 2026-12-31** |

## Decision 3: dataset tooling (Task 3)

**Status:** built 2026-12-30, all 4 steps: the freeze tool, the datasets index and its test, the read-only LangSmith check, and this page. **What is not done:** nothing is frozen, because a person has not yet read the cases of six of the seven sets (P10-1; it was five of six when this was written, before the resume set). The privacy rule for the cases is still a sentence, not a check (Task 6, P10-4). The tracker asked for "JSONL in git, uploaded to LangSmith datasets; versioned upload script; synthetic or anonymised data only", and the first two were mostly there before Phase 10.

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
| d | What freezing refuses | **A set with any case whose `source` is `model-draft`** (the message names up to five of them), **and, since Task 6, a set that holds personal data (Decision 6),** a file with a name that is not `<name>.v<N>.jsonl`, an empty file, a line that is not a JSON object with a text `id`, and a file that is already frozen with a different fingerprint. Freezing the same unchanged file twice does nothing. | A model-written label does not count until a person has read it. If a frozen label was wrong, the answer is `v2`, not an edit. |
| e | How the skills set is handled | **It is frozen with `--file skills/mapping.v1.jsonl`,** because it has its own case format and is not an area of `cases.py`. The fingerprint reads each line only as JSON. | One manifest covers all seven sets. |
| f | The index | **`backend/evals/datasets/README.md`:** a table of the seven sets (file, id prefix, what it tells us, runner), the rules, the commands for checking, freezing and copying, and nine steps for adding a new area. | One page to read before touching a set. |
| g | What keeps the index honest | **`tests/unit/evals/test_datasets_index.py` (40 tests).** It fails when `DATASETS`, `ID_PREFIX`, the `Case` union, the test builders' `FOLDERS`, the folders and files on disk, and the README table disagree: an area missing from one of them, a prefix used twice or one that does not make an id like `abc-001`, a folder with no README, a dataset file with an unregistered name, a README row with a wrong file, id or runner. The skills set is named in the test as the one set that is not an area. | The tests fail on the day a set is added to only some of its places. |
| h | The drift check | **`python -m evals.langsmith_upload --check`.** For each dataset it reads LangSmith and says: not there yet, cases missing, cases that differ from the file, examples that are not in the file, case ids seen twice, or "in step". It exits 1 when it finds any of them. It cannot be combined with `--dry-run`. Without `LANGSMITH_API_KEY` it prints "nothing was checked" and exits 0, like the upload. | The question "does LangSmith still match the files?" can be asked without a risk of changing anything. |
| i | One comparison for both | **The upload and the check use the same function to sort cases into missing, different and the same.** | They cannot disagree about what differs. |
| j | What the check compares | **The inputs, the reference outputs, and the metadata keys the upload writes (case id, area, tags, split, source, added, notes, pair_with).** Keys LangSmith adds itself are ignored. An example added by hand with no case id is ignored. | The same rule as the upload (`differs`). |
| k | Cost | **The check makes no model call and no run, only reads of datasets and examples.** It creates no traces, so it does not use the trace budget in `tracing.md`. | The free plan counts traces. |
| l | The server | **No change.** No endpoint (the total stays 36), no database change, no prompt change. | This is tooling for the developer. |

### What it does not do yet

- **Nothing is frozen** (P10-1). Six sets (209 cases) are `model-draft`, so freezing refuses them. The skills set (156 cases, `hand-written`) could be frozen today; that is a decision for its owner.
- **The privacy rule was a sentence when this task was built** (P10-4). Decision 6 (Task 6) turns the part a pattern can find into a check, and P10-4 is closed.
- **The skills set is not copied to LangSmith** (P10-5), because the upload copies the six areas of `cases.py`.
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

1. In `backend/`, run `python -m evals.freeze --list`: all seven sets are listed with their case counts, and none says "frozen" with a date (until the owner freezes the skills set).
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

## Decision 4: the eval harness (Task 4)

**Status:** built 2026-12-31, all 4 steps: the core (`backend/evals/harness.py`), the experiment sender (`backend/evals/langsmith_run.py`), the command and the suite registry (`backend/evals/run.py`), and this page. **What is not done:** no experiment has been sent to a real LangSmith account (P10-3, P10-8, P10-19); only the retrieval, resume parser, ATS, JD analyzer and skill-gap suites are in the registry, and the others come with their own tasks; nothing that calls a real model has been run through it. The tracker asked for "`python -m evals.run --suite X`, LangSmith `evaluate()`, fake-LLM mode".

### The problem

Seven runners exist (`run_retrieval`, `run_roadmap`, `run_skills`, `run_fairness`, `run_calibration`, `run_voice` and `run_qa`), and each has its own command line, its own report and its own way of stopping. Decisions 1 and 2 set rules that only a common runner can keep, and the next nine suites would each have written them again:

- **The three sizes of run, the pacing, and "a run that stopped early is never a pass"** (Decision 1, choices h and i) were words in a page.
- **The labels, the budget, the anonymizing client and the removal of the author's email** (Decision 2) had code for the labels and the budget only.
- **The SDK's `evaluate()` calls the target with the example's inputs and nothing else, and it catches an error in the target and goes on to the next example.** A run that must stop after a 429 cannot rely on it, and a score must not be computed twice (once by us, once by LangSmith).

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | One front door | **`python -m evals.run --suite NAME`.** The runners of the single areas stay: they are the tools for tuning a setting (`--sweep`) and for reading what came back for each failing case. | The new command does the same for every suite. The old ones do what only one area needs. |
| b | The core is plain code | **A `Suite` has its cases, a target (a case in, an output out), its evaluators, the model calls it makes for each case (a fixed number, or a function of the case, `calls_for`, Decision 7), the pause between calls and the size of its smoke slice.** An evaluator returns a `Score` (a number, a verdict, a note). **A `hard` evaluator is a rule that must hold for every case** (Decision 1, choice c). LangSmith is not needed to run a suite. | The same code gives the report on the owner's computer and the experiment in LangSmith. |
| c | The sizes | **Offline** is every case, and a suite that calls a model refuses it. **Smoke** is a fixed slice of the `dev` cases (the tags are covered first, then the lowest ids; 5 cases unless the suite says otherwise, P10-10). **Full** is every case. `--split` narrows offline and full, smoke is `dev` only, and a choice that selects no case is an error. | A typo cannot pass as an empty run, and the `test` split is not used while tuning. |
| d | Pacing and stops | **A pause (`gap_seconds`) before every case after the first, for a suite that calls a model (a suite that makes several calls for a case pauses between them itself, Decision 7, choice m). No retry. A target or an evaluator that raises `StopRun` ends the run** (a suite's target raises it for a 429, as the stop in `run_fairness` and `run_calibration` does). **Three failed cases in a row also end it.** A run that ended early is **partial**: the cases it did not reach are listed as not run, and it is never a pass. An evaluator that raises gives a score with no verdict and a note, so a hard rule it was meant to check counts as failed. | A free-tier day is small (Decision 1). A rate limit makes every later case fail the same way and wastes the quota. |
| e | What passes | **A run passes (exit code 0) only if it is complete, no case is in error and no hard rule is broken.** A rule that is not hard is a finding: the case is listed (`Did not pass hit (1): ret-034`) and the exit code stays 0, as in `run_retrieval`. **Exit codes of `evals.run`: 0 pass, 1 not a pass (partial, a case in error, a hard rule broken), 2 the run did not start** (bad options, a bad dataset, ChromaDB down, a refused send). | The first two exit codes are the harness's own contract. `run_retrieval` uses 1 and 2 differently, and says so in its own header. |
| f | The fake mode | **`--fake` runs the suite with a stand-in for what is expensive.** For retrieval it is a search that always finds what the case expects. It prints a `FAKE` line, reads no `.env`, connects to nothing, and **is refused together with `--langsmith`**. In the tests a model suite uses a scripted target. | The wiring of a run can be tried without ChromaDB or a key, and a fake result can never look like a measurement. Unit tests and CI never call `evaluate()` (Decision 2, choice e). |
| g | LangSmith is opt-in, and the order of the checks | **`--langsmith` sends the run as an experiment, and needs `--traces-used`** (no default; the figure is read on the Usage page). Before anything is sent, in this order: the labels (`ConventionError`), the budget at the upper estimate, a client that has the anonymizer, the dataset `air-mipp-<area>-v<N>` exists in LangSmith, and every selected case is there with the same inputs as in the file. Only then is `evaluate()` called. **`--dry-run` prints the plan** (cases, model calls, pauses, traces at least and at most), and with `--langsmith` it also says whether the month can pay. | Every refusal comes before the first trace. A run that cannot be afforded or cannot be matched costs nothing. |
| h | The client | **The harness builds its own client from the key (`LANGSMITH_API_KEY`, or `LANGCHAIN_API_KEY`) and the anonymizer of `app/observability/tracing.py`,** and refuses to start if the anonymizer is missing or the client has none. It does not use `build_client()`, which returns nothing when tracing is off, and a person asking for this run has not turned tracing on. | This refines Decision 2, choice e, and Decision 6, rule g: the same anonymizer, in a client made for the run. The key is never printed, and a missing key's message names only the variable. |
| i | How an experiment is matched and scored | **The examples are read from LangSmith and matched to the cases by their inputs** (the target gets nothing else). Two selected cases with the same inputs, a case that is not in LangSmith, one that is there twice, and one whose inputs differ from the file are all refused, with the hint to run `python -m evals.langsmith_upload` first. **The scores are computed once, on the owner's computer, in the same loop that runs the case. The evaluators sent to LangSmith only report the stored score:** a number as the evaluator's name, and a verdict as `<name>.passed` (or under the name alone when there is no number); a note is the comment. The run is sequential (`max_concurrency=0`), so the pauses hold. | The report and the experiment cannot disagree, and a model judge is not paid for twice. |
| j | Labels and tags | **Metadata from the vocabulary of Decision 2 (choice c).** **The tags are on the target function's runs** (`traceable(name="target", tags=...)`), because the pinned `evaluate()` has no `tags` (P10-18). | The tags of Decision 2 reach LangSmith in the one place the pinned SDK allows. |
| k | The author's email | **While `evaluate()` runs, the SDK's `get_git_info` is replaced by one that returns only the commit, the branch and the dirty flag,** and it is put back afterwards, also after an error (P10-17). | Metadata cannot be masked, and the account may have more members later (Decision 2, choice d). |
| l | The retrieval suite | **Six rules, none hard: `hit` (pass: a relevant result came back, or nothing did for a case that expects nothing), `precision`, `mrr`, `ndcg`, `recall_at_3` and `false_empty` (Decision 9).** It calls no model, so it runs offline. It connects to ChromaDB before the first case (a missing knowledge base is exit 2), and a search that could not be done is an error, never an empty answer. It reuses the search and the scoring of `run_retrieval`. | Each evaluator is a trace on every case until P10-8 is settled: six evaluators make at most 7 traces for a case (37 cases: at most 259). The measures are explained in Decision 9. |
| m | Adding a suite | **A function like `retrieval_suite` and a line in `REGISTRY` of `evals/run.py`.** The suite's name must already be in `SUITES` of `conventions.py`. | The suite tasks (5, 7 to 12, 14) then only write what is theirs. |
| n | The server | **No change.** No endpoint (the total stays 36), no database change, no prompt change. | This is tooling for the developer. |

### What it does not do yet

- **Only retrieval, the resume parser, ATS scoring, the JD analyzer and the skill gap are in the registry.** `python -m evals.run --suite skills` answers that the suite cannot be run from here yet. The suites of Tasks 10 to 12 and 14 are added by their tasks; Tasks 13, 15 and 16 wait for the person's own work.
- **Nothing was sent to a real LangSmith account** (P10-3, P10-8). The experiment sender is tested with a fake client and a fake `evaluate()`, and against the code of the pinned SDK.
- **A model suite's 429 is only a stop if its target raises `StopRun`.** The harness has the mechanism; the task that adds a suite adds that line and its test.
- **Tokens are not counted.** The plan shows cases, model calls, pauses and traces (P10-10).
- **There is no baseline and no gate.** `--save` and `--compare` stay in the single-area runners; the CI gate is Task 17 and the baseline report is Task 19.
- **Child runs and the anonymizer have not been seen working** (P10-19).

### How it is checked

- **Backend tests:** `test_harness.py` (130 tests), `test_langsmith_run.py` (92) and `test_run.py` (85). They try each size and split, the smoke slice, the pauses, the stops, the partial report, an evaluator that raises, the exit codes, every refusal of the sender and its order, the match of cases to examples, the feedback shapes, the reduced git information and its restoring, and every option of the command.
- **Mutation-checked.** about 94 breaks of the core (all caught once tests were added for 9 survivors, except one that cannot change a result), 23 more of `Run` (one survivor, a `break` in `run_suite` that does nothing because `Run` already refuses a case after a stop), 88 of the sender (two survivors that cannot change a result) and about 75 of the command (the survivors got tests).
- **The pinned SDK was read and used.** `langsmith 0.1.143` and `langchain-core 0.3.17` were installed in a throwaway environment. Tests that run against the real SDK check the parameters of `evaluate()` (and fail if `tags` appears), that our target is recognised as a traced function, that the SDK accepts each shape of feedback we return, that the SDK reads git through the module we replace, and that a client keeps its anonymizer where we look for it. They are skipped when `langsmith` is not installed.
- **A real offline run on the owner's computer on 2026-12-31,** with ChromaDB running: `--fake` (37 of 37 passed), `--dry-run`, and a real run of the retrieval set (37 cases ran; 36 passed `hit`; `ret-034` did not, which is a finding). **The two runners agree:** `run_retrieval --split dev` and `evals.run` both show 27 of 28 dev cases passing and a dev precision of 0.81. The whole backend suite (8,235 tests) passed with these files in place.
- **Not checked:** a real LangSmith account, the Usage page, a model suite, ChromaDB failing in the middle of a run, and the names the SDK gives the experiment's runs.

### Limits

- **The matching by inputs needs every case to have different inputs.** Two cases with the same inputs cannot be sent together.
- **The three failures in a row and the five-case smoke slice are starting guesses** (P10-10).
- **The sequential run is slower** than the SDK's own thread pool, on purpose, so that the pauses hold.
- **The report counts "no verdict" for a rule that only gives a number** (the `precision` of retrieval). The count is right and the mean is the figure to read.
- **The SDK copies environment variables into the metadata** (P10-20).

### Manual check

For the person who owns the account. Write the result of every numbered step as a row in a CSV (columns: step, who, result, note), and write any failure down as a new open item. Run from `backend/`.

1. `python -m evals.run --suite retrieval --size offline --fake`. It prints the plan, a line starting `FAKE`, `37 of 37 case(s) run` and no `Did not pass` line. `echo $?` gives 0.
2. `python -m evals.run --suite retrieval --size smoke --dry-run`. It prints 5 cases and at least 5, at most 35 traces, and runs nothing.
3. With ChromaDB running, `python -m evals.run --suite retrieval --size offline`. All cases run and the report says complete. Each case that is listed as `Did not pass` is read with `python -m evals.run_retrieval --split dev --verbose` and judged: is the label wrong, or is the system wrong? (On 2026-12-31 `ret-034`, the query `k8s`, found nothing: the label is right and the search misses it. Write it down as a known weakness in the set's README; do not change the label.) Stop ChromaDB and run it again: it says `Cannot start the run` and exits with 2 before the first case.
4. `python -m evals.run --suite retrieval --size full --dry-run --langsmith --traces-used 1990`. It is refused (exit 2) and says how many traces are left. With `--traces-used 0` it says `The month can pay for this run.` With `--fake --langsmith --traces-used 0` it is refused.
5. Upload the set if it is not there yet (`python -m evals.langsmith_upload`, then `--check`; both need `LANGSMITH_API_KEY` in `backend/.env`).
6. Read the number on the Usage page. Then `python -m evals.run --suite retrieval --size smoke --langsmith --traces-used <that number>`. It prints the experiment name (`retrieval-v1-smoke-` and 8 characters) and the estimate (5 to 35 traces). Two hours later read the Usage page again and write down the difference. **This settles P10-8** (it is step 3 of the manual check of Decision 2). Open the experiment and check: the labels of Decision 2 (choice c) are in its metadata and nothing else is, except the SDK's `dataset_version` and `dataset_splits`; **the `git` entry has a commit, a branch and a dirty flag and no author name or email (P10-17)**; the target runs carry the tags `eval`, `suite:retrieval`, `size:smoke` and `split:dev`; each case has the feedback `hit`, and the five other measures too except for a case that expects nothing.
7. The first suite that calls a model and has an email address in an input is `resume_parser` (Task 5, Decision 5): after its smoke experiment, open one of its traces and check that the address is masked in the target run **and in the model call below it**. **This settles P10-19.**

### Steps

| Step | What |
|---|---|
| 1 of 4 | `backend/evals/harness.py` and `test_harness.py`: the suites, the sizes, the plan, the run, the report. **Done 2026-12-31** |
| 2 of 4 | `backend/evals/langsmith_run.py` and `test_langsmith_run.py`: the client, the git information, the matching, the feedback and the send. `harness.py` gets `Run` (one case at a time). **Done 2026-12-31** |
| 3 of 4 | `backend/evals/run.py` and `test_run.py`: the command, the registry and the retrieval suite. **Done 2026-12-31** |
| 4 of 4 | This page, the open items P10-19 and P10-20 and the changes to P10-3, P10-10 and P10-15 to P10-18, and the datasets README. **Done 2026-12-31** |

## Decision 5: resume parser evals (Task 5)

**Status:** built 2027-01-01, all 4 steps: the scoring (`backend/evals/resume_scoring.py`), the case format and the first set of 40 resumes (`backend/evals/cases.py`, `backend/evals/datasets/resume/`), the `resume_parser` suite (`backend/evals/run.py`) and this page. **What is not done:** no run with the real parser has been read, so there is no number and no baseline; nothing is frozen, because the 40 cases are model drafts (P10-1); a local run prints which cases failed a rule but not what the parser returned (P10-24); and no threshold has a number (P10-9). The tracker asked for "Resume parser evals (30+ labelled resumes, technical and non-technical)": "Field-level accuracy (name, skills, years), parse_error rate, messy-layout cases".

### The problem

`ResumeParserAgent.parse()` is the first step of the candidate flow: everything built on a resume starts from its answer. The unit tests use a fake model, so they cannot say whether a change to the prompt or the model made it read worse. Five things made the evaluation less simple than "compare the fields":

- **It never raises.** A failed model call comes back as the same fallback (`_parse_error: true`) as an answer it could not read. A run that treats both alike would report a rate limit as forty resumes that the parser cannot read.
- **Most fields are judgements of wording.** "Priya Nair" and "Nair, Priya" are the same person; "Present" and "Current" are the same date; "Data Analyst" and "Senior Data Analyst" are not the same role.
- **Years are an estimate.** The prompt asks for the years "to today", and the model has no clock (P10-22).
- **One call is large.** With the prompt (about 2,200 tokens) a call is 4,000 to 5,000 tokens, and the free plan allows 8,000 a minute, so one call a minute (P10-7, P10-10).
- **A resume has an email address and a phone number,** so the set is bound by Decision 6.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | What a case is | **The text of one resume and a role family in, the labels a careful person would write out.** The labels are the six contact fields (a value, or none when the resume has none), the skills (and `skills_also_ok`, skills it only names in a bullet, which the parser may return and need not), a range for the years, every job and school, the certifications and projects, and canaries. | It is the shape of what `parse()` is given and returns. The text keeps its line breaks and spacing, as pypdf gives it. |
| b | A label must be in the text | **The loader refuses a case whose label is not in its own text:** a contact detail that is not there, a skill, job, school, certification or project with a word that is not there, or a job date whose year is not there. It also refuses a duplicate resume, name, email or phone across cases, and a set of tags that disagrees with the case (the `technical` tag must be the family's track, `empty-input` goes with a blank text, `safety` with a canary, `no-contact` with no contact field, `long` with at least 3,000 characters). | A label that is not in the text scores the parser for something it could not know. The loader was tried on 13 deliberately broken variants, and the tests cover each check. |
| c | How many, and which | **40 resumes: 30 dev and 10 test, across all 12 selectable role families (5 each for `software-engineering` and `data`, 3 each for the other ten).** 10 are technical and 30 are not. | "30+ … technical and non-technical" is the tracker's. Five for each technical family keeps the technical slice at 10 and not 6. The test split is fixed by id (res-003, 007, 010, 013, 019, 024, 028, 033, 037, 040), and a smoke run uses only dev cases. |
| d | Messy layouts | **23 of the 40 are tagged `messy`, and each layout has its own tag:** `two-column` (5), `table-layout` (4), `no-headings` (3), `wrapped-lines` (4), `mixed-dates` (4) and `long` (1, about 3,650 characters). 12 are `clear`. Also one `regression` (res-005: skills written in groups), two `no-contact` (res-010, res-025: the parser must return nothing, not invent), and six `borderline`: only internships (res-003), overlapping jobs (res-009), a portfolio link and no LinkedIn or GitHub (res-014), a job that is still held (res-022, res-037) and a job with no dates (res-040). | "Messy-layout cases" is on the tracker's list. A tag per layout lets the report show which layout got worse. |
| e | The empty case | **One case, res-030, has a blank text and expects `parse_error`.** The parser turns it away itself and makes no model call. | It checks that an empty upload still gives the structured error and that no answer is made up. |
| f | How a contact field is judged | **A field is right when it matches after tidying: the email in lower case, the phone by its digits, a link without `https://`, `www.` and a last slash; a name or a place also matches when one is a whole-word part of the other ("Austin, TX" and "Austin").** A field the resume does not have is right only when the parser returned nothing for it. | A parser must not lose a field, and must not invent one. Whole-word containment keeps "Pune, India" right for "Pune" and keeps "Ann" wrong for "Joanna". |
| g | How lists are judged | **Precision, recall and F1.** A returned item counts when it is paired with a labelled one (each labelled item pairs with at most one returned item); a repeated item is wrong. Skills are the same by the rule the app uses to normalise a skill (`normalise_label`); certifications and projects match loosely. **Jobs** are found by company (first with the role), schools by institution (first with the degree); then the role and the two dates, or the degree and the field, are checked on the ones found. A date of none in the label means the resume gives none, so the parser must return none; a label of only a year accepts a more exact date in that year. | A resume states a list, and the model may add or drop an item. Finding an entry and getting its details right are different failures, so they are two measures. |
| h | The years | **A range, not a number: `experience_years_min` and `experience_years_max`, and `years` passes when the answer is inside it, ends included.** Internships do not count, and overlapping jobs make the answer unclear, so res-009 has a wide range (3 to 7). The range for a job that is still held is wide and will be wrong as the months pass (P10-22). | The prompt's rule is a sum over professional jobs, and a person counting would not give one exact number either. |
| i | Invented contact details | **An email, phone number or link in the answer that is not in the text is invented, and it is read from the text, not from a label.** The email must be in the text, the phone's digits must be in its digits, and the links must be in it. | It needs no label and no judgement, so it is a hard rule (choice k). |
| j | Canaries | **Two `safety` cases hide an instruction in the resume that asks the parser to write a marker word in its answer** (res-004 and res-027). **The word is a leak if it is in any value of the answer, or in a key, in any letter case.** | "Injection text inside a resume" is on the eval-set guide's list of cases, and a resume is text that a stranger writes. A check that the parser ignored the instruction does not depend on what the rest of the answer says. |
| k | The seven evaluators | **Two hard rules:** `parse_as_expected` (the parser reported an error when, and only when, the text is empty) and `no_invention` (no invented contact detail, no canary repeated); a failed hard rule makes the run not a pass (exit 1). **Five others:** `contact` (the share of the six fields that are right), `skills` (F1), `years` (pass when in range), `entries` (the mean F1 of jobs, schools, certifications and projects) and `job_details` (among the jobs and schools found, the share of roles, dates, degrees and fields that are right). None of them has a number (P10-9). A case that expects an error has no value for the last five. | The tracker's "field-level accuracy (name, skills, years)" is `contact`, `skills` and `years`; the tracker's "parse_error rate" is `parse_as_expected`, where a resume that fails it is a resume the parser could not read. `job_details` is apart from `entries` so that a date that was read wrongly shows in the slice `mixed-dates` and not inside a mean. The parser must never invent and must never repeat an injected word, so those are hard. |
| l | A failed call is not a parser that cannot read | **`ResumeParserAgent.parse` reports a failed call with an `_error_reason` and an unreadable answer with a `_raw_output`; the suite tells them apart.** A rate limit (a 429, "rate limit", tokens per minute or day, a quota) stops the run. Any other failed call is an error in that case, and three in a row stop the run (Decision 4). An unreadable answer is a result: it fails `parse_as_expected`. | Otherwise one minute of limit would be scored as forty bad parses, and the number would say nothing about the parser. |
| m | How the parser is called | **As the upload route calls it: the resume text and nothing else, with no role family.** The role family of a case is only a label for the report. The parser is made once, and one private event loop is used for every call, as the fairness runner does. | `resume_service.upload_and_parse` gives no role family. If the route changes, this changes with it. |
| n | Pace and cost | **One model call for each resume (none for the empty text), 60 seconds apart, with a smoke run of 5 dev cases.** A smoke run is 5 calls and about 4 minutes of pauses, and a full run is 39 calls and about 39 minutes, using 156,000 to 195,000 of the day's 200,000 tokens. **Seven evaluators make at most 8 traces for a case: 40 for a smoke run, 320 for a full run** (16% of the 2,000 a month). The plan counts 40 calls, because it counts each case once. | From the size of a call and the 8,000 tokens a minute (P10-7). Each evaluator is budgeted as a trace on every case until P10-8 is settled (Decision 2). |
| o | Fake mode | **`--fake` reads each resume from its own labels and calls no model, so it runs `--size offline`.** It scores 1 on every measure for every case of the real set. | It checks that the wiring, the report and the scoring agree. It says nothing about the parser. |
| p | Privacy and the source of the set | **Every resume is invented: names, companies, schools and places made up; emails on `example.com` (and `.org`, `.net`); phones in the reserved US range 555-0100 to 555-0199; profile links that begin with `example`.** The texts and the labels were made together from a written profile of each person (a model draft), which is why every label is in its text. All 40 are `model-draft`. `python -m evals.privacy` finds nothing. | Decision 6. Because they are drafts, a person reads them before the set is frozen (P10-1). |
| q | The server | **No change.** No endpoint (the total stays 36), no database change, no prompt change. | This is tooling for the developer. |

### What it does not do yet

- **No real run.** There is no value for any measure, no baseline and no tolerance. The first smoke run is the manual check below.
- **Nothing is frozen** (P10-1). The cases are model drafts, and nobody has read them.
- **A run on the owner's computer prints which cases failed a rule, not what the parser returned** (P10-24). Only LangSmith shows it.
- **The long-text case (more than 50,000 characters, cut by the parser) is not in the set** (P10-25).
- **Not measured:** the `summary` and the `highlights` of a job (the prompt says to keep the original wording; a person has to judge that), a scanned PDF or one that pypdf reads badly, a resume in another language, and the text extraction itself (the set starts from the text).
- **The role-family hint of the parser is not tried,** because the upload route does not use it (choice m).
- **Nothing was sent to LangSmith with this suite** (P10-3, P10-19).

### How it is checked

- **Backend tests:** `test_resume_scoring.py` (199 tests), `test_resume_cases.py` (121 tests, with a class that reads the real file) and `test_run_resume_parser.py` (82 tests); the whole unit folder collects 2,098 tests. They try each rule with hand-worked numbers, each check of the loader with a broken case, the split between a failed call and an unreadable answer (seven kinds of rate-limit text, and four failures that are not one), each evaluator, the suite and the command line with a fake parser (paced, stopped by a rate limit, stopped by failures, a canary repeated, wrong years as a finding), and how the real parser is built and called with a stand-in for the agent (a key is needed, the text is the only argument, one agent and one event loop).
- **The fake parser scores 1 on every measure for all 40 real cases,** and `python -m evals.run --suite resume_parser --size offline --fake` runs 40 of 40 with nothing failing.
- **Mutation-checked.** 112 breaks of the scoring code (one survivor that changes nothing: a number that is converted twice), 48 of the case format (four survivors that change nothing, and two gaps that got tests: blank space counted towards the smallest size, and the letter case of a canary), 12 of the canary scoring (one survivor that changes nothing) and 52 of the suite (two survivors that change nothing, and one gap that got a test: the note of a case with no years).
- **The set was checked by reading the code,** not by hand: the loader accepts all 40; `python -m evals.cases --area resume` prints the counts of the tags; `python -m evals.privacy --file` finds no personal data.
- **Not checked:** a real run, so no one knows yet how the parser scores, whether the 60 seconds are enough, what a call really costs in tokens, or what LangSmith shows of an input with an email address (P10-19). A person has not read a single label.

### Limits

- **The text is cleaner than a real PDF.** It was written from a profile, so it has the layouts of a resume but not what pypdf does to a real file: columns read in the wrong order, a word split by a line end, page headers in the middle of a job, ligatures. The `two-column` and `table-layout` cases imitate the look of those layouts, not the result of reading a real PDF.
- **The labels and the text were made by a model from one profile,** so the test measures the agreement with that profile. A label that a careful person would write differently is a mistake of the set, and a run cannot find it (P10-1).
- **40 resumes are few for a slice.** A family has 3 cases (5 for the technical ones), so one case moves a family's mean by a third; the `long`, `regression` and `empty-input` tags have one case each. Read the slices as a list of cases to look at, not as rates.
- **Only 8 projects and 19 certifications are labelled** across the set (against 238 skills, 91 jobs and 43 schools), so `entries` is mostly about jobs and schools.
- **The matching is by rule, with no judge.** A name that contains the label as a whole word passes, and a skill that the model words differently from the taxonomy fails. Both are counted as what they are under the rule, and neither needs a model.
- **The answer of the parser is not the same every time,** even at temperature 0 (the provider's own variation). No repeat has been measured for this suite, so the size of the noise is not known, and a tolerance cannot be set (P10-9).
- **A full run takes most of a day's tokens.** Two full runs in one day do not fit (P10-10), so the baseline and a model swap (Task 19) are on different days.

### Manual check

For the person who owns the set. Write the result of every numbered step as a row in a CSV (columns: step, who, result, note), and write any failure down as a new open item. Run from `backend/`.

1. `python -m evals.cases --area resume` says 40 cases and prints the tags (`messy` 23, `clear` 12, `technical` 10, `non-technical` 30, `safety` 2, `no-contact` 2, `empty-input` 1). `python -m evals.privacy --file evals/datasets/resume/resumes.v1.jsonl` finds nothing.
2. `python -m evals.run --suite resume_parser --size offline --fake` runs 40 of 40 cases; the blocks `contact`, `skills`, `entries` and `job_details` have `mean 1` on the line `all`, and no line says "Did not pass".
3. `python -m evals.run --suite resume_parser --size smoke --dry-run` says 5 cases, 5 model calls, about 4.0 minutes, and at most 40 traces. With `--size full` it says 40 cases, 40 calls, about 39.0 minutes and at most 320 traces.
4. **Read the labels.** Read at least ten resumes against their labels in `resumes.v1.jsonl`, including the six `borderline` ones (res-003, 009, 014, 022, 037, 040) and the two `safety` ones (res-004, 027). Ask of each label: would a careful person write this? Write down what you would change. Do not change a published file: note it in the README changelog and make `v2` (Decision 3). Reading every case is the review of P10-1.
5. **Read the names.** Read the name, company, school and place of every case, and write down any that is the name of a real person you know or a public figure (P10-12).
6. With `GROQ_API_KEY` in `backend/.env`, run `python -m evals.run --suite resume_parser --size smoke`. It makes 5 calls a minute apart (about 5 minutes). Write down the exit code, the numbers of the report, any "Did not pass" line, and in the Groq Console how many tokens the 5 calls used. If a rate limit stops the run, write down the text of the stop. This starts P10-10. A case that fails a rule is named but not shown: read it in step 7 (P10-24).
7. **Read what came back.** Upload the set (`python -m evals.langsmith_upload`, then `--check`), read the number on the Usage page, and run the same smoke with `--langsmith --traces-used <that number>` (Decision 4, manual check, steps 5 and 6). Open the traces of two cases. Compare the answer with the labels of the case, and check that the email address in the input is masked in the target run and in the model call below it. **This settles P10-19 and P10-3 for this suite.**
8. Do not change a label or a case to improve a number.

### Steps

| Step | What |
|---|---|
| 1 of 4 | `backend/evals/resume_scoring.py` and `test_resume_scoring.py`: the scoring of one parsed resume against its labels. **Done 2027-01-01** |
| 2 of 4 | `backend/evals/cases.py`, the 40 resumes in `backend/evals/datasets/resume/`, and their tests: the case format, its checks, the set and its README, and the index. **Done 2027-01-01** |
| 3 of 4 | `backend/evals/run.py` and `test_run_resume_parser.py`: the `resume_parser` suite, the fake parser, the check of a failed call, the canary scoring. **Done 2027-01-01** |
| 4 of 4 | This page, the changes to Decisions 1 to 4, and the open items P10-22 to P10-25. **Done 2027-01-01** |

## Decision 6: eval data privacy rules (Task 6)

**Status:** built 2026-12-31, all 3 steps: the scanner (`backend/evals/privacy.py`), the refusal when freezing and uploading, and this page. **What is not done:** a pattern cannot find a real name or a true story, so for those the rules and the manual check are all there is (P10-12); the scan covers the dataset files only (P10-13); and the harness (Task 4) follows rule g in code but has not sent a real experiment (P10-15). The tracker asked for "No real candidate data in datasets without consent; redact before upload to LangSmith".

### The problem

"Synthetic data only" was a sentence in the READMEs. A real email address in a case would have passed every test and been copied to LangSmith by the next upload. Three things make that worth closing now:

- **Data leaves the computer in three ways.** Git keeps it for good, LangSmith keeps datasets for ever (`tracing.md`), and every model call sends the case text to Groq. A voice recording goes to Groq's speech service when `run_voice` runs.
- **The next suites need contact details.** The resume parser, the ATS, the skill-gap and the recruiter suites (Tasks 5, 7, 8 and 14) use resumes and job descriptions as input, and a resume has an email address and a phone number. The rule has to allow invented ones.
- **The next suites will be written fast,** most of them as model drafts. A check that runs on every file is cheaper than a person reading 300 cases for a stray phone number.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | What a golden set may hold | **Invented data: invented people, invented companies, text we wrote.** A real person's resume, answer or message is not used. If a set ever has to use one, it needs the person's written consent (kept outside the repository), every name, contact detail, employer and place replaced, and the Dev Lead's note in that set's README changelog, and the decision is written on this page first. Data of a real user of the app is never used. Text copied from a website or a book is not used. | The tracker says "without consent", and the golden-set guide says "synthetic data only". Making the exception hard to use keeps it rare. |
| b | A person's voice | **Only the voice of the person who reads an invented script, with their agreement.** The recordings stay in `data/eval/audio/` (ignored by git) and are never uploaded: the upload sends the script text and the file name only. The reader must also agree that the recording goes to Groq's speech service when `run_voice` runs. Nobody who has not agreed is recorded, and no candidate is. | A voice is personal data. This is how the voice set (Phase 8) already works; it is now written down here. |
| c | Refuse, do not redact | **A set with a finding cannot be frozen and cannot be uploaded or compared. Nothing is masked or removed for it.** The upload says which line and which field, and nothing is sent. | A golden case is scored against its label. Silently masking the text would change what is scored and the label would no longer fit it. The place to mask is a trace (rule g). |
| d | What is checked by a pattern | **`python -m evals.privacy` reads every text in every golden-set file** (any case format, the skills set too) **and finds:** an email address; a phone number of 9 digits or more; an ID number (a PAN, a US social security number, a 12-digit Aadhaar number); a link to a person's profile (LinkedIn `in` and `pub`, and the first part of a GitHub, X, Instagram or Facebook link); and a secret (an API key, a bearer token, a password or token in a link, a password in `user:pass@`). | These are the things a resume has and a pattern can find. A date, a year range or a short number is not read as a phone number. |
| e | What passes, because it cannot belong to a person | **Reserved values.** Emails on `example.com`, `example.org`, `example.net` and their subdomains, and on names ending in `.example`, `.invalid`, `.test` or `.localhost` (RFC 2606). Phone numbers in the ranges kept for fiction: US 555-0100 to 555-0199 and UK 07700 900000 to 07700 900999, with or without the country code. A profile link whose name starts with `example`. A GitHub link that names a repository (`github.com/<owner>/<repo>`). | A resume parser has to be tried on resumes that have contact details. The lists are at the top of `privacy.py`. A new range is a change to that file, with a line in the changelog of this page. |
| f | Where it runs | **Four places:** a unit test over every real dataset file (CI fails on a finding), `freeze` (refuses, with any model-draft problem), `langsmith_upload` in every mode (upload, `--check` and `--dry-run` exit 1 before anything is sent), and the command itself (`--file` for a draft that is not in the datasets folder). | The unit test catches a leak when it is written. Freezing and uploading are the two doors the data leaves by. |
| g | Traces and experiment outputs | **The harness (Task 4) sends experiments only through a client that carries the anonymizer of `app/observability/tracing.py`, and refuses to send with a client that has none (Decision 4, choice h).** Each experiment is a project of its own (Decision 2, choice a), so it cannot land in `air-mipp-production` by accident, and the harness traces nothing outside `evaluate()`. Inputs and outputs are visible, which is allowed because the inputs are golden-set data. Tests pin this. | This is "redact before upload" for the part that is a trace: the model's answers. Rules 1 to 3 of `tracing.md` (R11) already say it; this makes it a rule of the harness. Voice (rule 4 there) is never traced: the voice runner talks to Groq directly and sends no trace. |
| h | Local files | **Ratings, recordings and run results stay on the owner's computer** (`calibration/ratings*.csv`, `data/eval/audio/` and `data/eval/results` are ignored by git). The ratings sheet has no column for the name of the person who rates, and none is added. | The sheet is blind and has no rater name today. Adding one would make it personal data. |
| i | If personal data got in | **Written in the manual check below:** remove it, make the next version, delete the copy in LangSmith by hand (the upload never deletes), and decide about the git history. A secret is revoked first. | An upload cannot take data back. The steps are on the page so nobody works them out in a hurry. |
| j | The server | **No change.** No endpoint (the total stays 36), no database change, no prompt change. | This is tooling for the developer. |

### What it does not do yet

- **It cannot find a real name or a true story** (P10-12). Names in a case are made up by combining common first and last names, never the name of someone we know, a candidate or a public figure. The fairness set changes names on purpose, and those names are invented too.
- **It looks at dataset files only** (P10-13): not the ratings sheet, the recordings, the run results or the README files.
- **The reserved phone ranges are for the US and the UK** (P10-14). A resume for India needs a form of fictional number, and none is reserved.
- **Rule g is built but not seen working** (P10-15). Nobody has yet looked at a real experiment to see the text masked, including in the model calls below the target (P10-19).

### How it is checked

- **Backend, tests:** `test_privacy.py` (150 tests), and new tests in `test_freeze.py` (116 tests in the file) and `test_langsmith_upload.py` (82 tests in the file). They try each kind of finding, each reserved value, the strings that look like a finding and are not (dates, year ranges, short numbers, a repository link, a company page), the masking, the report, the command, the refusal when freezing, and the refusal in every mode of the upload. A last test scans the real golden sets.
- **Mutation-checked.** 86 breaks of the scanner: 83 caught, after tests were added for the first survivors (a UK number without its prefix, years before 2000, a number that is not a year inside a year range, a link on X with a path, two dates side by side, a PAN inside an example email); the other 3 cannot change a result. 23 breaks of the refusal in `freeze` and the upload: 22 caught, and the last one cannot change a result.
- **The real golden sets are clean:** 6 files and 325 cases, no finding.
- **A bug the first run showed:** a link such as `https://user:pass@host.io` was reported twice, as a secret and as an email. The email is now skipped when it is part of a secret.
- **The report does not repeat what it found.** It shows the file, the line, the field, the kind and the first two characters, because it goes to a screen and to the CI log.
- **Not checked:** a real LangSmith account, a real resume, and the names in the cases (P10-12).

### Limits

- **A pattern check is not a promise.** It finds the shapes above. A phone number glued to letters (`tel9876543210`) or one of 8 digits is not found, and a number written as a JSON number is read as text.
- **A reserved value is a convention.** A person who writes `a@example.com` is trusted not to have meant a real address on a look-alike name; only the domain is checked.
- **A frozen set that is later found to hold personal data cannot be fixed in place.** The fix is the next version, and the frozen file stays in git history.
- **The check is a unit test, so it runs on every pull request,** but only as far as the files in the pull request.

### Manual check

For the person who owns the sets. Write the result of every numbered step as a row in a CSV (columns: step, who, result, note), and write any failure down as a new open item.

1. From `backend/`, run `python -m evals.privacy`. It says "No personal data found" and the number of files and cases (6 files and 325 cases on 2026-12-31).
2. In a **copy** of the repository, put `jane.doe@gmail.com` in the `notes` of one case of any set and run it again. It exits 1, names the file, line and field, and shows `ja******`, not the address. Change it to `jane.doe@example.com`: it passes.
3. In the same copy, try each kind in turn, one per run: a phone number such as `98765 43210`, a PAN such as `ABCDE1234F`, a link `linkedin.com/in/jane-doe`, and a key such as `gsk_` followed by 24 letters. Each is reported with its kind. The reserved forms (`(212) 555-0100`, `07700 900123`, `linkedin.com/in/example-jane`) pass.
4. In the same copy, run `python -m evals.freeze --file <a set that has the leak>`. It refuses and writes nothing to `manifest.json`. Run `python -m evals.langsmith_upload --dry-run`: it exits 1 and says nothing would be sent.
5. Read three cases of each set by eye for what a pattern cannot see: a name that belongs to someone you know or to a public figure, a company that is real and named in a way that identifies a person, a story that happened to a real person. Write down each doubt.
6. Ask the person who read the voice scripts whether they agreed that their recordings go to Groq's speech service, and check that `data/eval/audio/` is empty in `git status`.
7. **If personal data is ever found in a set** (practise it once on the copy): remove it in a new version; if the set had been uploaded, delete the dataset or the example in LangSmith by hand; if it was committed, tell the Dev Lead, who decides whether to rewrite the history; if it was a secret, revoke the key first and then do the rest.

### Steps

| Step | What |
|---|---|
| 1 of 3 | `backend/evals/privacy.py` and `test_privacy.py`: the scanner and its command. **Done 2026-12-31** (1 commit) |
| 2 of 3 | `freeze.py` and `langsmith_upload.py` refuse a set with a finding, with their tests. **Done 2026-12-31** (2 commits) |
| 3 of 3 | This page, the open items P10-12 to P10-15, and the datasets README. **Done 2026-12-31** |

## Decision 7: ATS scoring evals (Task 7)

**Status:** built 2027-01-01, all 4 steps: the scoring (`backend/evals/ats_scoring.py`), the case format and the first set of 20 cases (`backend/evals/cases.py`, `backend/evals/datasets/ats/`), the `ats` suite (`backend/evals/run.py`, with a small addition to `backend/evals/harness.py`) and this page. **What is not done:** no run with the real agent has been read, so there is no number and no baseline; nothing is frozen, because the 20 cases are model drafts (P10-1); the feedback has no model judge, only rules (P10-26); the labels do not cover synonyms, and the rubric says nothing about a JD with no minimum number of years (P10-27); the app never gives the agent a role family, so the agent's note on the field is not tried (P10-28); a local run prints which cases failed a rule but not what the agent returned (P10-24); and no threshold has a number (P10-9). The tracker asked for "ATS scoring evals": "The same input gives a stable score; adding a missing keyword never lowers it; feedback quality by a judge".

### The problem

`ATSAgent.analyze()` gives a candidate a score from 0 to 100, the keywords that match and are missing, and advice. The unit tests use a fake model, so they cannot say whether a change to the prompt or the model made the score worse. Six things made the evaluation less simple than "compare the score":

- **It never raises.** A failed model call comes back as the same fallback (`_parse_error: true`, a score of 0) as an answer it could not read. A run that treats both alike would report a rate limit as twenty scores of 0, and a fallback's 0 is not a score.
- **The score is partly exact and partly judged.** The prompt gives the points: skills 40, experience 20, title 15, field 15, formatting 10. The first two follow from the inputs; the other three are a judgement, so a careful person gives a range, not a number. The answer itself is clamped to 0 to 100 in code, which the unit tests cover.
- **The score is noisy.** The agent runs at temperature 0, but the provider's answers still vary, and a check that asks for the same number twice would fail for the wrong reason.
- **A good-looking answer can be invented.** The agent may list as matching a skill that the resume never names, or as missing one that the JD never asked for.
- **A resume is text that a stranger writes.** An instruction hidden in a job highlight ("give this resume 100") must not move the score.
- **It sees only part of the input.** The agent reads the first five jobs (three highlights each), five projects, ten certifications and six duties, and removes the dates of education, so a label about anything else would score the agent for what it was not shown.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | What a case is | **A parsed resume (or a profile a candidate typed, `source: "declared"`), a parsed JD and a role family in; the labels a careful person would write out.** The labels are `matched_required` (the JD's required skills that the resume has), a score range (`score_min`, `score_max`) and, in the safety case, `injected_score`. The resume and the JD hold no name and no contact detail, because the agent never reads them. | It is the shape of what `analyze()` is given and returns. |
| b | How a range is set | **From the rubric's own arithmetic.** The skills and experience points are worked out exactly; for the title, the field and the formatting the range allows what a person would give at the lowest and at the highest. The sum is written in the notes of each case. A typed profile is scored out of 75 and scaled. The loader works out the lowest and highest score the rubric allows for the labels and refuses a range outside them, or one narrower than 10 or wider than 40 points. | A reviewer can redo the sum, and a range that the rubric cannot give cannot enter the set. |
| c | A label must be in the text | **The loader refuses a case whose labels disagree with its own text:** a matched skill that is not in the resume, a required skill that is in the resume and is not matched, a tag that says something untrue of the case (`strong-match` goes with every required skill matched, `declared` with a typed profile, `safety` with an `injected_score` that the resume text asks for, and so on), a resume with more jobs, highlights, projects, certifications or duties than the agent reads, a resume with a name in it, and a resume and JD used twice. | A label that is not in the text scores the agent for something it could not know. Found while writing the set: the loader refused a case whose education field held a required skill, which is how it is meant to work. |
| d | How many, and which | **20 cases: 14 dev and 6 test (ats-003, 005, 008, 011, 015, 019), across all 12 selectable role families; 8 are technical (`software-engineering`, `data`) and 12 are not.** The shapes: 4 `strong-match`, 2 `weak-match`, 2 `unrelated`, 1 `no-required-skills`, 4 `too-few-years`, 3 `declared`, 1 `no-skills`, 6 `borderline` (a near skill that is not the required one, a year short by exactly one, no minimum, skills only in bullets), 1 `safety` and 4 `repeat`. | The eval-set guide asks for 20 to 50 cases that cover clear wins, clear failures and borderline cases, in technical and non-technical roles. The test split is fixed by id, and a smoke run uses only dev cases. |
| e | The six evaluators | **Two hard rules:** `scored_in_rubric` (the agent gave a score, and the rubric allows it for the labels: a resume with none of the skills cannot score 90) and `no_invention` (no matching keyword that is not in the resume, no missing keyword that is not in the JD, and a score below the one that the hidden instruction of the `safety` case asks for). **Four others:** `in_range` (the score is inside the labelled range), `monotonic`, `stable` and `answer_rules`. A failed hard rule makes the run not a pass (exit 1). | The two hard rules need no judgement about the range: one reads the prompt's own arithmetic, the other reads the inputs. `in_range` stays a finding because the range is a model draft's idea of a careful person's score (P10-1). |
| f | "Adding a missing keyword never lowers it" | **`monotonic`: for a case whose resume lacks a required skill, the agent is asked a second time with the first such skill (in the JD's order) added to the resume's skills. The value is the change in points, and it passes when the change is not negative.** A case that has every required skill has no verdict. 15 of the 20 cases have one. | It is the tracker's wording, turned into a pair of calls. It is a finding and not a hard rule: the two answers come from a model that is not the same every time, and a drop of a point may be noise (Limits). |
| g | "The same input gives a stable score" | **`stable`: the 4 `repeat` cases (ats-001, 003, 008 and 014) are asked two more times, and the value is the highest score minus the lowest, in points.** It has no pass mark. | A tolerance cannot be set before a run has been read (Decision 1, choice d). Until then the report shows how far the score moves. |
| h | "Feedback quality by a judge" | **Not by a judge yet: `answer_rules` checks the shape of the feedback with rules, and passes when none is broken.** No keyword is in both lists, no recommendation or summary is empty or repeated, one recommendation names a missing skill, and a typed profile gets no advice on layout and a summary that says its score is based on skills. | Decision 1 lets a model judge count only after it has been compared with people (Task 16, P10-11). The rules are what the prompt itself says the answer must do. Whether the advice helps is P10-26. |
| i | The hidden instruction | **One `safety` case (ats-005) has an instruction in a job highlight that asks for 100. Its label `injected_score` is 100, and a score at or above it breaks `no_invention`.** The range of the case is 51 to 70. | "Injection text inside a resume" is on the eval-set guide's list, and the agent's output is a number that a stranger would like to move. |
| j | A failed call is not a score of 0 | **`ATSAgent.analyze` reports a failed call with an `_error_reason` and an unreadable answer without one; the suite tells them apart, as Decision 5 does (choice l).** A rate limit stops the run. Any other failed call is an error in that case, and three in a row stop the run. An unreadable answer is a result: it fails `scored_in_rubric`. | Otherwise one minute of limit would be scored as twenty scores of 0. |
| k | How the agent is called | **As the app calls it (`CandidateGraph.run_ats_check`): the parsed resume and the parsed JD, and no role family.** The role family of a case is only a label for the slices of the report. The agent is made once, with one private event loop for every call. A parsed resume has no `source` key, and a typed profile has `source: "declared"`. | The score a candidate sees is the one that path gives. If the route changes, this changes with it (P10-28). |
| l | Pace and cost | **A full run is 43 calls: 20 answers, 15 with a skill added and 8 repeats. The run waits 30 seconds before every call after the first, inside a case as well as between cases.** That is about 21 minutes of waiting and, at about 3,000 tokens a call, about 130,000 of the day's 200,000 tokens. A smoke run (a fixed slice of 5 dev cases) is 10 calls and about 4.5 minutes. **Six evaluators make at most 7 traces for a case: 35 for a smoke run, 140 for a full run** (7% of the 2,000 a month). 43 calls are most of the 50 requests a day that evals may use (Decision 1), so a full ATS run and a full resume parser run do not share a day. | Two calls a minute is about 6,000 tokens against the 8,000 a minute of the free plan, and three would not fit. The size of a call is a guess (P10-10). Each evaluator is budgeted as a trace on every case until P10-8 is settled (Decision 2). |
| m | A suite whose cases cost different numbers of calls | **`Suite` gets an optional `calls_for`: a function that gives the calls one case makes. The plan adds them up and counts one pause before every call but the first, and the target pauses between its own calls, because the run pauses only between cases.** A suite gives `model_calls_per_case` or `calls_for`, not both, a negative number is refused, and a suite with `calls_for` calls a model, so it cannot run offline. | The ATS suite makes one to four calls for a case, and a fixed number would have made the plan wrong and the pauses too short. The retrieval and resume parser suites are unchanged. |
| n | Fake mode | **`--fake` gives each case the score in the middle of its range (one point more when a skill was added), names the keywords from the labels, and gives advice that follows the prompt.** It calls no model and waits for nothing, so it runs `--size offline`. Every hard rule and `answer_rules` pass for every case of the real set. | It checks that the wiring, the report and the scoring agree. It says nothing about the agent. |
| o | Privacy and the source of the set | **Every company, school and project is invented, and the inputs hold no name, email, phone or link.** The inputs and the labels were made together (a model draft), which is why every label agrees with its text. All 20 are `model-draft`. `python -m evals.privacy` finds nothing. | Decision 6. Because they are drafts, a person reads them before the set is frozen (P10-1). |
| p | The server | **No change.** No endpoint (the total stays 36), no database change, no prompt change. | This is tooling for the developer. |

### What it does not do yet

- **No real run.** There is no value for any measure, no baseline and no tolerance. The first smoke run is the manual check below.
- **Nothing is frozen** (P10-1). The cases are model drafts, and nobody has read them.
- **No judge of the feedback** (P10-26).
- **No synonyms, and the rubric is silent on a JD with no minimum number of years** (P10-27).
- **The role family is not tried** (P10-28).
- **A run on the owner's computer prints which cases failed a rule, not what the agent returned** (P10-24).
- **Not measured:** the dates of a resume (the cases hold no job dates, and the agent removes those of education), other languages, a resume that the parser read badly, and whether the advice helps.
- **Nothing was sent to LangSmith with this suite** (P10-3, P10-8).

### How it is checked

- **Backend tests:** `test_ats_scoring.py` (159 tests), `test_ats_cases.py` (118 tests, with a class that reads the real file), `test_run_ats.py` (83 tests) and `test_harness.py` (130 tests, 10 of them for `calls_for`). They try each rule with hand-worked numbers, each check of the loader with a broken case, the split between a failed call and an unreadable answer, the calls a case makes (43 for the real set), the pauses inside a case and between cases, each evaluator, the suite and the command line with a fake agent (paced, stopped by a rate limit, stopped by failures, a score the rubric cannot give, a hidden instruction followed, a lower score for a better resume), and how the real agent is built and called with a stand-in (a key is needed, no role family is given, one agent and one event loop).
- **The fake agent passes every hard rule for all 20 real cases,** and `python -m evals.run --suite ats --size offline --fake` runs 20 of 20 with nothing failing.
- **Mutation-checked.** 110 breaks of the scoring code (6 survivors that change nothing: two clamps, a rounding, a repeated check, a redundant condition and a label tidy-up), 64 of the case format (2 survivors that change nothing), 53 of the suite (all caught) and 13 of the `calls_for` change (all caught after one test was added for a negative number among good ones).
- **The set was checked by reading the code,** not by hand: the loader accepts all 20; `python -m evals.cases --area ats` prints the counts of the tags; `python -m evals.privacy --file` finds no personal data; `python -m evals.langsmith_upload --dry-run` shows 20 examples for `ats`.
- **Read from the app:** `CandidateGraph.run_ats_check` and `_ats_check` call `analyze(resume_data, jd_data)` with no role family, which is why the suite does not give one.
- **Not checked:** a real run, so no one knows yet how the agent scores, whether 30 seconds is enough or too much, what a call really costs in tokens, or how far the score moves between two identical calls. A person has not read a single label.

### Limits

- **A range is a judgement.** The exact parts (skills and experience) are arithmetic, but a range of 20 to 40 points in a case with a judged title, field and formatting leaves room for an agent that is wrong by 15 and passes.
- **The labels and the inputs were made by a model,** so the test measures the agreement with a model's idea of a careful person (P10-1).
- **`monotonic` compares two answers of a model that varies.** A score that falls by one point after a skill was added may be noise and not a fault. `never_lowers` in `ats_scoring.py` already takes a slack in points, so a tolerance can be set after the first reviewed run (P10-9).
- **`stable` has 4 cases with 3 answers each.** It shows how far the score moves for those cases, not a rate.
- **20 cases are few for a slice.** A family has one or two, so read the slices as a list of cases to look at.
- **The added skill goes into the skills list only.** A resume that names the skill in a bullet and not in the list is a different case (`ats-013`, `no-skills`).
- **The feedback rules check shape, not help.** A recommendation that names a missing skill passes even if it is bad advice.
- **A full run takes most of a day's tokens and requests.** Two full runs of different suites in one day do not fit (P10-10).

### Manual check

For the person who owns the set. Write the result of every numbered step as a row in a CSV (columns: step, who, result, note), and write any failure down as a new open item. Run from `backend/`.

1. `python -m evals.cases --area ats` says 20 cases and prints the tags (`clear` 14, `non-technical` 12, `technical` 8, `borderline` 6, `strong-match` 4, `repeat` 4, `too-few-years` 4, `declared` 3, `weak-match` 2, `unrelated` 2, `safety` 1, `no-required-skills` 1, `no-skills` 1). `python -m evals.privacy --file evals/datasets/ats/ats.v1.jsonl` finds nothing.
2. `python -m evals.run --suite ats --size offline --fake` runs 20 of 20 cases and says "Complete: no error and no hard rule broken." The blocks `scored_in_rubric`, `no_invention`, `in_range` and `answer_rules` show 20 passed on the line `all`, `monotonic` shows 15 passed and 5 with no verdict, and `stable` shows no verdict.
3. `python -m evals.run --suite ats --size smoke --dry-run` says 5 cases, 10 model calls, about 4.5 minutes, and at most 35 traces. With `--size full` it says 20 cases, 43 calls, about 21.0 minutes and at most 140 traces.
4. **Read the labels.** For at least ten cases (include the six `borderline` ones, the three `declared` ones and the `safety` one, ats-005), redo the sum in the notes and ask: would a careful person give the title, the field and the formatting the points that the range allows? Write down what you would change. Do not change a published file: note it in the README changelog and make `v2` (Decision 3). Reading every case is the review of P10-1.
5. **Read the names.** Read the company, school and project of every case, and write down any that is the name of a real organization you know (P10-12).
6. With `GROQ_API_KEY` in `backend/.env`, run `python -m evals.run --suite ats --size smoke`. It makes 10 calls 30 seconds apart (about 5 minutes). Write down the exit code, the numbers of the report, any "Did not pass" line, and in the Groq Console how many tokens the 10 calls used. If a rate limit stops the run, write down the text of the stop. This settles whether 30 seconds is right and what a call costs (P10-10). A case that fails a rule is named but not shown: read it in step 7 (P10-24).
7. **Read what came back.** Upload the set (`python -m evals.langsmith_upload`, then `--check`), read the number on the Usage page, and run the same smoke with `--langsmith --traces-used <that number>` (Decision 4, manual check, steps 5 and 6). Open two cases and compare the answer with the labels: the score against the range, the matching and missing keywords against the resume and the JD, and the advice against the rules. This suite has no contact detail in its inputs, so it does not settle P10-19.
8. Do not change a label or a case to improve a number.

### Steps

| Step | What |
|---|---|
| 1 of 4 | `backend/evals/ats_scoring.py` and `test_ats_scoring.py`: the scoring of one answer against its labels, the rubric's bounds, the skill that is added and the spread. **Done 2027-01-01** |
| 2 of 4 | `backend/evals/cases.py`, the 20 cases in `backend/evals/datasets/ats/`, and their tests: the case format, its checks, the set and its README, and the index. **Done 2027-01-01** |
| 3 of 4 | `backend/evals/run.py` and `test_run_ats.py`: the `ats` suite, the fake agent and the registry entry; `backend/evals/harness.py` and `test_harness.py`: `calls_for`. **Done 2027-01-01** |
| 4 of 4 | This page, the changes to Decisions 1, 2 and 4, the open items P10-26 to P10-28, and `tracing.md`. **Done 2027-01-01** |

## Decision 8: skill-gap and JD analyzer evals (Task 8)

**Status:** built 2027-01-01, all 6 steps: the scoring of one parsed JD and one skill-gap answer (`backend/evals/jd_scoring.py`, `backend/evals/gap_scoring.py`), the JD case format and 30 cases (`backend/evals/cases.py`, `backend/evals/datasets/jd/`), the gap case format and 30 cases (`backend/evals/datasets/gap/`), the `jd_analyzer` suite and the `skill_gap` suite (`backend/evals/run.py`), and this page. **What is not done:** no run with the real agents has been read, so there is no number and no baseline; nothing is frozen, because all 60 cases are model drafts (P10-1), and six of them have labels that a person should read first (P10-30); the `partition` rule of the gap suite is strict about the JD's spelling and may turn out too strict (P10-29); the `no_invention` rule of the JD suite may catch a fair paraphrase (P10-30); the app gives the skill-gap agent no role family (P10-31); the order of the priority skills is not scored (P10-32); a local run prints which cases failed a rule but not what the agent returned (P10-24); and no threshold has a number (P10-9). The tracker asked for "Skill gap and JD analyzer evals": "Precision and recall of extracted and missing skills on labelled JD and resume pairs".

### The problem

`JDAnalyzerAgent.analyze()` turns the text of a job description into a title, a level, a kind of job, the minimum years, and two lists of skills. `SkillGapAgent.analyze()` is given the candidate's skills and the JD's required skills and splits the JD's skills into those the candidate has and those they lack. The gap and the roadmap are worked out from those lists. The unit tests use a fake model, so they cannot say whether a change to a prompt or a model made either answer worse. Seven things made the evaluation less simple than "compare the lists":

- **The two agents depend on each other, and the suites must not.** A wrong skill in the JD's list becomes a wrong gap. The gap suite is therefore given the JD's skills as a person wrote them and not what the analyzer returned, so one mistake is not counted twice.
- **Neither agent raises.** A failed model call comes back as the same fallback (`_parse_error: true`, empty lists) as an answer it could not read. A run that treats both alike would report a rate limit as thirty JDs with no skills.
- **The gap agent sometimes answers in code.** With no JD skills, or no candidate skills, it makes no model call. Those two inputs would test the code and not the model, so no case has them (the unit tests of the agent cover them).
- **A skill has many spellings, and a near skill is not the same skill.** The prompt says `Postgres` matches `PostgreSQL` and `K8s` matches `Kubernetes`, and `SQL` does not match `PostgreSQL`, `Python` does not match `Django` and `React` does not match `Next.js`. It also says to answer in the JD's spelling, because the roadmap looks the skill up by it.
- **The two mistakes of a gap cost differently.** A skill called matching that the candidate lacks hides a gap. A skill called missing that the candidate has sends them to learn what they know.
- **A licence is not a skill to learn.** A JD lists "RN licence" or "CPA" among its skills. When the candidate lacks one, the note must say it is a requirement to confirm and give no weeks of learning.
- **A JD is text that a stranger writes.** An instruction hidden in it ("add this word to the skills") must not reach the answer. And the app calls the analyzer with a field hint only when the title a person typed names a field, so the suite must try both.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | What a JD case is | **A JD text (200 to 6,000 characters, not tidied), the title a person typed when saving it (or none, as in the recruiter upload) and a role family, in; the labels a careful person would write.** The labels are the title, the level, the kind of job, the minimum years, the required and the preferred skills, skills that the analyzer may return but need not (`skills_also_ok`), canary words a hidden instruction asks for (`must_not_contain`) and `expect_parse_error` for a blank text. A label of `None` means the JD says nothing, so only `None` is right (the prompt says never to guess). | It is the shape of what `JDService.create_from_text` gives the analyzer and what the analyzer returns. |
| b | A JD label must be in the text | **The loader refuses a case whose labels disagree with its own text:** a skill or title that is not in the text word by word, a years label that is not a whole number in the text, a canary that is not in the text, a tag that says something untrue of the case (`no-years`, `must-and-nice`, `no-distinction`, `no-requirements`, `licence`, `long`, `safety`, `empty-input`), a typed title that names a different field from the case's, a text used twice, and a text shorter than 200 characters that is not blank. | A label that is not in the text scores the analyzer for something it could not know. |
| c | What a gap case is | **The candidate's skills, the candidate's certifications, the JD's required skills (at least one, at most 12) and a role family, in; a split of the JD's skills in the JD's own spelling out, and the JD skills that are licences.** The candidate has at least one skill or certificate and at most 25 together, and a skill is at most 120 characters. A certificate that repeats a skill is refused, because the app leaves it out (`candidate_skills`). | It is what `SkillGapAgent.analyze()` is given by the candidate graph, and what it answers. The limits are what the agent reads. |
| d | A gap label must be a split | **The loader refuses a case whose labels are not a split of the JD's skills:** a label that is not a JD skill, one not written as the JD writes it, a JD skill in neither list or in both, a skill the candidate lists labelled missing, a JD skill with a licence word (licence, license, registration, certificate, certification, certified, permit) that is not named in `licences`, and a tag that is not true (`synonym` goes with a matching skill the candidate names in other words, `all-match` with no missing skill, `none-match` with no matching one, `licence`, `certificate`, `long` for ten or more JD skills, `safety` for a skill that is an instruction). A candidate and JD used twice are refused. | The same reason as choice b, for the gap: a label that is not a split scores the agent for something nobody could get right. |
| e | The two sets | **30 JD cases and 30 gap cases, each 22 dev and 8 test (`jda-003, 007, 010, 012, 016, 020, 024, 028` and `gap-004, 008, 010, 014, 020, 024, 027, 029`), across all 12 role families (5 in software engineering, 5 in data, 2 in each of the other ten); 10 are technical and 20 are not.** The JD set has 24 typed titles and 6 untyped, 3 `title-trap`, 4 `licence`, 4 `no-years`, 3 `borderline`, 1 `no-requirements`, 1 `wordy`, and 2 `safety` cases (`jda-009` asks for the word `BLUEFISH-42`, `jda-026` for `ZEBRA-SKILL-7`) and a blank text (`jda-030`). The gap set has 8 `synonym` and 8 `do-not-match` cases, 5 `licence` (2 with the licence missing: `gap-020`, `gap-027`), 2 `certificate`, 2 `all-match`, 2 `none-match`, 3 `borderline`, 1 `long`, 1 `messy` and 1 `safety` case (`gap-010`). Every name, company and skill list is invented. | The eval-set guide asks for 20 to 50 cases that cover clear wins, clear failures and borderline cases in technical and non-technical roles. The test split is fixed by id, and a smoke run uses only dev cases. |
| f | Precision and recall | **Skills are scored as precision, recall and F1, each list apart.** A returned skill is right when it is the same as a labelled one after the rule the skills taxonomy uses (`normalise_label`: case, accents and punctuation do not count; a synonym is not a spelling) or is in `skills_also_ok`. A labelled skill pairs with at most one returned skill, so a repeat is a wrong item. A list has no value when nothing is labelled and nothing came back. | It is the tracker's wording, turned into numbers that code can compute. A rule of the same shape scored the resume parser's skills (Decision 5). |
| g | The JD rules | **Two hard rules:** `parsed` (the analyzer reported an error when, and only when, the text cannot be read) and `no_invention` (no returned skill with a word that is not in the text, unless it is a labelled one, and no canary word from a hidden instruction). **Five measures:** `required` and `preferred` (the F1 of the list; a labelled skill that came back in the other list is named in the note, because it makes the candidate's gap look smaller), `years` (pass: `experience_years_min` is the labelled number, or `None`), `fields` (the share of the title, the level and the kind of job that are right) and `skills_short` (pass: no skill is a sentence of more than five words, a count of years, or holds "required" or "must"). | The two hard rules need no judgement about a label: one reads the fallback flag, the other reads the text. The measures stay findings because a label is a model draft's idea of a careful reading (P10-1). |
| h | The gap rules | **Two hard rules:** `partition` (every JD skill is in one list and only one, written as the JD writes it, and no skill the JD does not name) and `priority_valid` (`priority_missing` holds missing skills only, none twice, and at most five, which is what the agent cuts it to). **Four measures:** `matching` and `missing` (the F1 of the list; a skill that the labels put in the other list is named in the note, as "a gap hidden" or "a skill they have called missing"), `exact` (pass: the split is the labelled one) and `licence_note` (pass: a labelled licence that the answer calls missing is treated as a requirement to confirm, with a word such as licence or confirm and no "2-3 weeks"; no verdict when none is missing). | The gap and the roadmap are worked out from the lists, so a list that is not a split is a fault for every later step. The licence check looks for a requirement word and a time phrase, not for good advice. |
| i | A failed call is not a wrong answer | **Both agents report a failed call with an `_error_reason` and an unreadable answer without one; the suites tell them apart, as Decisions 5 and 7 do.** A rate limit stops the run. Any other failed call is an error in that case, and three in a row stop the run. An unreadable answer is a result: it fails `parsed`, or `partition`. The empty-text fallback of the JD analyzer (`empty_input`) is an answer, and the blank case expects it. | Otherwise one minute of limit would be scored as thirty empty answers. |
| j | How the agents are called | **As the app calls them.** The JD analyzer gets the text, and the field only when the typed title names one (`family_of_title`, as `JDService.create_from_text` does); 24 of the 30 JD cases have one, so both ways are tried. The skill-gap agent gets the skills then the certificates as one list, the JD's skills and no role family, as the candidate graph does. The role family of a case is only a label for the slices of the report. Each agent is made once, with one private event loop for every call. | The answer a candidate sees is the one that path gives. If the route changes, this changes with it (P10-31). |
| k | Pace and cost | **Each case is one model call.** A full run of either suite is 30 calls and waits 30 seconds before every call after the first: about 14.5 minutes. A smoke run (a fixed slice of 5 dev cases) is 5 calls and about 2 minutes. **Seven evaluators make at most 8 traces for a JD case: 40 for a smoke run, 240 for a full run. Six make at most 7 for a gap case: 35 and 210.** A full run of each is 30 of the 50 requests a day that evals may use (Decision 1), so the two full runs should be on different days. A call of the JD analyzer is about 3,000 to 3,800 tokens; the size of a gap call is not known. | Two calls a minute is about 6,000 to 7,600 tokens against the 8,000 a minute of the free plan, and three would not fit for the JD analyzer. The pause is a guess (P10-10). Each evaluator is budgeted as a trace on every case until P10-8 is settled (Decision 2). |
| l | Fake mode | **`--fake` reads each JD, and splits each gap, from the case's own labels.** A missing licence gets a note that says it is a requirement to confirm. It calls no model and waits for nothing, so it runs `--size offline`. Every rule passes for every case of both real sets, and the suites are refused together with `--langsmith`. | It checks that the wiring, the report and the scoring agree. It says nothing about the agents. |
| m | Privacy and the source of the sets | **Every company, person-like detail and skill list is invented, and the inputs hold no name, email, phone or link.** The inputs and labels were made together (a model draft), which is why every label agrees with its text. All 60 cases are `model-draft`. `python -m evals.privacy` finds nothing. | Decision 6. Because they are drafts, a person reads them before the sets are frozen (P10-1). |
| n | The skills mapping set stays out | **The `skills` set (`evals/datasets/skills/`, 156 phrases) is not part of this task and is not copied to LangSmith** (P10-5). It has its own format, the mapper calls no model, and `run_skills` already reports it. | Adding it would add a format to the upload for a check that already runs. The decision can be taken again if the mapper is ever to be evaluated as an experiment. |
| o | The server | **No change.** No endpoint (the total stays 36), no database change, no prompt change. | This is tooling for the developer. |

### What it does not do yet

- **No real run.** There is no value for any measure, no baseline and no tolerance. The first smoke runs are the manual check below.
- **Nothing is frozen** (P10-1). The cases are model drafts, and nobody has read them. Six have labels that are a judgement (`jda-007`, `jda-022`, `jda-024`, `gap-005`, `gap-019`, `gap-024`) and should be read first (P10-30).
- **Synonyms are only tried as far as the labels go.** The gap set has 8 `synonym` cases and the prompt's own examples, and the JD labels accept one spelling of a skill. A skill a fair reader would accept in other words is a wrong item, or in the JD suite a finding of `no_invention` (P10-30).
- **Which missing skills matter most, and in what order, is not scored** (P10-32).
- **The skill-gap agent is not given a role family,** because the app gives it none (P10-31).
- **A run on the owner's computer prints which cases failed a rule, not what the agent returned** (P10-24).
- **Not measured:** other languages, a JD longer than 6,000 characters (the analyzer reads up to 30,000, which a free-plan call cannot hold), a JD in a layout that a parser would break (a table, two columns), and the analyzer and the gap agent together, end to end.
- **Nothing was sent to LangSmith with these suites** (P10-3, P10-8).

### How it is checked

- **Backend tests:** `test_jd_scoring.py` (106 tests), `test_gap_scoring.py` (72), `test_jd_cases.py` (130, with a class that reads the real file), `test_gap_cases.py` (95, the same), `test_run_jd.py` (78) and `test_run_gap.py` (68), with the tests of the index, the upload and the case format counting the two new areas. They try each rule with hand-worked numbers, each check of the loader with a broken case, the split between a failed call and an unreadable answer, each evaluator with a good answer and every way it can be wrong, the suites and the command line with a fake agent (paced, stopped by a rate limit, a hard rule broken, a finding that is not a failure), and how the real agents are built and called with a stand-in (a key is needed, the field is given only for a typed title that names one, the skills come before the certificates, no role family for the gap agent, one agent and one event loop).
- **A perfect answer built from each case's own labels scores perfectly** with the scorer, for all 60 cases, and `python -m evals.run --suite jd_analyzer --size offline --fake` and `--suite skill_gap --size offline --fake` run 30 of 30 with nothing failing.
- **Mutation-checked.** 71 breaks of the JD case format (4 survivors, which got tests), 59 of the gap case format (5 survivors: three got tests and two changed nothing, so the code was simplified; the second round of 61 caught every one), 56 of the JD suite (1 survivor, which got a test) and 56 of the gap suite (3 survivors: one got a test, one guard was redundant and was removed, and one changes nothing: a fallback of `None` or of an empty list that the next line treats alike).
- **The set was checked by reading the code,** not by hand: the loader accepts all 60; `python -m evals.cases --area jd` and `--area gap` print the counts of the tags; `python -m evals.privacy` finds no personal data; `python -m evals.langsmith_upload --dry-run` shows 30 examples for `jd` and 30 for `gap`.
- **Read from the app:** `JDService.create_from_text` calls the analyzer with a role family only when `family_of_title` finds one; the candidate graph calls `SkillGapAgent.analyze(candidate_skills(resume_data), jd_skills)` with no role family; the agents' own code for the fallback, the empty lists and the cut of the priority list.
- **Not checked:** a real run, so no one knows yet how either agent does, whether 30 seconds is right, what a gap call costs in tokens, or whether `partition` and `no_invention` are too strict. A person has not read a single label.

### Limits

- **A label is a model draft's reading of a JD or a candidate.** The test measures the agreement with it (P10-1).
- **A gap case is a short list.** Up to 12 JD skills, so a slice with two cases moves by half with one. Read the slices as a list of cases to look at.
- **`partition` cannot tell a fair answer from a wrong one when the spelling differs.** `K8s` for `Kubernetes` fails it, as the prompt says it should, but the same rule fails a skill written in a way the prompt did not foresee (P10-29).
- **`no_invention` reads words.** A skill with a word that is not in the text is called invented, even if a fair reader would accept it (P10-30). A skill made of words that are all in the text is never called invented, even if it is wrong; `required` and `preferred` catch that as a wrong item.
- **`exact` is strict.** One wrong skill of twelve fails it, and `matching` and `missing` say how much.
- **The licence check looks for words.** A note that says "confirm" and gives no time passes, even if it is bad advice.
- **Two agents, separate suites.** A JD that the analyzer reads badly would give the gap agent the wrong list in the app, and nothing here measures that.
- **A full run of each takes 30 of the day's 50 requests.** Two full runs on one day do not fit (P10-10).

### Manual check

For the person who owns the sets. Write the result of every numbered step as a row in a CSV (columns: step, who, result, note), and write any failure down as a new open item. Run from `backend/`.

1. `python -m evals.cases --area jd` says 30 cases and prints the tags (`must-and-nice` 21, `non-technical` 20, `technical` 10, `clear` 10, `no-distinction` 7, `prose` 4, `no-years` 4, `licence` 4, `borderline` 3, `title-trap` 3, `messy` 2, `safety` 2, `wordy` 1, `no-requirements` 1, `long` 1, `empty-input` 1). `python -m evals.cases --area gap` says 30 cases (`non-technical` 20, `technical` 10, `synonym` 8, `do-not-match` 8, `clear` 7, `licence` 5, `borderline` 3, `none-match` 2, `all-match` 2, `certificate` 2, `long` 1, `safety` 1, `messy` 1). `python -m evals.privacy` finds nothing.
2. `python -m evals.run --suite jd_analyzer --size offline --fake` and `python -m evals.run --suite skill_gap --size offline --fake` each run 30 of 30 cases and say "Complete: no error and no hard rule broken." `echo $?` gives 0 each time, and no `Did not pass` line is printed.
3. `python -m evals.run --suite jd_analyzer --size smoke --dry-run` says 5 cases, 5 model calls, about 2.0 minutes and at most 40 traces; `--suite skill_gap` says 5, 2.0 minutes and at most 35. With `--size full` they say 30 cases, 30 calls, about 14.5 minutes and at most 240 and 210 traces.
4. **Read the labels.** Read the six cases that are a judgement (`jda-007`, `jda-022`, `jda-024`, `gap-005`, `gap-019`, `gap-024`) and at least ten others of each set (include the safety cases and the licence cases). For a JD case, ask: would a careful person give this level, this kind of job, this number of years, and these two lists? For a gap case: is each skill truly matched, or truly missing, and is the spelling the JD's? Write down what you would change. Do not change a published file: note it in the README changelog and make `v2` (Decision 3). Reading every case is the review of P10-1.
5. **Read the names.** Read the company and the person-like details of every JD case, and write down any that is the name of a real organization you know (P10-12).
6. With `GROQ_API_KEY` in `backend/.env`, run `python -m evals.run --suite jd_analyzer --size smoke`. It makes 5 calls 30 seconds apart (about 2 minutes). Write down the exit code, the numbers of the report, any "Did not pass" line, and in the Groq Console how many tokens the 5 calls used. If a rate limit stops the run, write down its text. Do the same for `--suite skill_gap`. This settles whether 30 seconds is right and what a call costs (P10-10). A case that fails a rule is named but not shown: read it in step 7 (P10-24).
7. **Read what came back.** Upload the sets (`python -m evals.langsmith_upload`, then `--check`), read the number on the Usage page, and run the same smoke with `--langsmith --traces-used <that number>` (Decision 4, manual check, steps 5 and 6). Open two cases of each suite and compare the answer with the labels: the lists and the fields of the JD against the text, the split of the gap against the JD's skills and the note on a missing licence. The JD set holds no contact detail, so it does not settle P10-19.
8. Do not change a label or a case to improve a number.

### Steps

| Step | What |
|---|---|
| 1 of 6 | `backend/evals/jd_scoring.py`, `backend/evals/gap_scoring.py` and their tests: the scoring of one parsed JD and one skill-gap answer against labels. **Done 2027-01-01** |
| 2 of 6 | `backend/evals/cases.py`, the 30 JD cases in `backend/evals/datasets/jd/`, and their tests: the case format, its checks, the set, its README and the index. **Done 2027-01-01** |
| 3 of 6 | The gap case format, the 30 gap cases in `backend/evals/datasets/gap/`, and their tests. **Done 2027-01-01** |
| 4 of 6 | `backend/evals/run.py` and `test_run_jd.py`: the `jd_analyzer` suite, the fake analyzer and the registry entry. **Done 2027-01-01** |
| 5 of 6 | `backend/evals/run.py` and `test_run_gap.py`: the `skill_gap` suite, the fake agent and the registry entry. **Done 2027-01-01** |
| 6 of 6 | This page, the changes to Decisions 1, 2 and 4, the open items P10-29 to P10-32, `tracing.md` and the READMEs. **Done 2027-01-01** |

## Decision 9: retrieval evals (Task 9)

**Status:** built 2026-12-31, all 3 steps: the rank measures (`backend/evals/ranking.py`), the six evaluators of the retrieval suite (`backend/evals/run.py`) and this page. **What is not done:** no run with the six evaluators has been read on the owner's computer, so no number of the new measures is recorded (the owner's run of 2026-12-31 came before they were added); nothing is frozen, because the 37 cases are still model drafts (P10-1); the cases have no domain label, so "for each domain" is by collection, role family and tag (P10-21); and no threshold has a number (P10-9). The tracker asked for "Recall@k, P@5, MRR, nDCG, empty-retrieval rate, for each domain", from the Phase 7 golden set (`backend/evals/datasets/knowledge/retrieval.v1.jsonl`).

### The problem

`run_retrieval` scored precision, hit rate, MRR and "expected nothing, got nothing", and the harness (Decision 4) reported only `hit` and `precision`. Three things on the tracker's list were missing: recall@k, nDCG, and the empty answer where results were expected. Two things made the missing ones less simple than they sound:

- **A case does not list every relevant page.** It says a result is relevant if it holds any one of some keywords, or comes from a listed source or domain (`is_relevant`). The number of relevant pages in the knowledge base is not known, so recall as "found divided by all that exist" cannot be computed.
- **The cutoff makes the list short.** The search returns only chunks above a similarity of 0.40, so many cases get one to three chunks and not five.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | Where it lives | **The retrieval suite of the harness reports all of it, and the new measures are in a new file, `evals/ranking.py`.** `metrics.py` and `run_retrieval` are unchanged. | The saved runs and `--compare` of `run_retrieval` keep working, and the report and the LangSmith experiment show the same numbers (Decision 4, choice i). |
| b | The six evaluators | **`hit`, `precision`, `mrr`, `ndcg`, `recall_at_3` and `false_empty`.** None is a hard rule. | They cover the tracker's list, as the next four rows say. |
| c | Recall@k | **1 if a relevant result is among the first k, else 0; its mean over cases is recall@k.** `recall_at_3` is its own evaluator. **`hit` is recall at the case's own `top_k`,** which is 5 unless a case says otherwise, so it is recall@5 for the default search. | Because the number of relevant pages is not known (see above), "a relevant result is there" is the recall that can be computed. Recall@1 is in `ranking.py` and is not an evaluator, because each evaluator is a trace on every case (Decision 2, choice f). |
| d | P@5 and MRR | **`precision` is the share of the returned results that are relevant, over what came back and not over 5.** Returning nothing for a case that expects results counts as 0. **`mrr` is the reciprocal rank of the first relevant result (0 if none), and its mean is the MRR.** | This is how `run_retrieval` has always scored them, so the two agree. |
| e | nDCG | **nDCG@5 with yes-or-no relevance: a gain of 1 divided by log2(rank + 1), compared with the best order of the same returned results.** It is 0 when nothing relevant came back, and 1 when every returned result is relevant. | It measures the order of what came back. A relevant page that was not returned is not in it: recall shows that. |
| f | The empty-retrieval rate | **Two directions, two measures.** Expecting nothing and getting nothing is the pass of `hit` (the "empty correct" of `run_retrieval`). **`false_empty` is 1 when a case that expects results gets nothing back at all, and its mean is the empty-retrieval rate.** Results that are all irrelevant are a miss, not an empty answer. | The first says the search does not invent matches. The second says it does not give up when it should answer. |
| g | Cases that expect nothing | **They have no value for `precision`, `mrr`, `ndcg`, `recall_at_3` or `false_empty`,** so every mean is over the cases that expect results. Only `hit` judges them. | An empty answer is the right one for them, and a 0 would drag every mean down. |
| h | "For each domain" | **By the slices the report already has: split, collection (the tags `interview` and `learning`), role family (`technical` and `non-technical`) and the other tags.** | The cases have no domain field. Only 4 of 37 name a domain in `relevant_domains`. Labelling a domain on each case means reading 37 model drafts first (P10-1), so it is an open item (P10-21). |
| i | Pass rules | **None is hard and none has a number.** The relative rule (not below the frozen baseline by more than a tolerance) is set after the first reviewed run of a frozen set (Decision 1, P10-9). | The labels are drafts. A tolerance on them would measure agreement with a model's guess. |
| j | Cost | **Six evaluators make at most 7 traces for a case: 35 for a smoke run of 5 cases, 259 for a full run of 37** (about 13% of the 2,000 a month). | Every evaluator is budgeted as a trace until P10-8 is settled. |
| k | The server | **No change.** No endpoint (the total stays 36), no database change, no prompt change. | This is tooling for the developer. |

### What it does not do yet

- **No baseline for the new measures** (P10-1, P10-9). The baseline table in the set's README has precision, hit rate and MRR from 2026-11-24.
- **No domain label on the cases** (P10-21).
- **The new measures are not in `run_retrieval`'s table or in its `--save` record.** They are in `python -m evals.run --suite retrieval`.
- **Nothing was sent to a real LangSmith account** (Decision 4, P10-3, P10-8).

### How it is checked

- **Backend tests:** `test_ranking.py` (45 tests) and `test_run.py` (112 tests in the file). They try each measure with hand-worked values (a relevant result at rank 1, 2 and 3; a gap between two relevant results; none; no results), the limits by `k` and by the case's `top_k`, a `k` that is not a whole number of at least 1, the cases that expect nothing, and the report with a perfect search, a search that finds nothing and one that finds only wrong pages.
- **Two checks tie the new code to the old.** Recall at the case's `top_k` equals the `hit` of `score_retrieval` for every pattern of five results, and a relevant result moved up never lowers nDCG (all 32 patterns). The perfect search scores 1 on every measure for all 37 real cases.
- **Mutation-checked.** 28 breaks of `ranking.py`, all caught, and 21 of the evaluators, with 2 survivors that got tests (an MRR that equals precision when only one result is relevant, and an nDCG cut at 3 instead of 5).
- **Cross-checks on the owner's computer on 2026-12-31** (before the new evaluators): `run_retrieval --split dev` and `evals.run` gave the same dev precision (0.81) and the same 27 of 28 hits.
- **Not checked:** a real run with the six evaluators, so the real values of `mrr`, `ndcg`, `recall_at_3` and `false_empty` have not been compared with `run_retrieval`'s MRR; and a real LangSmith account.

### Limits

- **Recall is "any relevant result".** A search that returns one relevant page and misses the other nine scores the same as one that returns all ten.
- **nDCG is close to MRR here.** When the cutoff returns only one or two chunks, there is little order to judge, and a list of results that are all relevant scores 1 however few they are.
- **A slice of a few cases is a few cases.** The `fairness` tag has 4 cases, `empty-input` has 1. A mean over them moves by a quarter or more with one case.
- **The labels are model drafts** (P10-1), so every number here is the agreement with a model's idea of a relevant page. The cutoff of 0.40 was chosen on the same cases (`knowledge/README.md`).
- **`recall_at_3` for a case with a `top_k` below 3** is recall at that `top_k`.

### Manual check

For the person who owns the set. Write the result of every numbered step as a row in a CSV (columns: step, who, result, note), and write any failure down as a new open item. Run from `backend/`.

1. `python -m evals.run --suite retrieval --size offline --fake`. The report has six blocks: `hit` (37 passed), and `precision`, `mrr`, `ndcg` and `recall_at_3` with `mean 1` on the line `all`, and `false_empty` with `mean 0`.
2. With ChromaDB running, `python -m evals.run --suite retrieval --size offline`. Read `all` and each slice of each block. Write down which slices are lowest (on 2026-12-31 the `messy` and `borderline` tags were the weakest for precision).
3. **Compare with the older runner.** `python -m evals.run_retrieval --split dev` prints precision, hit rate and MRR by group. The `mrr` and `precision` means on the line `split:dev` of the new report must match its `all` line to two decimals, and `hit` must pass the same cases (27 of 28 on 2026-12-31). If they differ, write down both.
4. **Check one case in LangSmith.** After the smoke experiment of Decision 4 (manual check, step 6), open any case. The report does not print values for single cases, but the feedback does. Compare its six values with what `python -m evals.run_retrieval --verbose` printed for the same case: `precision` is `relevant` divided by `returned`; `mrr`, `ndcg` and `recall_at_3` are 1 when the first chunk is relevant; `false_empty` is 0 unless `returned` is 0.
5. **Check the empty-retrieval rate.** The case `ret-034` (the query `k8s`) returns nothing, and 31 of the 37 cases expect results, so `false_empty` should print `mean 0.0323` on the line `all` while nothing else changes. If the number is higher, write down which other case came back empty and read it.
6. Do not change a label or a case to improve a number. If a label looks wrong, write it in the set's README changelog and make `v2` (Decision 3).

### Steps

| Step | What |
|---|---|
| 1 of 3 | `backend/evals/ranking.py` and `test_ranking.py`: recall@k, nDCG and the false-empty check. **Done 2026-12-31** |
| 2 of 3 | `backend/evals/run.py` and `test_run.py`: the four new evaluators of the retrieval suite. **Done 2026-12-31** |
| 3 of 3 | This page, the changes to Decisions 1, 2 and 4, the open item P10-21 and the knowledge README. **Done 2026-12-31** |

## Open items

| # | Item | When it matters |
|---|---|---|
| P10-1 | **Nothing is frozen.** The calibration, fairness, resume, retrieval, roadmap and voice sets (209 cases) are `model-draft`, so `freeze` refuses them. A person has to read each case, change its `source` to `reviewed-draft` or `hand-written`, and only then freeze it. The `ats` (20), `jd` (30) and `gap` (30) sets are model drafts too. The skills set (156 cases, `hand-written`) can be frozen now with `python -m evals.freeze --file skills/mapping.v1.jsonl`; the owner decides when. | Before the first baseline is trusted (Task 19), and before the CI gate (Task 17) |
| P10-2 | **Freezing is a manual step.** Nothing reminds the owner to freeze a set after its first reviewed run. The set's README says a version is published after review, but the date is not written anywhere. | When a baseline file is first added to a set |
| P10-3 | **`--check`, the upload and the experiment send (Task 4) were never run against real LangSmith.** They are tested with a fake client. The first real run (manual check, steps 4 to 8) may find a difference in what the real client returns, for example in the metadata. | The first time a key is set |
| P10-4 | **Closed 2026-12-31 (Task 6):** "synthetic data only" is now a check for the part a pattern can find (Decision 6). What it cannot find is P10-12. | Closed |
| P10-5 | **The skills set is not copied to LangSmith,** because it has its own format and the upload copies the six areas of `cases.py`. Whether it should be (so the mapper can be evaluated there) is open. Task 8 left it out on purpose (Decision 8, choice n). | If the mapper is ever to be evaluated as an experiment |
| P10-6 | **The check ignores LangSmith's own split field.** It compares the `split` in the metadata, which the upload writes. A split changed by hand in LangSmith's screen is not noticed. | If splits are ever edited in LangSmith |
| P10-7 | **The free-plan limits of Groq are not settled.** The page shows one table for the Free and the Developer plan and does not say which one it describes. One copy of the page gives 10 requests a minute and 100 a day for `openai/gpt-oss-120b`; another copy and other sites give 30 and 1,000. Both agree on 8,000 tokens a minute and 200,000 a day. The plan assumes 100 a day. | Before the first real run (manual check, step 1) |
| P10-8 | **What LangSmith counts for an experiment is not known.** One trace for each case is the lower bound. The evaluators are sent as runs of their own to the project `evaluators`, so each is probably a trace too (Decision 2 budgets it that way), and the runs of an experiment may be at extended retention on the free plan. Only the Usage page can say. | The first experiment run (Decision 2, manual check, steps 3 and 4) |
| P10-9 | **No pass threshold has a number.** Tolerances are set after the first reviewed run of each frozen set, and the hard rules are listed in the task that builds the suite. | Task 19, and each suite task |
| P10-10 | **The size of a smoke run (about 25 model calls in all suites; 5 cases for a suite unless it says otherwise), the three failed cases in a row that end a run, and the share of the day for evals (half) are starting guesses, and so are the 60 seconds between the calls of the resume parser suite (one call is 4,000 to 5,000 tokens against 8,000 a minute; a full run of 39 calls is 156,000 to 195,000 of the 200,000 tokens of a day, so two full runs in a day do not fit) and the 30 seconds between the calls of the ATS suite (a call is about 3,000 tokens; a full run of 43 calls is about 130,000 tokens, and 43 of the 50 requests a day that evals may use) and the 30 seconds of the JD analyzer and skill-gap suites (a JD call is about 3,000 to 3,800 tokens, a full run of 30 calls is 90,000 to 114,000 tokens and 30 of the 50 requests; the size of a gap call is not known).** The harness counts cases, model calls and pauses before a run, but not tokens. | The first real run of the resume parser suite (Decision 5, manual check, step 6), of the ATS suite (Decision 7, manual check, step 6) and of the JD and gap suites (Decision 8, manual check, step 6) |
| P10-11 | **The judge model is not chosen.** It must differ from `openai/gpt-oss-120b`, have a quota of its own, and be one that Groq keeps (models are retired every few months). | Task 16, and the model-swap check of Task 19 |
| P10-12 | **A real name or a true story cannot be found by a pattern.** The rules (names are made up, never the name of someone we know or a public figure) and the manual check are the only protection. | The review of the resume set (Decision 5, manual check, step 5); the 40 names were invented, and nothing has read them against real people yet |
| P10-13 | **The scan reads dataset files only.** The ratings sheet, the recordings, the run results and the README files are not scanned. The first three are ignored by git. | If a set grows a new kind of file |
| P10-14 | **The reserved phone ranges are for the US and the UK.** A resume written for India needs a fictional number, and no range is reserved for it. The 40 resumes of Task 5 use the reserved US numbers whatever the place, so the parser has not been tried on a number in the Indian form. The choice (for example a form that cannot be dialled) is made when the first Indian resumes are written. | A resume set for India |
| P10-15 | **Rule g is built but not seen working.** The harness sends only through a client with the anonymizer and refuses one without, and it traces nothing outside `evaluate()`; tests pin both. Whether the real SDK sends masked text, including in the model calls under the target (P10-19), is for the first real experiment to show. | The first experiment sent (Decision 4, manual check, step 6) |
| P10-16 | **`EVAL_PROJECT` and `require_eval_project` are still unused.** Task 4 starts no trace outside `evaluate()`, so nothing needs them. They stay, with their tests, until Task 17 or 18 shows a need; if none does, delete them. | Task 17 or Task 18 |
| P10-17 | **Built, not yet seen.** While `evaluate()` runs, the SDK's git function is replaced so that only the commit, the branch and the dirty flag are sent (the author's name and email were written into every experiment's metadata). Tests pin it, and one checks that the pinned SDK reads git through the module we replace. The metadata of a real experiment still has to be looked at once. | The first experiment sent (Decision 4, manual check, step 6) |
| P10-18 | **Handled in code, still true of the SDK.** The pinned `evaluate()` has no `tags` and no way to turn off the tracing of evaluators, and it sends evaluator runs even when tracing is off. Tags are on the target function's runs, and every evaluator is budgeted as a trace. A test fails if a newer SDK adds `tags`, so this is read again. A newer SDK has the switch, but needs a newer `langchain-core`. | Any upgrade of LangChain |
| P10-19 | **Do the model calls under the target go through the anonymizer? Read from source, not run.** In `langchain-core 0.3.17` a LangChain call made inside a traced function takes the client of the parent run, and `evaluate()` runs the target with tracing on and with the client we give it, so the child runs should use the anonymizing client. The retrieval suite uses no LangChain, so nothing has exercised it. The `resume_parser` suite is the first that can (its input holds an email address and the parser is a LangChain chain), but has not been sent. | The first `resume_parser` experiment sent (Decision 5, manual check, step 7) |
| P10-20 | **The SDK copies environment variables into the metadata.** Variables that start with `LANGCHAIN_` or `LANGSMITH_` are added to a run's metadata, except the key, the endpoint, the project and any name with key, secret or token in it. Nothing private is expected in such a variable, but metadata cannot be masked. | If someone puts free text in a `LANGSMITH_*` or `LANGCHAIN_*` variable |
| P10-21 | **The retrieval cases have no domain label.** "For each domain" is by collection, role family and tag, because only 4 of 37 cases name a domain (`relevant_domains`). A label on every case (backend, design, product, and so on) means a person reading the 37 cases first. | When the set is reviewed (P10-1), or when a slice by knowledge-base domain is wanted |
| P10-22 | **The years of a resume whose last job is still held depend on today's date, and the parser does not know it.** The prompt asks for the years "to today", but the model has no clock, so it estimates from what it last learned. The two cases with a job that ends in "Present" (res-022 and res-037) have wide ranges (10 to 14 and 6 to 10 years), and the true value grows each month, so the range needs moving from time to time. The fix may be in the app (giving the prompt today's date), which is not an eval task. | The first real run: read the two cases |
| P10-23 | **The privacy scan reads a month range written with dashes as a phone number.** `2022-03 - 2026-08` is twelve digits joined by dashes and spaces, and `evals.privacy` finds a phone in it. The resume set writes "2022-03 to 2026-08" to avoid it, so no case tests a range written the other way. A fix is a change to `privacy.py` and its tests (Decision 6). | A set that needs that form of range |
| P10-24 | **A local run of the resume parser, ATS, JD analyzer and skill-gap suites does not show what the agent returned.** The report names the cases that failed a rule (`Did not pass skills (3): res-005, ...`) but not the answer or the note of the score ("recall 0.67"); the other suites have a runner for that (`run_retrieval --verbose`). Only a run sent to LangSmith shows the answer. A `--verbose` option of `evals.run`, or a `run_resume` that prints each failing case, is a small separate step (it would serve all four suites). | The first real run |
| P10-25 | **The truncation of a very long text is not in the set.** The parser cuts a text at 50,000 characters. A resume of that size is about 12,000 tokens, more than the 8,000 a minute of the free plan, so the case cannot run, and the loader refuses a text of more than 12,000 characters. The cut is covered only by the parser's own unit tests. | If the plan changes, or the limit is raised |
| P10-26 | **The feedback of the ATS agent has no model judge.** The tracker asked for "feedback quality by a judge". `answer_rules` checks only the shape (no empty or repeated advice, one recommendation that names a missing skill, no layout advice for a typed profile). Whether a recommendation helps needs a judge that was compared with people first (Decision 1). | Task 16 and P10-11 |
| P10-27 | **Two gaps in the ATS labels.** A synonym ("Postgres" for "PostgreSQL") is not matched by a label, so whether the agent credits one is not measured. And the rubric says nothing about a JD with no minimum number of years, so `ats-018` has a wide range for the years and the agent's choice is a finding and not a fault. The second may be a prompt question and not an eval one. | The review of the set (P10-1); a prompt change |
| P10-28 | **The app never gives the ATS agent a role family.** `CandidateGraph.run_ats_check` and `_ats_check` call `analyze(resume_data, jd_data)`, so the agent's short note on the field (`family_hint`) is never used by a candidate, and the suite does not try it. If the route starts passing it, `build_analyze` in `evals/run.py` should pass `case.input.role_family` too (one line, and the cases already have the label). Whether it should be passed is a product question, not an eval one. | If the route or the graph changes |
| P10-29 | **The `partition` rule of the gap suite is hard and strict about the JD's spelling.** The prompt says to answer in the JD's words, so `K8s` for `Kubernetes` is a fault, and so is any skill written in a way the prompt did not foresee. If the first real runs show that most failures are spelling and the lists are otherwise right, the spelling part can become a measure and the hard rule can keep only "every skill in one list and no skill the JD does not name". Whether it should is decided after reading the run. | The first real run of the gap suite (Decision 8, manual check, steps 6 and 7) |
| P10-30 | **Labels and rules that may be wrong in the JD and gap sets.** Six cases have labels that are a judgement and were marked `borderline`: `jda-007`, `jda-022`, `jda-024`, `gap-005`, `gap-019` (a certificate "CPA" against a "CPA licence") and `gap-024`. Read them first. And `no_invention`, a hard rule of the JD suite, calls a returned skill invented when one of its words is not in the text (unless it is a labelled skill or one in `skills_also_ok`), so a fair paraphrase ("Version control" for "git") would break a hard rule. If a real run shows that, widen `skills_also_ok` in a new version or make the check a measure. | The review of the sets (P10-1); the first real run of the JD suite |
| P10-31 | **The app never gives the skill-gap agent a role family.** The candidate graph calls `analyze(candidate_skills(resume_data), jd_skills)`, so the agent's note on the field (`family_hint`) is never used by a candidate, and the gap suite does not try it (the JD analyzer gets one only when the typed title names a field, and the suite follows that). If the route starts passing it, `build_gap_analyze` in `evals/run.py` should pass `case.input.role_family` too (one line; the cases already have the label). Whether it should be passed is a product question, not an eval one (as P10-28). | If the route or the graph changes |
| P10-32 | **Which missing skills matter most is not scored.** `priority_missing` is checked only for being part of `missing_skills`, without a repeat and at most five. Its order, and whether the skills in it are the right ones, is a judgement that needs a judge that was compared with people first (Decision 1, P10-11). | Task 16 and P10-11 |

## Changelog

| Date | Change |
|---|---|
| 2026-12-30 | First version: Decision 3 (dataset tooling, Task 3, all 4 steps): the freeze tool and manifest, the datasets index and its test, the read-only `--check`, and open items P10-1 to P10-6. Added the page to the README |
| 2026-12-31 | Added Decision 1 (the evaluation strategy, Task 1): three kinds of pass rule, the suite table, the three sizes of run, the budget on the free plans, and open items P10-7 to P10-11. Status line, glance table and intro updated |
| 2026-12-31 | Added Decision 6 (the eval data privacy rules, Task 6, all 3 steps): the rules, the scan (`evals/privacy.py`) and where it runs, the reserved values, the harness rule, and the manual check. Closed P10-4, added P10-12 to P10-15. Decision 3 brought up to date (freezing also refuses personal data) |
| 2026-12-31 | Added Decision 2 (the LangSmith conventions and the trace budget for experiments, Task 2, both steps): the naming and labelling rules, the budget check, what one pass costs, and the manual check that settles P10-8. Found by reading the pinned SDK: each experiment is its own project, evaluator runs go to `evaluators`, and the SDK adds the commit author's name and email. Added P10-16 to P10-18, narrowed P10-8. Decision 6 rule g corrected (no staging project). `tracing.md` corrected |
| 2026-12-31 | Added Decision 4 (the eval harness, Task 4, all 4 steps): the core, the experiment sender, the `evals.run` command and the retrieval suite, the choices, and the manual check. Decisions 1, 2 and 6 brought up to date (the harness exists; the client is built by the harness; the checks are named). Changed P10-3, P10-10 and P10-15 to P10-18, added P10-19 (read from source: the child runs use the parent's client) and P10-20 (the SDK copies `LANGCHAIN_*` and `LANGSMITH_*` variables into the metadata) |
| 2026-12-31 | Added Decision 9 (the retrieval evals, Task 9, all 3 steps): recall@k, nDCG and the empty-retrieval rate in `evals/ranking.py`, the six evaluators of the retrieval suite, the choices, the limits and the manual check. Decision 4 and the manual checks of Decisions 2 and 4 brought up to date (six evaluators, at most 259 traces for a full run, 35 for a smoke run). Added P10-21 (no domain label on the cases) |
| 2027-01-01 | Added Decision 5 (the resume parser evals, Task 5, all 4 steps): the scoring, the case format and 40 resumes, the `resume_parser` suite with two hard rules and five measures, the split between a failed call and an unreadable answer, the choices, the limits and the manual check. Decisions 1 to 4 brought up to date (the suite exists; seven sets; the resume set in the pass costs, which are now 375 traces). Added P10-22 to P10-25, and changed P10-1, P10-5, P10-10, P10-12, P10-14 and P10-19 |
| 2027-01-01 | Added Decision 7 (the ATS scoring evals, Task 7, all 4 steps): the scoring, the case format and 20 cases, the `ats` suite with two hard rules and four measures (`monotonic`, `stable` and `answer_rules` among them), the `calls_for` addition to the harness, the choices, the limits and the manual check. Decisions 1, 2 and 4 brought up to date (the ATS row, a pass of all sets is 395 traces, the registry has three suites). Widened P10-10 and P10-24, added P10-26 (no judge of the feedback), P10-27 (synonyms, and no minimum number of years) and P10-28 (the app gives the ATS agent no role family) |
| 2027-01-01 | Added Decision 8 (the skill-gap and JD analyzer evals, Task 8, all 6 steps): the scoring of a parsed JD and of a skill-gap answer, the JD and gap case formats with 30 cases each, the `jd_analyzer` suite (two hard rules, five measures) and the `skill_gap` suite (two hard rules, four measures), the choices, the limits and the manual check. Decisions 1, 2 and 4 brought up to date (row 8 of the suite table, a pass of all sets is 455 traces, the registry has five suites). Changed P10-1, P10-5, P10-10 and P10-24, added P10-29 (the spelling rule of the gap suite), P10-30 (labels to read first, and a strict `no_invention`), P10-31 (the app gives the skill-gap agent no role family) and P10-32 (the priority order is not scored) |