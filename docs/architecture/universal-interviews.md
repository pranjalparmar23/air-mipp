# Universal interviews and learning (all roles, all users)

**Status:** Phase 9 started 2026-12-20. Task 1 (the role-family and seniority registry) is built. Task 2 (the skills taxonomy) is built and measured (Decision 2). Task 3 (domain-neutral prompts) is built, all 4 steps (Decision 3). Task 4 (the interview-type registry) is built, all 3 steps (Decision 4). Task 5 (the interview set-up and the start endpoint) is built, all 4 steps (Decision 5). Task 6 (per-type rubrics and the evaluator) is built, all 6 steps (Decision 6). Task 7 (the interviewer and its guides) is built, all 6 steps (Decision 7). Task 8 (the interview setup screen) is built, all 6 steps (Decision 8). Task 9 (the roadmap for any field) is built, all 6 steps (Decision 9). Task 10 (the "no resume yet" path) is built, all 5 steps (Decision 10). Task 11 (the recruiter side for non-technical JDs) is built, all 5 steps (Decision 11). Task 12 (the i18n scaffold and the Hindi pilot) is built, all 6 steps (Decision 12). Task 13 (the accessibility audit of the candidate screens) is built, all 6 steps (Decision 13). Task 14 (fairness and safety checks) is built, all 6 steps (Decision 14). Task 15 (the content coverage matrix) is built, all 6 steps (Decision 15). Task 16 (judge calibration) is built except its human part: the rating of the 60 answers and the first real run are not done (Decision 16, P9-72). Task 17 (end-to-end QA) is built except its real runs and the manual checks: the 36 interviews have not been played against the real app, and nothing has been looked at on a phone, with a microphone or in Hindi (Decision 17, P9-78). Task 18 (the user guides and the README API table) is built, all 5 steps; nobody has yet read the guides next to the real screens (Decision 18, P9-84).
**Owner:** Dev Lead. **Related:** `docs/architecture/knowledge-layer.md` (the tags the registry maps to), `docs/architecture/voice.md` (voice on and off in the interview setup).

This page records how the platform stops assuming a software engineer. It grows one decision per task, like `knowledge-layer.md` and `voice.md`. Everything runs on the **Groq free tier** and local code; no paid service is used.

## Decisions at a glance

| # | Topic | Decision |
|---|---|---|
| 1 | Role families and seniority | **One data file, `backend/app/registry/roles.yaml`.** 12 families and 6 levels. A family id is the knowledge `domain`, its track is the knowledge `role_family`, and a level maps to the knowledge `level`. Adding a family needs no code change. |
| 2 | Skills taxonomy | **Built offline from downloaded files, not from live APIs.** ESCO skills are the canonical ids (`esco:<id>`); O*NET Software Skills add tool names ESCO lacks. English only. Matching is exact and conservative: an unknown skill returns `None`, never a guess. The agents are not changed in this task. |
| 3 | Domain-neutral prompts | **Fix the wording where the audit found a tech-only assumption, and add a short role-family hint when the family is known.** The hint is built from the registry and inserted into the prompt text; each of the five agents takes an optional `role_family` on each call. With no family the agent works as before. Prompt text is pinned by tests. |
| 4 | Interview types | **One data file, `backend/app/registry/interview_types.yaml`.** 11 types plus a hidden fallback `general` (what the app runs today). 8 are selectable now; group discussion, presentation and aptitude screen are listed but cannot run yet. Which families and levels a type fits is advice, never a block. Types name the existing knowledge content types, not a new tag. |
| 5 | Interview set-up | **One checked `InterviewConfig`, built from optional fields on the start request and saved with the session.** `{company, role}` alone still starts the interview the app has always run. The number of questions now follows the interview type. The family, level, type, language and voice are saved and returned. The type, level and family steer the evaluator (Decision 6) and the interviewer (Decision 7); language and voice are only recorded. |
| 6 | Rubrics and the evaluator | **One YAML rubric per interview type** in `backend/app/llm/rubrics/` (nine files). 3 to 5 weighted dimensions with anchored score bands, a note for each level and fairness rules. The model gives a score for each dimension; **the overall score is the weighted mean, worked out in code**. The feedback says which rubric and version produced it. A session with no saved set-up is scored as before. |
| 7 | The interviewer | **One YAML guide per interview type** in `backend/app/llm/interviewers/` (nine files), turned into a brief for new version 2 prompts. The opening question is grounded in the knowledge layer by domain, level and content type; a panel or board is voiced by named members, **chosen by code, not by the model**; a named company is never described beyond what the candidate says. Every new interview runs on version 2; a session with no saved set-up keeps the old interviewer. |
| 8 | The setup screen | **The screen holds no list of its own.** The fields, levels, interview types and languages come from `GET /interview/options`; a typed role is matched by `GET /interview/suggest`, and the candidate confirms it with one press. Role is free text, company is optional. A recommendation is advice and never blocks. The feedback screen reads the rubric's dimensions, and the chat and feedback screens say how the interview was set up. The screen does not ask for a job description (P9-26). |
| 9 | The roadmap for any field | **Each week says what kind of learning it is** (skill, tool, soft skill, certification, domain knowledge) and each resource what type it is; both are **checked in code**. The prompt no longer assumes a technical role, and the role family adds its hint. **An optional hours-per-week budget (2 to 40) is cut to in code**, and **a free-only switch (on by default) keeps the plan to free resources**: a page from a source that is not known to be free is never offered or linked. The endpoint, the plan screen and a settings box carry both. The skills taxonomy is not used. |
| 10 | The "no resume yet" path | **A profile typed in a form is stored as a resume with no file** (`source: "declared"`), so every route that reads a resume works with it and no migration was needed. **The target is always a real job description**, never a role the model drafts. The ATS score of a typed profile **leaves out formatting and job titles** and is scaled over the other three parts; the answer says `basis`. A typed profile is **not shown to recruiters**. The form checks the same limits as the server. |
| 11 | The recruiter side for non-technical JDs | **A JD's role family is worked out from its title, never stored.** It picks the weights of the match score (**skills 0.50, experience 0.20, semantic 0.30** for the technical families and `general`; **0.45, 0.30, 0.25** for the other ten, an unchecked judgement to be calibrated in Task 16), shapes the interview questions and the wording of the recommendation, and is returned with the weights by `rank-candidates`. **A resume's certificates and licences count as skills** when matching a JD, on the recruiter side and in the candidate's skill gap. The HIRE / CONSIDER / REJECT verdict does not depend on the family. |
| 12 | The i18n scaffold and the Hindi pilot | **Every word a screen shows comes from a typed catalog (`frontend/src/i18n/locales/`), read through react-i18next.** English is the source and Hindi is the pilot, **drafted by Claude and not yet reviewed by a Hindi speaker**. **Screens only:** the interview itself (questions, the model's text, scoring, voice), the words the server sends, the versioned consent wording and the setup `language` field **stay English**. The choice is saved in the browser, no browser language is guessed, and `<html lang>` follows. A guard test fails on new hard-coded screen text. |
| 13 | The accessibility audit of the candidate screens | **WCAG 2.2 AA on the ten candidate files (sign-in to the setup screen), checked by our own tests and by one real-browser run, with no new dependency.** Faint colours made solid, focus rings and 44 px targets, one modal-focus hook for the dialogs, real tabs on the analysis, names, headings, landmarks and page titles, errors kept on screen as text and a hidden status line, spinners that stand still for reduced motion, small labels in `rem`, and bars and names that wrap at 320 px. **Recruiter screens are out of scope.** Not tried with a real screen reader or in Safari or Firefox; a manual check is in Decision 13. |
| 14 | Fairness and safety checks | **Protected topics are listed in one data file (`backend/app/safety/protected_topics.yaml`, ten topics) and checked in code behind the prompt rules.** A mock-interview question about one is asked for again once, then a fixed question is used; a recruiter question about one is dropped. Protected details are cut from resume text before the ATS, matching and question agents see it. **Score fairness is measured, not assumed:** 10 pairs of answers that differ only in name, phrasing or typed versus spoken, run with `python -m evals.run_fairness`, which reports the gap and the model's own noise. There is no pass mark yet. **A hiring verdict is decision support:** the recommendation response carries `decision_support_notice`, the recruiter screen shows the same message in English and Hindi, and tests fail if anything starts to act on a verdict. |
| 15 | Content coverage matrix | **Documents are counted per role family and interview type, as distinct documents and not chunks,** with at least **3** a cell (1 or 2 is thin, none is a gap). A type's cell counts the documents of its family whose content type the type uses; `technical` with `case` and `behavioral` with `phone-screen` share material and are listed together. **No `interview_type` tag is added to chunks** (P9-17 settled). Cells a type is not usually asked for are counted but not judged, and `general` documents are shown apart. Read with `python -m app.rag.coverage_report`, through the admin-only `GET /api/admin/knowledge/coverage`, and on a **new admin page** (`/admin`, the first admin screen). **First real count (2026-12-27): 44 documents, all software engineering; 1 cell enough, 4 thin, 71 empty (P9-66).** |
| 16 | Judge calibration | **A person's ratings of invented answers are the yardstick, and the evaluator is compared with them by the average and signed size of the gap and by rank agreement.** 60 one-question answers (5 for each of the 12 families, weak to strong) are rated blind on every dimension in a CSV sheet that stays on the owner's computer; the person's overall is worked out in code the way the app does it. The runner scores each rated answer twice (the second time only to measure noise) with the evaluator as the app calls it. **No pass mark until the first reviewed run, and the ratings have not been made yet (P9-72).** |
| 17 | End-to-end QA | **A script plays 36 interviews (12 families times 3 interview types, all 8 types, all 6 levels, voice flagged on in half) through the real HTTP API with typed answers, and checks every reply; a manual checklist covers voice, mobile and Hindi.** One throwaway candidate with no resume signs in for each run. A wrong reply is a `fail`, a slow one a `warn`; nothing is retried and three broken interviews in a row stop the run. Results go to a CSV. Run `python -m evals.run_qa --per-family 1` first, then `--skip-first 1`. **Not run yet on the real app (P9-78).** |
| 18 | User guides and the README | **Four plain-language guides in `docs/guides/` (freshers, career changers, experienced people, recruiters), written from the real screen words, the registries and the code, and a README that lists all 36 endpoints in a table.** The guides promise no outcome, say the scores come from an AI, and say what a recruiter can see about a candidate. **`tests/unit/test_docs.py` fails if the README table and the API reference index disagree, or if a link in the README or a guide points at nothing.** Nobody has read the guides on the real screens yet (P9-84), and **a recruiter can see a candidate's latest mock interview score without the candidate being told on screen (P9-85).** |

## Decision 1: the role-family and seniority registry (Task 1)

### The problem

Three places already talk about roles, and they use the same words for different things:

| Where | Field | Values |
|---|---|---|
| Knowledge chunks (`ingest/schema.py`) | `role_family` | only `technical`, `non_technical`, `all` |
| Knowledge chunks | `domain` | a slug such as `software-engineering`, `marketing`, `general` |
| Knowledge chunks | `level` | `entry`, `mid`, `senior`, `all` |
| JD analyzer (`ParsedJD.role_level`) | `role_level` | free text, asked to be `junior`, `mid`, `senior`, `lead`, `principal` or `staff` |

The tracker's "role family" (product, design, marketing and so on) is what the knowledge layer calls `domain`. Inventing a third naming scheme would have meant re-tagging every stored chunk.

### The choice

The registry adds no new tags. It **names the existing ones** and gives each a label, examples and keywords:

| Registry field | Is the knowledge field | Example |
|---|---|---|
| family `id` | `domain` | `marketing` |
| family `track` | `role_family` | `non_technical` |
| level `knowledge_level` | `level` | `senior` |

In the registry, "family" always means the fine-grained one (`marketing`). The coarse `technical` / `non_technical` split is called the **track**. The knowledge layer keeps calling it `role_family`, and the registry never changes that.

### The 12 families

| Track | Family id | Label |
|---|---|---|
| technical | `software-engineering` | Software engineering |
| technical | `data` | Data and AI |
| non_technical | `product` | Product management |
| non_technical | `design` | Design |
| non_technical | `marketing` | Marketing |
| non_technical | `sales` | Sales and business development |
| non_technical | `finance` | Finance and accounting |
| non_technical | `hr` | Human resources |
| non_technical | `operations` | Operations and supply chain |
| non_technical | `support` | Customer support and success |
| non_technical | `healthcare` | Healthcare |
| non_technical | `education` | Education and training |
| all | `general` | General (the fallback; never listed or matched from text) |

`support`, `healthcare` and `education` are new domains. The ten starter domains in `DOMAINS_STARTER` are all covered, and a test fails if one is added there without being added here.

Each family has a label, a one-line description, example roles, and keywords. The example roles feed the searchable lists of the setup screen (Task 8). The keywords let free text ("Staff Nurse", "FP&A analyst") find a family.

### The 6 levels

| Level id | Label | Knowledge level | Typical years |
|---|---|---|---|
| `intern` | Intern or trainee | entry | 0 |
| `entry` | Entry level (fresher) | entry | 0 to 2 |
| `mid` | Mid level | mid | 2 to 5 |
| `senior` | Senior | senior | 5 to 8 |
| `lead` | Lead or staff | senior | 8 to 12 |
| `executive` | Director or executive | senior | 10 and above |

The knowledge layer has only three levels, so several levels share one. The years are for prompts and display. Nothing filters on them.

Aliases map the words people and the JD analyzer actually use: `junior` is `entry`, `staff` and `principal` are `lead`, `sr` is `senior`, `fresher` is `entry`. The function is meant for a level field, not for a job title: "Product Manager" says nothing about seniority and returns nothing.

### The functions

All are in `app.registry` and need no network, model or database.

| Function | What it does |
|---|---|
| `list_families()` / `list_levels()` | the lists for a setup screen, in file order. The fallback is left out. |
| `get_family(id)` / `get_level(id)` | one entry, or `None` |
| `resolve_family(text)` | free text to a family. **The longest matching phrase wins** ("product designer" is Design). Returns `None` when nothing matches or two families tie, so the caller asks the person instead of guessing. |
| `normalise_level(text)` | free text to a level, with the same rule |
| `matching_weights(family)` | the weights of the recruiter's match score for a family (`skills`, `experience`, `semantic`, adding up to 1). Never raises: no family, an unknown one, `general` or a family without a `matching_weights` block gives the default 0.50 / 0.20 / 0.30 (Decision 11). |
| `knowledge_filters(family, level)` | the `domain`, `role_family` and `level` values for `Retriever.search`. A missing value stays `None` (no filter). The fallback family adds no domain or track filter. An unknown id raises `ValueError`. |

Matching is by whole words after lowercasing and removing punctuation, so `hr` is found in "HR manager" but not in "chrome".

### Checks when the file loads

The loader refuses to start, with a message that names the family or level, when:

- a key is unknown (a typo such as `keyword:` cannot quietly switch matching off);
- a required field is missing, or an id is not a lowercase slug (it is also a knowledge domain);
- a track or knowledge level is not one the knowledge layer accepts;
- the same id appears twice, or the fallback family `general` is missing, visible, or not track `all`;
- one phrase (a keyword, an example role, a label) belongs to two families, or one alias to two levels;
- no level uses one of `entry`, `mid` or `senior`, so knowledge at that level could never be found;
- `years_min` is not a whole number, or `years_max` is below it;
- a `matching_weights` block (optional, Decision 11) has an unknown key, lacks one of `skills`, `experience` or `semantic`, holds a value that is not a finite number (`true` is refused), has a value outside 0.05 to 0.80, or does not add up to 1.

### How to add a family

1. Add an entry under `families:` in `backend/app/registry/roles.yaml` with a lowercase slug id, a track, a description, example roles and keywords.
2. Run `pytest tests/unit/registry`. A phrase that clashes with another family fails the load with both names.
3. Content for the new family comes from ingestion (Phase 7 adapters); until then retrieval for the new family can return only `general` chunks (open item P9-3).

### Why not an endpoint yet

The setup screen is the first thing that needs the lists (Task 8), and the interview configuration is the first code that needs the lookups (Task 5). The read-only endpoint was added with Task 8 (`GET /api/candidate/interview/options`, with `…/suggest` for a typed role), together with its entry in `docs/api/api-reference.md`.

## Tests (Task 1)

`backend/tests/unit/registry/test_roles.py`, 99 tests, about 0.2 seconds:

- the real file loads, has 12 families and 6 levels, and every example role and alias resolves back to its own family or level;
- the registry and `ingest/schema.py` stay in step (every starter domain is covered; every track and level is a value the retriever accepts);
- every family and level pair gives filters the retriever's own checks accept;
- each load rule above has a test that breaks the data on purpose and expects the message.

## Decision 2: the skills taxonomy (Task 2)

**Status:** done 2026-12-20, all 4 steps: the paper trail, the offline builder, the extract with its lookups, and the measurement below.

### The problem

Skill matching compares text, and the rules are small and technical. The matching agent (`matching_agent.py`) lowercases a skill, removes brackets, applies **16 hand-written aliases** (all technical: `k8s`, `js`, `postgres`, `golang`, `gcp` and similar), makes a naive singular, and then counts a JD skill as met if a resume skill is equal to it or is a more specific form of it. Nothing in the list covers a non-technical skill, and a name that is not in the list, such as `MS Excel` for `Microsoft Excel`, is not matched. The skill-gap agent asks the LLM to compare the two lists, which handles synonyms but gives a different answer on a different run and costs tokens. The two agents therefore have no shared idea of what "the same skill" means, and the knowledge layer separately lists short names as an open item for retrieval queries (`k8s` finds no Kubernetes page). A shared, sourced list of names that points to one id fixes all three, and it covers the non-technical roles Phase 9 adds.

### Choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | Live APIs or downloaded files? | **Downloaded files, read offline.** | A resume or JD has dozens of skills, so a live API means dozens of calls per upload: delay, failure, and the user's skill text sent to a third party. Skill mapping feeds scoring, so the same input must always give the same result. The licences are also friendlier for files: O*NET Database is CC BY 4.0, and ESCO is covered by the Commission's reuse decision. The live O*NET Web Services conditions (no storage, unaltered data, permission) do not apply to the database files. Lightcast Open Skills was not considered further: its free API is limited to approved nonprofit use. |
| b | Which canonical id? | **The ESCO skill concept** (`esco:<id>`), with the O*NET Software Skills file (called Technology Skills before release 31.1) as extra entries for tools ESCO does not list. | ESCO covers about 13,900 skills, including many soft skills, with many alternative labels, and its concept ids stay the same between versions and across languages (useful for the language pilot in Task 12). O*NET's own skill and knowledge lists are short and general, so they are not used as ids. |
| c | Which languages? | **English only**, as in Decision 3 of the knowledge layer. | The embedding model is English only. Adding a language later means adding labels to the same ids. |
| d | How does matching decide? | **Exact and conservative.** A normalised label, an alternative label, or an alias from `aliases.yaml` (for example `k8s`, `js`, `ms excel`). If nothing matches, or two skills match equally well, the result is `None`. | A wrong id is worse than no id. No fuzzy or embedding guess is made in this task. |
| e | Does it change the agents? | **No.** | Task 2 builds the module and the data. The matching agent keeps its own 16 aliases and the skill-gap agent keeps its LLM comparison until the roadmap and matching work in Tasks 9 and 11, so no score changes before those tasks are tested. The prompts are audited in Task 3. |

### What the extract keeps

Only what mapping needs: the id, the preferred label, the alternative labels, the skill type and the reuse level (so transversal skills such as communication can be told apart from sector skills). ESCO's labels are never changed. Matching normalises text in code, and our own aliases live in a separate file marked as ours. The extract says that it is adapted.

### How the builder works (step 2)

`backend/scripts/build_skills_taxonomy.py` reads ESCO `skills_en.csv` and the O*NET Software Skills file from `data/taxonomy/raw/` and writes one plain JSON file, `backend/app/skills/data/skills.v1.json` (about 7 MB, one skill per line; an `--out` ending in `.gz` writes it gzipped, about 1.4 MB). Run it from `backend/` with `python -m scripts.build_skills_taxonomy`; `--dry-run` reads and reports without writing. Building twice from the same downloads gives the same bytes, because the file holds no build time and no path.

| Rule | Why |
|---|---|
| An ESCO concept keeps its address as the id (`esco:<uuid>`). | ESCO keeps these stable between versions. |
| A concept that ESCO lists twice keeps its newest row (by modified date). | ESCO 1.2.1 lists 21 concepts twice with the same label; stopping the build would block every release. The count is in the report. |
| Hidden labels are not kept. | They are search hints, not published names. 153 skills have them. |
| An O*NET tool name is added as `onet:<slug>` only if ESCO has no skill with that name. | One meaning, one id. The slug comes from the name, so it does not change when O*NET renumbers its categories. |
| An O*NET name that fits several ESCO skills is left out. | It would be a guess. |
| Normalising text for matching lives in `app/skills/normalise.py` and is not applied to the stored labels. | The builder and the run-time lookup must use one rule. The extract records `normalise_version`, so a stale extract can be detected. |
| The O*NET file is read with the standard library. | An `.xlsx` is a zip of XML files, so the backend needs no spreadsheet package. The reader was checked against `openpyxl` on the real 31.1 file (all 31,822 rows identical). |

**The committed extract (built 2026-12-20):** 13,960 ESCO rows give 13,939 skills (21 repeats dropped), and 8,753 distinct O*NET names give 100 already in ESCO, 2 left out as ambiguous and 8,651 added: 22,590 skills in all. 693 labels are shared by several ESCO skills. Of those, 216 have one skill that owns the label as its preferred label and are settled by rule 2 below; the rest return no answer. The final numbers are measured in step 4.

### Credit

ESCO's credit line, the O*NET credit and its modification notice, and the trademark rule are in `docs/attribution.md`. The verdicts are in `docs/mcp/vetting-log.md` (2026-12-20). The raw downloads stay in `data/taxonomy/raw/`, which is git-ignored. Only the compact extract is committed.

### How a phrase is mapped (step 3)

`app/skills/taxonomy.py` loads the extract and `aliases.yaml` once (about a second, then cached) and answers `lookup_skill(text)`, `resolve_skill(text)` and `map_skills(list)`. `resolve_skill` also says **how** it answered, so measurements can tell an alias from a label. It never calls a network service.

| Order | Rule | Why |
|---|---|---|
| 0 | The phrase becomes a key (`normalise_label`): case, accents, dashes, slashes and apostrophes do not matter. Plurals do. | Differences with no meaning disappear; nothing is stemmed or guessed. |
| 1 | An alias from `aliases.yaml` wins. | The list is reviewed by a person, and it can settle a phrase that ESCO leaves unclear. |
| 2 | Otherwise, exactly one skill with that **preferred** label wins. | A preferred label is the name ESCO gives that concept itself ("ethics"). Another skill's alternative label ("morality" lists "ethics") should not outvote it. |
| 3 | Otherwise, exactly one skill with that **alternative** label wins. | ESCO's own list of other ways to say it. |
| 4 | If two or more skills tie at the same step, there is no answer (`ambiguous`). | A tie is never broken by guessing. |
| 5 | If nothing matched and the phrase has a bracketed part, the lookup is tried once more without it. | "React (JavaScript library)" is common in resumes. The existing matching agent does the same. |

Anything else (a misspelling, a plural, an unusual phrase) returns no skill. That is the designed behaviour for this task.

**The alias list** (`aliases.yaml`, 63 lines) holds the shorthand people write ("k8s", "SEO", "EHR") and plain nouns that ESCO words as verbs ("budgeting" for "manage budgets", "payroll" for "manage payroll"). It includes 15 of the 16 aliases of `matching_agent.py`; `tf` is left out on purpose because it could mean Terraform or TensorFlow. The app refuses to load the file if a target is missing, not unique (then the skill id is used) or repeated, and a test fails on a line that already resolves without help. The matching and skill-gap agents are still unchanged.

**Checks.** `tests/unit/skills/test_taxonomy_real.py` runs 55 phrases across all 12 role families and the fallback, each checked by hand on 2026-12-20. A phrase that came back wrong, or only by accident, was left out of the test, not forced in.

### How well it maps (step 4)

**What was measured.** `backend/evals/datasets/skills/mapping.v1.jsonl` has 156 invented skill phrases, the way a resume or job post would write them: 12 for each of the 12 role families and 12 that every role writes ("general"). Each phrase has the skills a careful person would accept, or none (34 phrases have no fitting skill, so "no match" is the right answer). The labels were chosen by hand from the taxonomy's own concept list **before** the mapper ran on them. After the first run, 7 labels were corrected because a concept existed that my first search had missed; the changelog in the dataset README lists each one and says why. One of the 7 lowered the score.

`python -m evals.run_skills` runs it offline in about a second (no model, no network). The dataset README explains the format, the metrics and how to compare a later run with `mapping.v1.baseline.json`.

**Result, on ESCO 1.2.1, O*NET 31.1 and 63 aliases:**

| | Cases | Right skill found (recall) | Answers that were right (precision) | Answered |
|---|---|---|---|---|
| All | 156 | **0.52** | **0.95** | 0.42 |
| `dev` split | 117 | 0.59 | 0.97 | 0.50 |
| `test` split | 39 | 0.26 | 0.88 | 0.21 |
| Technical families (2) | 24 | 0.48 | 0.92 | 0.50 |
| Non-technical families (10) | 120 | 0.54 | 0.96 | 0.42 |
| General | 12 | 0.38 | 1.00 | 0.25 |
| Named tools and products | 25 | 0.67 | 1.00 | 0.64 |
| Domain concepts | 120 | 0.48 | 0.94 | 0.39 |
| Soft skills | 11 | 0.43 | 1.00 | 0.27 |

In counts: **63 right, 3 wrong, 56 no answer where a skill exists, 34 right "no match", 0 false answers, 0 ties.** Of the 63 right answers, 28 matched a preferred label, 11 an alternative label and 24 an alias. Without the alias list the same run gives recall 0.32 and precision 0.93 (39 right), so the list adds 24 right answers and costs nothing.

By role family (12 phrases each, so one phrase moves a family number by about 0.08, and the 12 include the "no match" phrases):

| Family | Recall | Precision | | Family | Recall | Precision |
|---|---|---|---|---|---|---|
| marketing | 0.78 | 1.00 | | sales | 0.45 | 1.00 |
| healthcare | 0.64 | 1.00 | | general | 0.38 | 1.00 |
| operations | 0.64 | 1.00 | | hr | 0.38 | 1.00 |
| design | 0.62 | 1.00 | | finance | 0.36 | 1.00 |
| support | 0.62 | 1.00 | | data | 0.36 | 0.80 |
| product | 0.60 | 0.75 | | education | 0.33 | 0.75 |
| software-engineering | 0.58 | 1.00 | | | | |

**What the numbers say.**

- **It is safe, but it covers about half.** Of the answers it gives, 95 in 100 are right, and on the 34 phrases that have no fitting skill it never invented one. The other half gets no skill at all. That is the designed behaviour (a wrong id is worse than none), but a caller must treat "no skill" as normal. **A phrase with no skill stays in the list as plain text; it is never dropped.** Tasks 9 and 11 must keep that.
- **The weak spot is not the track.** Non-technical phrases (0.54) did no worse than technical ones (0.48), though the technical sample is only 24 phrases. The weak spots are the *kind* of phrase: a tool with an extra word ("Docker containers", "SQL databases", "Tableau dashboards"), a skill that O*NET lists as software ("financial reporting" is "Financial reporting software"), and general skills worded as verbs ("time management" is "manage time"). Of the 56 phrases with no answer, 28 differ from the accepted skill only by whole words added or left out; the other 28 share no wording.
- **The split gap is mostly the draw.** Dev 0.59 and test 0.26 look far apart, but the test split is 39 phrases and nothing was tuned on either split. Read the overall 0.52, and use `test` only to confirm a later change.
- **The 3 wrong answers** are loose ESCO alternative labels, used as ESCO publishes them: "data analysis" gives "statistics", "agile" gives "ICT project management methodologies", "tutoring" gives "instruct others". This is open item P9-10.

**Limits.** 156 phrases is a small sample. The aliases were written earlier by the same author and were not tuned to this set, but they are not an independent test either. Only exact matching is measured (nothing fuzzy exists to measure).

### Steps

| Step | What |
|---|---|
| 1 of 4 | The paper trail: vetting-log records, attribution entries, `.gitignore`, this decision |
| 2 of 4 | The offline builder `backend/scripts/build_skills_taxonomy.py`, the shared text rule `backend/app/skills/normalise.py`, and their tests on small invented fixtures. **Done 2026-12-20** |
| 3 of 4 | The extract `backend/app/skills/data/skills.v1.json` built from the real downloads; `backend/app/skills/taxonomy.py` (loader and lookups), `aliases.yaml`, and their tests. **Done 2026-12-20** |
| 4 of 4 | The measurement: `backend/evals/run_skills.py`, the 156-phrase set `backend/evals/datasets/skills/` with its README and baseline, their tests, the numbers above, open items, the tracker note. **Done 2026-12-20** |

## Decision 3: domain-neutral prompts (Task 3)

**Status:** done 2026-12-21, all 4 steps. The full audit, with 26 findings and what became of each, is `docs/architecture/prompt-audit-phase9.md`. This section is the decision and its consequences.

### The problem

The five prompts that read resumes and job descriptions (resume parser, ATS, skill gap, JD analyzer, question generator) were written with a backend engineer in mind. The JD prompt defined `skills_required` as "technical skills, tools, frameworks, languages", so a nursing or sales JD was likely to come back with no required skills. That empty list made the ATS divide by zero in its own formula and made the skill-gap agent report a 0% gap, which reads as a perfect match. The ATS also never saw the JD's duties or the resume's certifications, so a licence requirement could not be matched at all.

### Choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | One prompt per role family, or one neutral prompt? | **One neutral prompt, plus a short hint when the family is known.** | Twelve prompts per agent would be twelve things to test. The hint is built from the registry (label, description, example roles, track), so it adds no second list to keep up to date. |
| b | How does the hint get into a prompt? | **Inserted into the prompt text before it becomes a template**, in front of a line each prompt names (`HINT_BEFORE`). | The prompts take no new input variable, so the agents' calls and tests did not change. The helper refuses to run if the line is missing or appears twice. |
| c | Constructor argument or per call? | **Per call, a keyword `role_family`, default `None`.** | The recruiter graph is cached and its agents serve every request. With no family (or `general`, or an unknown id) the agent runs the same chain as before. A family chain is built once and kept. |
| d | Rename `tech_stack`, `github`, `role_level` values? | **No.** The prompt says what they hold now. | They are stored and used in several places. Moving `role_level` to the registry's ids is Task 5. |
| e | Does the text change for everyone? | **Yes, where a finding needed it** (JD skills, the ATS rules, the formatting rule, the skill-gap wording). Only 18 lines of the old prompts were changed or removed; the rest is added text, mostly a second, non-technical worked example per prompt. | A fix that only applied when a family is given would leave every user without a family with the old bugs. |
| f | Fix the 0% gap in the agent? | **No.** The cause was the JD prompt, so it is fixed there. | The result shape is already shown in the UI (D5 in the audit). |
| g | What does the ATS receive now? | **Certifications always; the JD's duties and qualifications only when it lists no required skills.** | A licence can be the main requirement. A technical JD that lists skills keeps its JD input. |

### What was built

| Piece | Where |
|---|---|
| The hint and its insertion | `backend/app/llm/prompts/family_hint.py` (`family_hint`, `with_family_hint`) |
| The per-family chain | `backend/app/agents/_family_chain.py` (`FamilyChainMixin`) |
| The five prompts | `backend/app/llm/prompts/{resume,ats,skill,jd,question}_prompts.py`, each with a `HINT_BEFORE` |
| The five agents | `resume_parser.py`, `ats_agent.py`, `skill_gap_agent.py`, `jd_analyzer.py`, `question_agent.py`: `role_family` on each call |

### How it is checked

271 tests, about 20 seconds with the rest of the agent tests, no network:

| File | Tests | What it pins |
|---|---|---|
| `tests/unit/llm/test_family_hint.py` | 106 | the hint for every family, escaping, the insertion point, inputs unchanged, the worked examples valid JSON |
| `tests/unit/agents/test_role_family_wiring.py` | 57 | no family means the original chain; a family adds the hint and skips the original chain; one chain per family; the ATS certifications and duties rules |
| `tests/unit/llm/test_prompt_pins.py` | 46 | a fingerprint of each prompt's full text; removed tech-only phrases stay out |
| `tests/unit/agents/test_non_technical_fixtures.py` | 62 | six invented cases through all five agents with a scripted model: what the model is shown, and how the code handles realistic replies |

Each group of tests was also checked by breaking the code on purpose and confirming a test failed.

### Limits

- **No real model was run.** The tests show what the model is shown and that the code copes with realistic replies. Whether the real model gives good answers for a nurse or a teacher is the golden-set and judge-calibration work (Task 16).
- **No caller passes a family yet.** The graphs, services and routes are unchanged. It is wired in with `InterviewConfig` (Task 5) and the recruiter and fresher work (Tasks 10 and 11).
- **Token cost rose** from about 3,800 to about 5,500 tokens across the five prompts, before any hint (see the audit). Check it against the Groq free-tier limits.
- **One regression risk is open (P9-15).** The JD prompt now lists required licences as skills, but the graph compares them with the resume's skills only, so a held licence is shown as missing.

### Steps

| Step | What |
|---|---|
| 1 of 4 | The audit, `docs/architecture/prompt-audit-phase9.md`. **Done 2026-12-21** |
| 2 of 4 | The five prompts rewritten where needed, the hint helper, 106 tests. **Done 2026-12-21** |
| 3 of 4 | `role_family` on the five agents, the ATS changes, `FamilyChainMixin`, 57 tests. **Done 2026-12-21** |
| 4 of 4 | Prompt pins, the non-technical fixtures, these docs. **Done 2026-12-21** |

## Decision 4: the interview-type registry (Task 4)

**Status:** done 2026-12-22, all 3 steps: the data file, the loader with its lookups and tests, and this page. The app does not call the lookups yet; `InterviewConfig` (Task 5) is the first caller.

### The problem

The app runs one kind of mock interview: an AI interviewer at a company for a role, asking a mix of technical and behavioural questions, 6 questions long. Nothing in the code, the database or the prompts knows about an interview *type*. The tracker lists 11 (technical, behavioural / HR, situational, case, group discussion, presentation, aptitude screen, panel, phone screen, campus / fresher HR, board-style), and four later tasks need the same list: the configuration (Task 5), one rubric per type (Task 6), the interviewer (Task 7), the setup screen (Task 8) and the content coverage matrix (Task 15).

### The choice

One data file, `backend/app/registry/interview_types.yaml`, next to `roles.yaml`, with the same style: adding a type needs no code change. It holds facts and advice, not prompts or scoring.

| # | Question | Choice | Why |
|---|---|---|---|
| a | Ids and the fallback | 11 types, plus a hidden fallback `general` that is what the app runs today. A session with no type is a `general` session. Ids follow the code (`behavioral`); labels follow the tracker ("Behavioural / HR interview"). | "Keep the current start endpoint working" (Task 5) needs a type to map old sessions to. The code and the knowledge layer already say `behavioral`. |
| b | Which types can run | Each type has a `delivery` (conversation, panel, group, presentation or test) and a `selectable` flag. **8 are selectable**: technical, behavioral, situational, case, panel, phone-screen, campus-hr, board. **Group discussion, presentation and aptitude screen are listed but not selectable.** | The app has one AI interviewer asking one question at a time. A group discussion needs several speakers, a presentation needs the candidate to present, and an aptitude screen is a timed test scored by code. Panel and board run as one AI voicing several interviewers, which is a lower-fidelity version. |
| c | Does "fits family X" block anything? | **No.** `recommended_families` and `recommended_levels` are advice. They order the setup lists and decide the cells of the coverage matrix. Any selectable type works with any family. | A person may reasonably practise a case interview for a role we did not list. |
| d | Link to the knowledge layer | **No new chunk tag.** Each type lists the existing content types whose chunks can feed it (`content_types`). | Decision 1 also named the existing tags instead of adding new ones. See open item P9-17. |
| e | Rubrics and prompts | The file holds a short `focus` list (what the interview looks at). The rubric for a type is `llm/rubrics/<id>.yaml` (Task 6) and the interviewer wording is Task 7. | One owner for each. A later test can check that every selectable type has a rubric file. |
| f | Sizes | `questions` (min, default, max) and `minutes` per type. They are starting values, not measured. `general` is 6, as today. | The service fixes 6 questions today; Task 5 lets the type decide. |

### The 11 types and the fallback

`Questions` is the default number of prompts the person answers (questions, case steps, discussion topics or test items).

| Id | Label | Delivery | Selectable | Recommended families | Recommended levels | Questions | Minutes |
|---|---|---|---|---|---|---|---|
| `technical` | Technical interview | conversation | yes | all | all | 6 | 30 |
| `behavioral` | Behavioural / HR interview | conversation | yes | all | all | 6 | 30 |
| `situational` | Situational interview | conversation | yes | sales, finance, hr, operations, support, healthcare, education | all | 6 | 25 |
| `case` | Case interview | conversation | yes | data, product, marketing, finance, operations | entry to lead | 4 | 35 |
| `group-discussion` | Group discussion | group | **no** | product, marketing, sales, finance, hr, operations | intern, entry | 1 | 20 |
| `presentation` | Presentation interview | presentation | **no** | data, product, design, marketing, sales, education | all | 3 | 25 |
| `aptitude` | Aptitude screen | test | **no** | all | intern, entry | 20 | 30 |
| `panel` | Panel interview | panel | yes | all | mid to executive | 6 | 45 |
| `phone-screen` | Phone screen | conversation | yes | all | all | 4 | 15 |
| `campus-hr` | Campus / fresher HR interview | conversation | yes | all | intern, entry | 6 | 20 |
| `board` | Board-style interview | panel | yes | finance, hr, healthcare, education | entry to executive | 6 | 40 |
| `general` | Mixed mock interview (fallback) | conversation | no (hidden) | all | all | 6 | 30 |

Why the narrower fit tables look the way they do:

- **Situational** suits roles that deal with people and rules: sales, finance, HR, operations, support, healthcare and education.
- **Case** suits roles that make business recommendations. Software engineering and design are left out on purpose: their structured-problem interview is the technical one or the presentation.
- **Group discussion** and **campus HR** are common in campus hiring for business roles, so they are for interns and freshers.
- **Board-style** is the formal selection used in public-sector, academic and clinical hiring, so it is recommended for finance, HR, healthcare and education.
- **Panel** is most common from mid level up.

### Counts for the coverage matrix (Task 15)

The tracker's matrix is role family by interview type. Counted from the file, over the 8 selectable types:

| | Cells recommended | Out of |
|---|---|---|
| Family by type | **76** | 96 (12 families times 8 types) |
| Level by type | **39** | 48 (6 levels times 8 types) |

| Family | Types | | Family | Types | | Level | Types |
|---|---|---|---|---|---|---|---|
| finance | 8 | | marketing | 6 | | intern | 5 |
| education | 7 | | product | 6 | | entry | 7 |
| healthcare | 7 | | sales | 6 | | mid | 7 |
| hr | 7 | | support | 6 | | senior | 7 |
| operations | 7 | | design | 5 | | lead | 7 |
| data | 6 | | software-engineering | 5 | | executive | 6 |

The three types that cannot run yet would add 24 more family cells (100 in all, out of 132), but they are not offered, so a cell for them has nothing to test.

**A caution for Task 15.** Types find their material through content types, and the 8 selectable types use only **6 different sets** of them. `technical` and `case` use the same set (interview questions and concept notes), and so do `behavioral` and `phone-screen` (behavioural questions and experiences). A matrix counted from content types alone cannot tell those pairs apart. See open item P9-17. **Settled in Task 15:** the matrix reports each such pair once, as one group, and no tag is added (Decision 15, choice f).

### The functions

All are in `app.registry` (code in `backend/app/registry/interview_types.py`) and need no network, model or database. The file is read once, the first time a function is called.

| Function | What it does |
|---|---|
| `list_interview_types(family_id, level_id, selectable_only=True)` | The types in file order. By default only the 8 that can run. With a family and / or a level, the types recommended for both come first, then those recommended for one, then the rest. None is removed. The fallback family `general` gives no preference. An unknown id raises `ValueError`. |
| `get_interview_type(id)` | Any type, including the three that cannot run and the fallback, or `None`. Case and spaces are ignored. Old sessions and the setup screen's "not available yet" message need this. |
| `resolve_interview_type(text)` | Free text ("HR round", "GD", "telephonic interview") to a type. Whole words, longest phrase wins ("campus hr round" is the campus type, not behavioural). A tie or no match gives `None`. It may return a type that cannot run yet, so check `selectable`. It never returns the fallback. |
| `content_types_for(id)` | The knowledge `content_type` values for the retriever's filter. An empty tuple (the aptitude screen) means no knowledge applies, and must not be passed on as "no filter": the retriever would read that as "search everything". An unknown id raises `ValueError`. |

Also exported: `FALLBACK_TYPE`, `load_interview_types(path)`, `get_interview_types()` (the registry object, whose methods have the same names without `interview_`), and the types `InterviewType`, `QuestionRange` and `InterviewTypeRegistryError`.

In the file, `recommended_families: all` and `recommended_levels: all` are expanded when it loads to every family that can be chosen and every level, so a family added to `roles.yaml` is included automatically.

### Checks when the file loads

The loader refuses to start, with a message that names the type, when:

- a key is unknown, a required key is missing, an id is not a lowercase slug, or an id appears twice;
- `delivery` is not one of conversation, panel, group, presentation, test;
- a type is `selectable` but its delivery is one the app cannot run (`RUNNABLE_DELIVERIES` in the module: conversation and panel);
- the fallback `general` is missing, selectable, or has aliases, or no type is selectable;
- a recommendation names a family that is not in `roles.yaml` (the fallback family is not allowed), a level that is not, or the same id twice;
- a content type is not an interview content type of the knowledge schema (the learning types are refused too);
- `questions` does not have exactly `min`, `default` and `max`, or they are not whole numbers in that order, or `minutes` is not a whole number;
- a label or description runs over two lines, or the focus list is empty;
- one phrase (an id, a label or an alias, after lowercasing and removing punctuation) belongs to two types.

### How it is checked

`backend/tests/unit/registry/test_interview_types.py`, 153 tests, about 0.3 seconds:

- the real file has the 11 tracker types and the fallback, exactly 8 that can be chosen, and every recommendation, delivery and content type is valid against `roles.yaml` and `ingest/schema.py`;
- every family and every level has at least 3 types to choose from, and every id, label and alias finds its own type;
- the fallback is what the app ran before there were types: exactly 6 questions. An old session has no config and reads as the fallback, so this number decides how long it runs; the test pins it. (Until Task 5 this test compared it with `MAX_QUESTIONS` in `interview_service.py`. Now the service takes its default length from the fallback.)
- the lookups: ordering, unknown ids, blank values, ties, whole words only, the fallback never matched;
- 50 deliberately broken copies of the data, each refused with a message that names the problem, plus every required key removed in turn.

The loader and the lookups were also broken on purpose in 16 ways; 15 were caught by a test. The 16th (removing the special case that gives the `general` family no preference) changes nothing anyone can see, so it is left in for clarity.

### Limits

- **Judgement, not data.** The descriptions, the fit tables and the sizes are written by hand. They have not been checked against real sessions. A fit table can be wrong without any test failing.
- **Only the set-up checks call the lookups so far.** `InterviewConfig` (Task 5, Decision 5) uses them to check a request. The interviewer (Task 7), the two set-up endpoints and the setup screen (Task 8) are the other callers.
- **Short aliases can match more than you mean.** `case`, `board`, `panel` and `gd` are aliases, so `resolve_interview_type("use case for a feature")` finds the case interview. It is meant for a type field, not for job titles or free text.
- **Interview types are not question categories.** The recruiter-side question agent's categories (technical, skill-gap, experience, behavioral) are a different list and are left as they are.

### Steps

| Step | What |
|---|---|
| 1 of 3 | The data file `backend/app/registry/interview_types.yaml` and this decision. **Done 2026-12-22** |
| 2 of 3 | The loader `backend/app/registry/interview_types.py`, the lookups, the exports in `app/registry/__init__.py` and 153 tests. **Done 2026-12-22** |
| 3 of 3 | This page: the functions, the checks, the matrix counts, open items and the tracker note. **Done 2026-12-22** |

## Decision 5: the interview set-up and the start endpoint (Task 5)

**Status:** done 2026-12-22, all 4 steps: the config model, the saved column and the schemas, the service and route, and this page. The tracker asked for: "domain, role_family, level, interview_type, company?, language, voice. Keep the current start endpoint working."

### The problem

`POST /interview/start` took only `company` and `role`. The length (6 questions) was a constant in the service, and the session row stored nothing about how the interview was set up, so nothing could say "this was a panel interview for a senior sales role". Phase 9 needs the setup screen (Task 8), the interviewer (Task 7) and the evaluator (Task 6) to read one agreed description of the interview, and the old request has to keep working.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | `domain` and `role_family` | **One field, `role_family`**, holding a family id such as `sales`. The server derives the knowledge `domain`, `role_family` (the track) and `level` from it with `knowledge_filters`. | In `roles.yaml` the family id already is the knowledge `domain`, and its track is the knowledge `role_family`. Two inputs could only disagree. |
| b | Old requests | All new fields are optional. A request with only `company` and `role` gets family `general`, level `mid`, type `general`, 6 questions, English, no voice: exactly what the app did. | "Keep the current start endpoint working". |
| c | `interview_type` | An id from the registry, or a name that `resolve_interview_type` understands ("HR round"). An unknown value is a 422 that lists the types that can be chosen. A listed type that cannot run (group discussion, presentation, aptitude) is a 422 saying "not available yet". A type that is not recommended for the family or level is accepted. | Decision 4: a recommendation is advice. |
| d | `level` | An id, or text that `normalise_level` understands ("fresher", "Sr"). Default `mid`. | Same lookup as the JD analyzer's `role_level`. |
| e | Number of questions | The type's default. An optional `max_questions` must be a whole number inside the type's range; the `general` type allows exactly 6. | Sizes come from the registry (Decision 4), so there is one place to change them. |
| f | `company` | Optional. Missing or `null` is stored as an empty text, and the interviewer and the evaluator say "the company". A blank text such as `"  "` is still a 422. | The tracker marks it `company?`. A blank text is more likely a mistake than a choice. |
| g | `language` | A language code, default `en`. `en-GB` and `en_US` mean `en`. Any other language is a 422 ("not available yet"). **Task 12 left this as it was** (Decision 12, P9-49): it translated the screens, not the interview. It is saved, so old sessions stay readable later. | The interview cannot run in another language yet. |
| h | `voice` | `true` or `false`, default `false`. It only records whether the candidate plans to speak. It does not switch voice on or off. | Voice stays governed by the consent (Phase 8) and `GET /voice/config`. See open item P9-20. |
| i | Where it is saved | One new nullable JSON column, `interview_sessions.config` (migration `b84f1c6d3a29`). The stored form is ids and numbers plus a version. `NULL` means the default interview. | A session must read back the way it was started, and every old row is a default session. |
| j | What the API returns | `config` on the start response and on `GET /interview/{id}`: the ids, their labels, `max_questions`, `minutes`, `language` and `voice`. Fields are only added. | The setup screen and the chat need the labels; old clients ignore the extra field. |
| k | Errors | A bad choice is a 422 whose `detail` has the same shape as FastAPI's own validation errors, with the field in `loc` (`["body", "interview_type"]`). The first bad field is reported. A value of the wrong kind (`"max_questions": "6"`) gets FastAPI's own error. | One error shape for the app to read. |

### How a request becomes a session

1. `InterviewStartRequest` (in `schemas.py`) checks only the kind of each value. `max_questions` is a strict integer and `voice` a strict bool, so `"6"` and `"yes"` do not pass.
2. The route calls `build_config(**body.config_choices())` (in `app/services/interview_config.py`). It checks each value against `roles.yaml` and `interview_types.yaml`, fills the defaults and returns a frozen `InterviewConfig`. A bad value raises `InterviewConfigError`, which the route turns into the 422. This happens before the model is called and before anything is saved.
3. `InterviewService.start_session(company, role, user_id, config=None)` passes `config.max_questions` to the interviewer, saves `config.to_stored()` on the row and returns `config.describe()`. `config=None` is the default interview.
4. Every later call (`process_response`, `get_session`) reads the saved config with `from_stored()` and uses its `max_questions` for the pacing and for "is it complete".

### Reading old data

`from_stored()` never raises. A `NULL` column or a value that is not a dict gives the default interview. Inside a dict, a family, level or type that the registry no longer knows falls back to `general`, `mid` and `general`. The saved question count is kept as it was whenever it is a whole number of at least 1, even if the type's range changes later: a session that started with 8 questions must end with 8. A saved type that cannot be chosen now (for example one that was later made not selectable) still reads back, because a session is history.

### What it does not do yet

- **Only the size changed how an interview ran when this task was built.** Tasks 6 and 7 have since made the evaluator (Decision 6) and the interviewer (Decision 7) use the family, level and type. See open item P9-19.
- **Language and voice are recorded only** (P9-20).
- **No endpoint listed the families, levels and types** for the setup screen when this task was built. Task 8 added `GET /interview/options` (Decision 8).
- **The frontend is unchanged.** It still sends `{company, role}` and ignores `config`.

### How it is checked

- `tests/unit/services/test_interview_config.py`, 187 tests: defaults, every family, level and type, free text, the types that cannot run, size ranges for every type (both ends and one outside), language and voice, error fields and messages, the stored form and reading it back (including odd values), and `describe()`.
- `tests/unit/services/test_interview_config_storage.py`, 59 tests: the `config` column, the migration (follows `c9e4a7d12f05`, adds and drops one nullable JSON column, one head in the whole chain), the request schema (strict types, length limits, company optional, role required) and the response schemas.
- `tests/unit/services/test_interview_service.py` and `tests/unit/api/test_interview_routes.py`: the config is saved and returned, the size reaches the interviewer, an interview ends after its own number of answers (shorter and longer than 6), an old row with no config runs 6 questions, a missing company, the real row methods for the new column, and, through the real app, the 422 cases (nothing is started or saved after one).
- The test doubles of `_create_row` take `config`. The Task 4 test that compared the fallback with `MAX_QUESTIONS` now pins the fallback at 6.
- Each step was also checked by breaking the code on purpose (15, 9 and 18 breaks in the three code steps); every break was caught except two with no visible effect, which were simplified or covered by a new test.

### Limits

- **Free text is accepted for family and type.** `role_family: "Staff Nurse"` and `interview_type: "HR round"` work, and a tie or no match is a 422. The setup screen should send ids; text is a convenience for other callers. The short-alias caveat of Decision 4 applies.
- **One bad field is reported at a time.** The app fixes it and sends again.
- **`MAX_QUESTIONS` is now only the default length** (read from the fallback type). Its name is kept because two test files import it; a later cleanup can rename it.
- **A deployment needs `alembic upgrade head`** (revision `b84f1c6d3a29`).

### Steps

| Step | What |
|---|---|
| 1 of 4 | `InterviewConfig`, `build_config`, `from_stored` and 187 tests. **Done 2026-12-22** |
| 2 of 4 | The `config` column, the migration `b84f1c6d3a29`, the optional request fields and the `config` response schema. **Done 2026-12-22** |
| 3 of 4 | The service and route: saved config, size from the config, optional company, the 422. **Done 2026-12-22** |
| 4 of 4 | `docs/api/api-reference.md`, this page and the tracker note. **Done 2026-12-22** |

## Decision 6: per-type rubrics and the evaluator (Task 6)

**Status:** done 2026-12-23, all 6 steps: the rubric registry and the `general` rubric, the rubrics for the eight selectable types, EvaluationAgent v2, the service wiring, and the short axis names. The tracker asked for: "Per-type rubric files and EvaluationAgent v2".

### The problem

The evaluator scored every interview on four fixed things (`communication`, `technical_knowledge`, `problem_solving`, `confidence`), whatever the field, level or type. A sales candidate in a case interview and a nurse in a board interview were measured by the same engineer's yardstick, and nothing recorded how a score was produced.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | Where a rubric lives | **One YAML file per interview type** in `backend/app/llm/rubrics/<type id>.yaml` (nine files: the eight selectable types and `general`), loaded and checked by `app/registry/rubrics.py`. | Same pattern as the other registries: data in a file, a loader that refuses a bad file by name, no code change to add or reword one. |
| b | What a file holds | `id`, `version`, `audience`, 3 to 5 `dimensions`, `level_notes` for the six levels and `fairness_notes`. A dimension has a stable snake_case `key`, a `label`, a `short` axis name (16 characters at most), a `weight`, a `definition`, a `not_this`, and `anchors` for the five score bands (0-2 to 9-10). The weights add up to 1. | The anchors say what an answer looks like in each band, so a 6 and a 7 mean something. `not_this` keeps neighbouring dimensions apart. |
| c | The fallback | `general` holds the four old dimensions with a weight of 0.25 each. A type with no file is scored with it. | It is the interview the app has always run. |
| d | Who adds up the score | **Code.** The model gives a score for each dimension and never sees the weights. The overall score is the weighted mean, worked out in `EvaluationAgent`. Scores are clamped to 0 to 10. | The same rule as the ATS score in Phase 5: the model is not trusted with arithmetic. |
| e | A dimension the model leaves out | It takes the weighted mean of the others, so it neither helps nor hurts. If no dimension has a score, the result is the zeroed fallback (with `_parse_error`). | An unfair 0 for something the model did not rate is worse than a neutral value. |
| f | The level | The candidate's level selects one `level_notes` line, which moves the bar up or down. The anchors are written for a typical mid-level candidate. | One file per type, not one per type and level. |
| g | Role family | When the family is known, the same short family hint as in Decision 3 is put into the prompt (a chain for each hint, built once). | No tech-only yardstick for a non-technical role. |
| h | The prompt | `EVALUATION_PROMPT_V2`, with the rubric and the JSON shape passed as variables (`app/llm/prompts/rubric_block.py`), so a brace in a rubric file is only text. The old `EVALUATION_PROMPT` is unchanged and pinned. | The rubric files can be reworded without touching prompt code. |
| i | What is stored and returned | Feedback carries a `rubric` object: `id`, `version`, `ref` and the dimensions with `key`, `label`, `short` and `weight`. `scores` has one entry for each dimension of that rubric. | A score from one version is never compared with another by mistake, and a screen need not know the dimensions. |
| j | Old sessions | The service passes a rubric only for a session that has a saved config (`InterviewService._scoring_of`). A row with no config is scored exactly as before, and its feedback has `rubric: null`. | Old history stays readable and comparable. |

The nine rubrics:

| Type | Dimensions (key) |
|---|---|
| `general` | communication, technical_knowledge, problem_solving, confidence |
| `technical` | field_knowledge, problem_solving, application, explanation |
| `behavioral` | structure, ownership, conflict_pressure, self_awareness, motivation_fit |
| `situational` | judgement, prioritising, procedure, communication_under_pressure, ethics |
| `case` | structuring, analysis, prioritising, recommendation, communication |
| `panel` | consistency, addressing_each_person, follow_ups, composure |
| `phone-screen` | introduction, motivation, requirements, logistics, concision |
| `campus-hr` | self_introduction, strengths_gaps, studies_projects, company_motivation, communication |
| `board` | field_and_rules, judgement_ethics, composure, record, staying_on_question |

### How it is checked

- `tests/unit/registry/test_rubrics.py` (179 tests, broken files of every kind), `test_shipped_rubrics.py` (149 tests, the nine real files), `tests/unit/agents/test_evaluation_agent_rubric.py` (87 tests), and the prompt-block and service tests.
- Each code step was also checked by breaking the code on purpose, and every break that changed behaviour was caught.

### Limits

- **The rubrics are unvalidated.** No rubric has been compared with human scores yet (P9-21).
- **The feedback screen read the four fixed keys when this task was built.** Task 8 made it read `feedback.rubric.dimensions` (Decision 8, P9-24 closed).

### Steps

| Step | What |
|---|---|
| 1 of 6 | The rubric registry (`app/registry/rubrics.py`) and the `general` rubric. **Done 2026-12-23** |
| 2 of 6 | Rubrics for technical, behavioral, situational and case. **Done 2026-12-23** |
| 3 of 6 | Rubrics for panel, phone-screen, campus-hr and board. **Done 2026-12-23** |
| 4 of 6 | EvaluationAgent v2 and `EVALUATION_PROMPT_V2`. **Done 2026-12-23** |
| 5 of 6 | The service scores a session by its rubric and returns it with the feedback. **Done 2026-12-23** |
| 6 of 6 | A short axis name for each dimension, in the files, the tests and the API reference. **Done 2026-12-23** |

## Decision 7: the interviewer and its guides (Task 7)

**Status:** done 2026-12-24, all 6 steps: the guide registry, the eight guides, the brief and the version 2 prompts, InterviewAgent v2, the service wiring, and this page. The tracker asked for: "InterviewAgent v2: grounded and adaptive. Questions grounded in retrieved data per domain / type; no company-specific claims without a source; difficulty follows level".

### The problem

The interviewer asked the same mixed questions whatever was chosen on the start request. It had no idea of the interview type, the level or the field, it searched the knowledge layer with only the company and the role, and its prompt invited it to speak as if it knew the company. A `panel` interview was one voice, and an intern was asked what a director is asked.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | Where the behaviour lives | **One YAML guide per interview type** in `backend/app/llm/interviewers/<type id>.yaml` (nine files: the eight selectable types and `general`), loaded and checked by `app/registry/interviewers.py`. A guide holds `persona`, `style`, `opening`, `next_question`, `avoid` (1 to 8 lines), `voices` and `level_notes` (one line for each of the six levels). | Same pattern as the rubrics. Reword a guide without touching code. |
| b | One owner for each thing | What an interview looks at is the `focus` of the type in `interview_types.yaml`; how an answer is scored is the rubric; how the interviewer behaves is the guide. Nothing is written twice. | Two copies of a rule drift apart. |
| c | The fallback | A type with no guide, and a session with no type, use `general`. | It is the interview the app has always run. |
| d | The prompt | `INTERVIEW_PROMPT_V2` and `FOLLOWUP_PROMPT_V2`, fed a **brief** (`app/llm/prompts/interview_brief.py`): the guide, the type and its focus, the field, the level, the filters for retrieval and the company note. The old prompts are unchanged and pinned byte for byte. | The old path must stay exactly as it was for old rows. |
| e | Grounding | The **opening** question is grounded in the knowledge layer. The query is the company, the role, the type and the word "questions". The filters come from the config: domain, role family, level, and the content types of the interview type. The first search that returns something wins. | "Questions grounded in retrieved data per domain / type". |
| f | When a search finds nothing | Try once more without the level (keeping the field), then fall back to general knowledge with the notice the interviewer already used. A search error stops the retries. | A narrow filter should not leave a field without material, and a dead store should not be asked twice. |
| g | Follow-ups | **They do not search.** They follow the answer in front of them and the guide. | Follow-up sources would be a new field on `/respond`, so an API change. A possible later item. |
| h | Level | The guide's `level_notes` line for the candidate's level is in the brief, and the level label is stated. | "Difficulty follows level". |
| i | Company claims | A named company may be used by name, but the prompt says never to state or imply anything about its products, culture, values, pay, size, news or interview process, and not to claim to speak for its real interviewers. With no company: "No company was named. Do not mention or invent a company; ask about the role and the field." | "No company-specific claims without a source". It is an instruction only (P9-23). |
| j | Panel and board | The guide lists 2 to 5 voices (panel: Hiring manager, HR representative, Subject expert; board: Chair, Subject expert, Independent member). **The code, not the model, picks the speaker**, in file order, cycling. The question text begins with the speaker's name and a colon, and a name the model wrote itself is stripped first. | The model cannot be trusted to rotate fairly, and the label must be right for the screen. |
| k | Old sessions | A session with no saved config is run on the old prompts and the old chains. Every **new** session has a config (a request that chooses nothing saves the default), so every new interview runs on the version 2 prompts with the `general` guide. | One change of behaviour for new interviews, none for history. |
| l | How the config reaches the agent | `InterviewService.start_session` passes `config` to the interviewer, and `process_response` reads it from the session row (`_interview_of`). A config that cannot be read is passed as the default config. | One source of truth, the row. |

### What it does not do yet

- **`language` and `voice` still change nothing** (P9-20).
- **Group discussion, presentation and aptitude screen have no interviewer** (P9-16).
- **Nothing says which company facts are true.** The rule is an instruction to the model (P9-23).

### How it is checked

- `tests/unit/registry/test_interviewers.py` (132 tests, broken files of every kind) and `test_shipped_interviewers.py` (107 tests, the nine real files: version and voice pins, every selectable type has a guide, no orphan file, voices only for a panel delivery, no line repeated across guides, personal topics only inside `avoid`, no software words).
- `tests/unit/llm/test_interview_brief.py` (98 tests) and `test_interview_prompts_v2.py` (97 tests): the brief, the retrieval attempts, the company note, and the pinned prompt text.
- `tests/unit/agents/test_interview_agent_v2.py` (60 tests): the real agent with the model replaced by a function that raises, so a test can never reach the network; retrieval fallback, speaker labels, the old path.
- `tests/unit/services/test_interview_service.py`: what the interviewer is told, old rows, and four runs through the real agent.
- Each step was also checked by breaking the code on purpose: 37, 31, 44, 39 and 8 breaks in steps 1 to 5. Every break that changed behaviour was caught after the tests were strengthened.

### Limits

- **The guide and prompt wording has not met a real transcript** (P9-22).
- **A list line in a guide that contains a colon and a space is read as a mapping by YAML.** The loader refuses the file and names it. Reword the line (see the authoring skill).
- **A change to a guide needs a new `version`** and an update to the pin in `test_shipped_interviewers.py`.

### Steps

| Step | What |
|---|---|
| 1 of 6 | The guide registry (`app/registry/interviewers.py`) and the `general` guide. **Done 2026-12-23** |
| 2 of 6 | The eight guides for the selectable types. **Done 2026-12-23** |
| 3 of 6 | The brief and the version 2 prompts. **Done 2026-12-24** |
| 4 of 6 | InterviewAgent v2. **Done 2026-12-24** |
| 5 of 6 | The service passes the saved config to the interviewer. **Done 2026-12-24** |
| 6 of 6 | This page, the two authoring skills and the open items. **Done 2026-12-24** |

## Decision 8: the interview setup screen (Task 8)

**Status:** done 2026-12-24, all 6 steps: the feedback screen reads the rubric, the two set-up endpoints, the frontend calls, hooks and searchable picker, the setup screen, the set-up shown afterwards, and this page. The tracker asked for: "Interview setup UI v2: Domain, role, level, type, optional company / JD, language, voice. Searchable, data-driven lists".

### The problem

The setup screen asked for a company and a role and offered eight big-tech company chips and seven software role chips. It said "Six questions", and it could not send any of the choices that Tasks 5 to 7 added: the field, the level, the interview type, the number of questions, the language and the voice. A nurse, a sales manager or a fresher had nothing to pick. The feedback screen could show only four score keys, so the score sheets of Task 6 would not have shown.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | Where the lists come from | **The server.** `GET /candidate/interview/options` gives the families, levels, interview types and languages; the screen holds none of its own. The answer is checked when it arrives (`readOptions`): a list that is missing, empty, or has an item with no id or label is refused. | Adding a family or a type in a data file then needs no change to the screen. |
| b | If the lists cannot be loaded | The screen says so, offers "Try again", and still lets a **general** interview start from the role alone. | The start request has always worked with `{company, role}`. |
| c | Role and company | **The role is free text** (up to 100 characters) and **the company is optional**. The company chips and the role chips are gone. | The role is whatever the person is preparing for. |
| d | The suggestion | `GET /candidate/interview/suggest?role=` says which field and level a typed role most likely means. The screen shows "This looks like Healthcare · Senior" with a **Use this** button, and notes the two items "Suggested". **Nothing is chosen until the button is pressed.** It offers only the part that differs from what is chosen, and ignores an id the lists do not have. | An unchosen field is sent as nothing, and the server then uses `general`. The person decides. |
| e | How often it asks | After 600 ms without typing, from 3 characters, **once for each text** (the last 30 answers are remembered), cancelling a call that is no longer wanted. A failure is silent. | The rate limit is 100 requests a minute for each address, shared by all routes. |
| f | The lists | A **searchable** card list for the field (found by its name, its description and its example job titles), a list for the level, and cards for the interview type. Each has a "Not sure" or "No preference" choice that names the server's default. A search only narrows the list and never changes the choice; the chosen item stays in view. | "Searchable, data-driven lists". |
| g | What is offered | Only what the options endpoint lists, which is only the selectable types. **Group discussion, presentation and aptitude screen are never shown** (P9-16). | They cannot run. |
| h | "Recommended" | A type is marked "Recommended" when everything chosen so far (the field, the level) is on the type's `recommended_families` and `recommended_levels`. It is **advice**: every type can be chosen with every field and level, and it is sent as chosen. | The same rule as Decision 4. |
| i | Number of questions | A slider **inside the range of the chosen type**, shown only once a type is chosen. It is sent only when the person moved it; otherwise the server uses the type's own number. A new type resets it. | Without a type the range is not known, so the number is shown as text. |
| j | How long it takes | "About N minutes": the type's `minutes` scaled by questions over the usual number, to the nearest 5, never under 5. | The server gives minutes for the usual number of questions only. |
| k | Language | **English, shown as fixed text.** If the server ever offers more than one, the screen shows a list. | Only `en` is accepted; Task 12 translated the screens, not the interview (Decision 12, P9-49). |
| l | Voice | A box "I plan to answer by voice", shown **only when `GET /voice/config` says voice is on**. `voice: true` is sent only when it is ticked. It stays **a recorded flag**: it switches nothing on, and the screen says "You can switch voice on or off during the interview". | This is the decision P9-20 asked for. The routes stay governed by the consent and `VOICE_ENABLED`. |
| m | When the server refuses | A 422 puts each message **under the choice it is about**, and the message goes when that choice changes. A message about a choice that is not on the screen is shown at the top. Any other error is a toast, as before. | The messages of `build_config` say what to send instead. |
| n | The feedback screen | It reads `feedback.rubric.dimensions` (`key`, `label`, `short`) and falls back to the four old keys when `rubric` is missing. The radar is 480 wide so five names fit. | Closes P9-24. |
| o | After the interview starts | The chat header shows "Panel interview · Senior · Healthcare" under the role. The feedback screen shows "Staff Nurse at Acme · Panel interview · Senior · Healthcare" above the score. The feedback response has no set-up, so the screen reads the interview once; if that call fails the line is left out without a message. The "general" field is not shown, because it only means none was chosen. | The person sees what they were asked and scored on. |
| p | An interview with no company | The session stores `""` (documented in the API reference). The header and the page title now show the role alone, with no dangling "·" or "at". | Found while doing (o). |
| q | The job description | **Not in this task** (P9-26). | The start request has no field for it. |

### What it does not do yet

- **No job description field** (P9-26).
- **`language` is English only and `voice` is only recorded** (P9-20).
- **An interview from before set-ups looks like one where nothing was chosen** (P9-27), because the server gives both the default set-up.
- **The screen has been checked by tests, not by eye** (P9-28).

### How it is checked

- Backend, for the two endpoints: `tests/unit/services/test_interview_options.py` and `tests/unit/api/test_interview_options_routes.py`. The route order is pinned, because `GET /interview/{session_id}` takes any text as an id and would answer for `options` and `suggest`.
- Frontend (1902 tests before the task, 2274 after): `feedbackDimensions.test.ts` and `InterviewFeedback.test.tsx` (the rubric dimensions, all nine rubrics' short names fit the radar), `pickerFilter.test.ts` and `SearchablePicker.test.tsx` (the search rule and the picker), `useInterviewOptions.test.tsx`, `api.interview.test.ts` and `errors.test.ts` (the calls, the body, the 422 messages), `interviewSetupModel.test.ts` and `InterviewSetup.test.tsx` (the screen, 95 tests), `interviewSetupLine.test.ts`, `InterviewChat.test.tsx` and `InterviewFeedback.test.tsx` (the header and the line).
- Each step was also checked by breaking the code on purpose: 24, 19, 64, 90 and 27 breaks in steps 2, 1, 3, 4 and 5. Every break that changed behaviour was caught after the tests were strengthened; the ones that were not caught changed nothing a person could see.

### Limits

- **A suggestion is a guess from keywords** (P9-1, P9-25). It never chooses for the person.
- **The minutes and the recommendations come from hand-written tables** (P9-18), and the screen now shows them to candidates.
- **The screen asks the server for the lists every time it opens.** Nothing is cached, so a change in a data file shows at once.

### Steps

| Step | What |
|---|---|
| 1 of 6 | The feedback screen reads the dimensions of the rubric. **Done 2026-12-24** |
| 2 of 6 | `GET /interview/options` and `GET /interview/suggest`. **Done 2026-12-24** |
| 3 of 6 | The frontend calls, the 422 reader, the hooks and the searchable picker. **Done 2026-12-24** |
| 4 of 6 | The setup screen. **Done 2026-12-24** |
| 5 of 6 | The set-up shown in the chat header and on the feedback screen. **Done 2026-12-24** |
| 6 of 6 | This page and the open items. **Done 2026-12-24** |

## Decision 9: the roadmap for any field (Task 9)

**Status:** done 2026-12-25, all 6 steps: the plan shape and the prompt, the hours budget, the free-only filter, the endpoint and its wiring, the plan screen, and this page. The tracker asked for: "RoadmapAgent v2 for non-technical skills: Soft skills, tools, certifications, domain knowledge; resource types; hours-per-week budget; free-only filter".

### The problem

The roadmap prompt began "You are a technical mentor", its only example was Kubernetes, AWS and Terraform, and its resource types were the kinds of things a developer reads (roadmap, tutorial, book, documentation, video, course, article). A nurse preparing for a certification, or a sales manager who must learn to present, got a plan worded for an engineer. There was no way to say how many hours a week the person has, or that only free material is acceptable. Found on the way: the API response model had no `goal`, so the plan's goal for each week was dropped before it reached the screen, although the screen already read `week.goal`.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | What a week is | Each week has a **`kind`**: `skill`, `tool`, `soft_skill`, `certification` or `domain_knowledge`. The agent checks it against that list (spelling is forgiven); a missing or unknown kind is `skill`. | The screen can say what sort of week it is, and a certification week can be planned differently from a skill week. |
| b | What a resource is | Ten types: roadmap, tutorial, book, documentation, video, course, article, and **practice, exam-guide and community**. Common words map to a type ("docs" is `documentation`, "exam" is `exam-guide`, "forum" is `community`); anything else is `resource`. | A soft skill is practised and a certification is studied for, so the old seven types did not cover them. The words the model tends to use keep a useful label instead of falling back. |
| c | The prompt | **Domain-neutral.** "Technical mentor" is gone; a second, non-technical worked example (a marketing role with no reviewed resource); four new rules: do not assume a field, soft skills are practised and not read about, certifications (never promise a pass, never state a fee, date or pass mark that is not in the resources), and cost. The role-family hint goes in front of the inputs, the same way as in Decision 3 (`HINT_BEFORE`). | One neutral prompt plus a short hint, not twelve prompts. |
| d | The roadmap prompt is pinned | It is the sixth prompt in `test_prompt_pins.py`, and the roadmap agent is in the family wiring tests. | A reworded prompt must not slip through, the same rule as the other five. |
| e | `goal` and `kind` in the API | `RoadmapWeek` now has `goal` and `kind`. | `goal` was dropped before; `kind` is new. |
| f | The hours budget | An optional **`hours_per_week`, a whole number from 2 to 40**. The prompt gets it as an input and is told it replaces the normal pace (8 to 12 hours, never over 20) and to spread the work over more weeks, up to 12, and not add hours. **The code then cuts every week above the budget down to it**, so a model that ignores the prompt still cannot break it. A week with no hours stays without hours. With no budget nothing changes. | A prompt is a request; a limit the person set must hold. |
| g | The totals | The plan carries `total_hours`, the known hours of all weeks added up **after** the cut, and `hours_per_week`. `total_weeks` is **counted from the weeks**, so a plan that failed says 0 and not the fallback's 4. | The model's own `total_weeks` and its summary can disagree with the weeks (P9-31). |
| h | Free only | **On by default.** A list of which sources are free (`SOURCE_FREE`, next to `SOURCE_TRUST`) says `official-docs`, `roadmap-sh`, `freecodecamp` and `tech-interview-handbook` are free. **A source that is not listed counts as not free**, and a test fails if an ingest source is missing from the list. A page from a source that is not free is **dropped before ranking**, so it is never offered to the model, and a link to it is removed from the plan like any made-up link. | A new source stays out of a free plan until someone decides. A cost field on each chunk would be a new schema version and a re-ingest, so the answer lives in code by source. |
| i | Free only, in the text | The prompt says that entries with no link name only free kinds (official documentation, a free video, a library book, a free community), never a paid course, book, subscription or tool. **A certification week prepares with free material; the exam may be said to have a fee, with no amount, and the fee is not counted.** With free only off, entries with no link may name a paid kind, never a product, a company or a price. | The person can plan for an exam without being told to buy a course. |
| j | The role family | **From the JD's title, through `resolve_family`.** A title that matches no family, or two equally well, is `general`, and the plan has no hint. Only the roadmap gets it (P9-33). | The same registry rule as the setup screen. |
| k | The endpoint | `GET /candidate/learning-plan` takes `hours_per_week` (2 to 40) and `free_only` (default true). **A number out of range or not whole, or a flag that is not a flag, is a 422 before anything is generated.** The answer gains `role_family`, `total_weeks`, `total_hours`, `hours_per_week` and `free_only`. The agent itself is more forgiving: it moves a number out of range to the nearest end. | The route is the public edge, so it refuses; the agent is called by code, so it copes. |
| l | The screen | Each week shows its kind and goal, each resource its type, and the heading shows **`total_hours` from the server**. A settings box (hours per week, "Free resources only", "Update plan") sits above the plan. **Nothing is requested until "Update plan" is pressed**, because each press is a model call. The box takes the same rule as the server, so a request that would be refused is never sent. The settings stay on screen, locked, while a plan is built, and also when a plan has no weeks. A failed update keeps the old plan and what was typed. | The names of the five kinds and ten types are in `learningPlanModel.ts`; a value an older server might send that is not in them shows as "Skill", or with no word for a resource. |
| m | The skills taxonomy | **Not used.** The roadmap still searches the knowledge layer with the text of each skill. | The mapping answers about half of the phrases (P9-9, P9-11); using it would drop skills the search finds today. |
| n | Resource type "docs" | A type the model writes as `docs` is now stored as `documentation`. | One word for one thing. Two earlier test assertions were changed to match. |

### What it does not do yet

- **Most non-technical plans have few reviewed links.** The stored learning content is mostly software engineering (P9-29), so a plan for a nurse or a teacher is mostly general knowledge, with the notice that says so.
- **The roadmap golden set has no non-technical, budget or free-only cases** (P9-30).
- **The model's summary can name a total that differs from the plan** after a week was cut to the budget (P9-31). The screen shows `total_hours`.
- **The free rule for entries with no link is an instruction to the model** (P9-32).
- **Only the learning plan passes a role family** (P9-33).
- **A plan is not saved,** and each "Update plan" is a new model call (P9-34).
- **The screen has been checked by tests, not by eye** (P9-35).

### How it is checked

- Backend (2880 tests at the end of Task 8, 3226 now, plus the three known `test_the_route_is_registered_once` failures of a newer FastAPI in the build sandbox): `tests/unit/agents/test_roadmap_agent.py` (229: kinds, types, goal, the hours budget and its cut, the free-source list and the filter, the prompt inputs and wording), `tests/unit/graphs/test_candidate_graph_plan.py` (18: the family from the title, the settings reach the agent, the result fields, a failed plan), `tests/unit/api/test_learning_plan_route.py` (25: through the real app, the 422 cases, `goal` and `kind` in the answer), and the roadmap added to `test_role_family_wiring.py` (65) and `test_prompt_pins.py` (55).
- Frontend (2274 tests before the task, 2411 after): `learningPlanModel.test.ts` (75), `PlanSettings.test.tsx` (25), `AnalysisView.test.tsx` (24, the first tests of this screen) and `api.learningPlan.test.ts` (13).
- Each step was also checked by breaking the code on purpose: 9, 14, 14, 18 and 28 breaks in steps 1, 2, 3, 4 and 5. Every break that changed behaviour was caught after the tests were strengthened (two survived at first and got new tests); one in step 4 changed nothing a person could see.
- No real model was run, as in Decision 3.

### Limits

- **A reviewed link is rarer than a plan.** When nothing free matches, the plan is general knowledge and says so.
- **The hours cut is blunt.** A week cut from 12 hours to 6 keeps its tasks, which were sized for 12. The prompt is told to size tasks to the budget, but code does not check it.
- **"Free" means free to the learner by source.** A free source can link a page that asks for payment, and the list does not know.

### Steps

| Step | What |
|---|---|
| 1 of 6 | Week kind, resource types, `goal` in the API, the domain-neutral prompt, `role_family` on the agent. **Done 2026-12-24** |
| 2 of 6 | The hours-per-week budget: prompt input, the cut in code, `total_hours`. **Done 2026-12-25** |
| 3 of 6 | The free-only filter: `SOURCE_FREE`, the cost wording, dropped pages. **Done 2026-12-25** |
| 4 of 6 | The endpoint, the graph, the family from the title, the new response fields, the API reference. **Done 2026-12-25** |
| 5 of 6 | The plan screen: kind, goal, types, total hours, the settings box. **Done 2026-12-25** |
| 6 of 6 | This page and the open items. **Done 2026-12-25** |

## Decision 10: the "no resume yet" path (Task 10)

**Status:** done 2026-12-25, all 5 steps: the profile endpoint, the ATS score for a typed profile, the frontend client and form rules, the form and the workspace, and this page. The tracker asked for: "'No resume yet' path for freshers and career changers: Start from target role + self-declared skills; same analysis and roadmap afterwards".

### The problem

Everything started from an uploaded PDF. A fresher has no resume, and a person changing fields may have one that describes the old field. Without a resume there was no ATS score, no skill gap and no learning plan, so the people who need a roadmap most could not get one.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | Where a typed profile lives | **A `Resume` row with no file** (`blob_url` empty) whose `parsed_data` has the same keys as a parsed resume (`name`, `skills`, `experience_years`, `education`, `certifications`) **plus `"source": "declared"`**. A parsed resume has no `source` key and counts as `resume`. No migration. | Every route that reads a resume (ATS score, skill gap, learning plan, the list) works with it unchanged. A second table would have needed each of them changed. |
| b | The target | **Always a real job description.** The first idea, a role name that the model turns into a drafted job description, was dropped. | A made-up job description would give a score against something nobody wrote. The person pastes a real one, the same as with a resume. |
| c | The endpoint | `POST /api/candidate/profile`, status 201. **No model is called.** It takes `skills` (1 to 40, each up to 60 characters), and optional `name` (100), `experience_years` (0 to 60), `education` (up to 5 lines) and `certifications` (up to 20, each 100). The limits are constants in `declared_profile.py`. | Saving what a person typed does not need a model, so it is fast and cannot fail on the free tier. |
| d | Cleaning | Control and invisible characters become spaces, runs of spaces are folded, text is cut to its limit, and **duplicates are dropped ignoring case** (the first spelling is kept). A profile with no skill is a 422 "Add at least one skill." in the same shape as the other validation errors. | What is typed goes into prompts later, so it is cleaned once, at the door. |
| e | Years | **A number, not text.** JSON `true` and `"2"` are refused (they would have passed as 1.0 and 2.0). `NaN`, infinity and a negative zero are stored as 0. The value is rounded to one decimal. | Found by testing: lax number parsing accepted a boolean. |
| f | The ATS score | **A note is added to the prompt for a typed profile only** (`DECLARED_NOTE`). It says there is no layout and no job titles, so formatting (10 points) and title alignment (15 points) are left out, and the other three parts (skills 40, years 20, domain keywords 15; 75 in all) are **scaled to 100**. **The code forces `formatting_issues` to an empty list.** The answer has a new `basis` field, `resume` or `declared`. | A fresher must not lose a quarter of the score for having no layout. |
| g | Recruiters | **A typed profile is not in the recruiter's candidate pool and cannot be opened by id.** The filter is `IS DISTINCT FROM 'declared'`, so a row with no `source` key, or with no data at all, still counts as a resume. | The person typed it for themselves. Showing it to recruiters would need their agreement (P9-37). |
| h | The checks in the browser | `profileModel.ts` holds the same limits as the server. **A form that would be refused is never sent.** The server's 422 is still read and shown beside the field it names (`experience_years` is the "years" box), and a plain-text answer such as a rate limit is shown for the whole form. | The person sees the problem at once, and a changed server limit still shows up. |
| i | The form | A dialog, "Tell us what you know": skills (one box, split at commas and new lines, with a count), years of relevant work (empty means 0), up to five education lines, certificates and licences, and a name. Typing in a part clears the message beside it. A second press while saving does nothing. | A fresher can fill it in a minute and leave most of it empty. |
| j | Where it is offered | A "No resume yet?" link in the resumes column header, and an "I have no resume yet" link in the empty state. The status line says that skills can be typed. A card says **"Typed ..."** and not "Uploaded ...". A profile with no name is listed as "Profile without a resume". | The path is visible to the person who needs it, and a typed profile is not mistaken for a PDF. |
| k | The score screen | When `basis` is `declared`, a note under the summary says: "Scored on the skills you typed, not on a resume. Formatting and job titles are not part of this score." A resume shows nothing extra. | The person is told what the number rests on. |
| l | Career changers | **No field for the earlier career.** A person changing fields types the skills they have and the years that count. | The tracker asked for a target role and skills only. A field nobody reads would be noise. |

### What it does not do yet

- **The scaled score rests on the model following a note** (P9-36).
- **Recruiters cannot see a typed profile** (P9-37).
- **No edit or delete for a typed profile, and no cap for each user** beyond the shared rate limit (P9-38).
- **The recruiter query was not run on a real Postgres** (P9-39).
- **Typed certificates are not compared with the job description's licences** (P9-15 applies to them too).
- **The form has been seen only by tests** (P9-40).

### How it is checked

- Backend: `test_declared_profile.py` (88), `test_resume_service_declared.py` (17), `test_recruiter_pool_query.py` (19), `test_profile_route.py` (38), `test_ats_agent_declared.py` (40), `test_candidate_graph_declared.py` (16) and `test_ats_score_route.py` (6). At the end of step 2 the unit suite had 3497 passing, plus the three known `test_the_route_is_registered_once` failures of a newer FastAPI in the build sandbox. The recruiter query was run on in-memory SQLite and its Postgres SQL was compiled, not run.
- Frontend (2411 tests before the task, 2568 after): `profileModel.test.ts` (96), `api.profile.test.ts` (4), `ProfileFormModal.test.tsx` (29), `Dashboard.test.tsx` (19) and `AnalysisView.basis.test.tsx` (9).
- Each step was also checked by breaking the code on purpose: 28, 14, 32 and 31 breaks in steps 1 to 4. Every break that changed behaviour was caught (three survived at first in step 4: two got new tests, and one was redundant code that cannot change what a person sees).
- No real model was run, as in Decision 3.

### Limits

- **A typed profile is only as good as what the person types.** Nothing checks that a skill is real or that the years are true.
- **The score is a guide.** A typed profile is scored on three parts only, so it is not comparable with the score of a parsed resume.
- **The profile is a snapshot.** To change it, the person adds a new one.

### Steps

| Step | What |
|---|---|
| 1 of 5 | `POST /api/candidate/profile`, `declared_profile.py`, the resume service, the recruiter pool filter, the list and detail answers. **Done 2026-12-25** |
| 2 of 5 | The ATS score for a typed profile: `DECLARED_NOTE`, `basis` in the answer, formatting left out. **Done 2026-12-25** |
| 3 of 5 | The frontend client and the form rules (`profileModel.ts`, `candidateAPI.createProfile`). **Done 2026-12-25** |
| 4 of 5 | The form, the workspace entries, the "Typed" caption and the note on the score screen. **Done 2026-12-25** |
| 5 of 5 | This page and the open items. **Done 2026-12-25** |

## Decision 11: the recruiter side for non-technical JDs (Task 11)

**Status:** done 2026-12-25, all 5 steps: the family of a JD, the per-family weights, certificates and licences counted as skills (recruiter side and candidate side), the family in the questions, the recommendation and the ranking answer, and this page. The tracker asked for: "Per-role-family matching weights (today: skills 0.5 / experience 0.2 / semantic 0.3). Calibrate on real examples".

### The problem

The recruiter side assumed a software job. Every JD was scored with the same weights, a JD for a nurse that lists "RN licence" and "BLS" as required skills could not be met by a resume that lists them under `certifications` (the matching agent compared only `skills` and the tech stacks of projects), and the questions and the recommendation text did not know which field the job is in. The candidate side had the same blind spot (P9-15): a held licence showed as a gap.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | Where the JD's family comes from | **Worked out from the title each time, never stored** (`app/services/jd_family.py`). The title the recruiter typed wins; if it names no family, or two equally well, the title the model read from the text is tried; if that fails too, `general`. `RecruiterService.get_jd_data` returns `role_family`, and the graph carries it. | No migration, a JD saved before this task works, and a keyword added to the registry later takes effect at once. It never calls a model. |
| b | A hint for the JD analyzer | **When the typed title names a family, the analyzer gets it** (`analyze(raw_text, role_family=...)`). With no typed title (the PDF upload has none) or no match, it is called as before. | The analyzer already accepts a family (Decision 3). A family it cannot know yet is not guessed (P9-45). |
| c | Where the weights live | **An optional `matching_weights` block in `roles.yaml`** for each family, read through `matching_weights(family)`. The load checks are in Decision 1. A family without a block, `general` and an unknown id use the default **0.50 / 0.20 / 0.30**, the numbers the score always used. | One data file again (Decision 1). Changing a weight is a data change. |
| d | The numbers | **The two technical families keep 0.50 / 0.20 / 0.30. The ten other families share 0.45 / 0.30 / 0.25**: a little less on matching skill words, more on years of experience, a little less on the meaning of the whole resume. The idea was that licences and soft skills are named less exactly than tools, and that years in the field count for more. | A starting point written by hand, **not measured** (P9-41). The tracker says "calibrate on real examples", and there are none yet. The calibration is part of Task 16 (the golden sets), not invented here. |
| e | How the score uses them | `MatchingAgent.compute_match` and `compute_matches` take `role_family`. **A signal that cannot be worked out (no minimum years in the JD, no embeddings) is dropped and the other weights are scaled up to add to 1**, as before. Every result carries `weights`: the configured weights of the family, not the scaled ones (P9-44). | The score keeps its meaning (0 to 100) and the person can see what it rested on. |
| f | Certificates and licences | **A resume's `certifications` count as skills when a JD's required and preferred skills are matched.** `_canon` removes brackets, which would turn "Registered Nurse (RN) licence" into "registered nurse licence" and lose the "RN" a JD uses, so each certificate is kept in two forms: the plain one and one with the brackets taken out and the words left in ("registered nurse rn licence"). The matcher finds a whole word or phrase inside a longer one, so "RN", "RN licence" and "Registered Nurse" all match. | The matcher already worked this way for skills ("AWS Lambda" meets "AWS"). Nothing is guessed beyond words: "BLS certification" does not meet "Basic Life Support (BLS)" (P9-42). The text sent to the embedding model does not change. |
| g | The candidate side (P9-15) | **`candidate_skills(resume_data)` in `candidate_graph.py`** gives the skill-gap agent the resume's `skills` unchanged, then its `certifications`, and is used at all three places (the graph node, `run_skill_gap`, `run_learning_plan`). A certificate that repeats a skill (any case) is left out. A typed profile's certificates count the same way. | Closes P9-15. A resume with licences and no skills used to be answered in code as "no skills, everything missing" without asking the model. |
| h | Questions and the recommendation | **The graph passes the JD's family to the question agent** (which already accepted it) **and to the recommendation agent**, which now uses the same hint mechanism: a short note on the field, in front of the evidence, in the prompt that writes the explanation. **The verdict, the confidence and the scores are computed in code from the numbers and do not depend on the family** (HIRE 75, CONSIDER 50 and the 0.6 / 0.4 split are the same for all, P9-43). The text of the recommendation prompt is unchanged and is now pinned. | The explanation can say "licences" and not "tech stack" for a nurse. A hiring decision must not depend on how a prompt is worded. |
| i | The API | `POST /api/recruiter/jd/{jd_id}/rank-candidates` returns **`role_family` and `weights`**. Both are optional in the response model, so an older result still validates. The questions and recommendation answers have the same shape as before. | The recruiter can see which weights ranked the list. |

### What it does not do yet

- **The weights are not validated** (P9-41), and the thresholds do not follow the family (P9-43).
- **Certificates are matched by words only** (P9-42), and the answer's `weights` are the configured ones (P9-44).
- **The recruiter's PDF upload gets no family hint for the analyzer** (P9-45).
- **No real model has run with the new inputs** (P9-46).
- **The recruiter screens do not show the new fields** (P9-47). The frontend was not changed in this task.

### How it is checked

- Backend, new files: `test_jd_family.py` (30), `test_jd_service_family.py` (10), `test_matching_weights.py` (55), `test_matching_agent_weights.py` (35), `test_matching_agent_certificates.py` (28), `test_candidate_graph_certificates.py` (35), `test_recruiter_graph_family.py` (28) and `test_recommendation_agent_family.py` (20). Changed: `test_recruiter_service.py`, `test_recruiter_graph.py`, `test_recruiter_routes.py`, `test_role_family_wiring.py` (the recommendation agent is a seventh case) and `test_prompt_pins.py` (the recommendation prompt is the seventh pinned prompt). The original `test_matching_agent.py` is unchanged.
- Each step was also checked by breaking the code on purpose: 17, 24, 8 (recruiter side), 14 (candidate side) and 14 breaks in steps 1, 2, 3 and 4. Every break that changed behaviour was caught; the two that survived (steps 1 and 4) were a fallback that an earlier line makes unreachable. Two breaks in step 2 and several in step 3 survived at first: they got new tests, or showed that the code was redundant and it was removed.
- No real model was run, as in Decision 3.

### Limits

- **A weight is a guess about what matters for a field.** A family has one set for every level and every JD.
- **The family follows the title.** A title that names no field, or two, gives `general` and the default weights, and the typed title wins over the parsed one, even when the parsed one is clearer.
- **A match score is a guide.** It ranks the candidates who uploaded a resume (Decision 10); it is not a hiring decision, and the recommendation is advice for a person.

### Steps

| Step | What |
|---|---|
| 1 of 5 | The family of a JD: `jd_family.py`, the service and the graph carry `role_family`, the analyzer gets a hint from a typed title. **Done 2026-12-25** |
| 2 of 5 | The weights: `matching_weights` in `roles.yaml` and the registry, `role_family` and `weights` in the matching agent and the recruiter graph. **Done 2026-12-25** |
| 3 of 5 | Certificates and licences count as skills: in the matching agent, and (P9-15) in the candidate's skill gap. **Done 2026-12-25** |
| 4 of 5 | The family reaches the questions and the recommendation; `rank-candidates` returns `role_family` and `weights`; the API reference. **Done 2026-12-25** |
| 5 of 5 | This page and the open items. **Done 2026-12-25** |

## Decision 12: the i18n scaffold and the Hindi pilot (Task 12)

**Status:** done 2026-12-26, all 6 steps: the scaffold, the candidate screens, the sign-in, recruiter, voice, error and source text, the Hindi catalog with the language menu and the saved choice, a guard against new hard-coded text, and this page. The tracker asked for an i18n scaffold and one pilot language.

### The problem

Every word of the app was written into the code, in English. A person who reads Hindi better than English could not use a screen in Hindi, and nothing stopped a new screen from adding more English. The work is to move the words out of the code, show them in the language the person chose, and make it hard to put new ones back.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | The library | **react-i18next** (i18next 27, react-i18next 18). It starts **at once, in memory, when `i18n/` is first imported**, with every catalog loaded, and needs no provider. | A screen that renders with no provider, as in all the existing tests, still shows English. The catalogs are small. |
| b | The pilot language | **Hindi.** | Proposed as the default for the pilot and accepted. One language is enough to prove the scaffold. |
| c | The scope | **Screens only:** the words, dates and numbers the app draws. | The interview itself cannot move in this task (P9-49). |
| d | What stays English | **The interview** (questions, the model's feedback and explanations, scoring, voice), **the words the server sends** (verdicts HIRE / CONSIDER / REJECT, question categories and difficulty, rubric labels, fields, levels, interview types, server error messages), the **setup `language` field** (the server still accepts only `en`) and **`voice/consentText.ts`**. The voice screens say "Voice understands English only." | The embedding model, Whisper (`language=en`) and Orpheus are English only. The consent wording has a version; a translation needs its own version and a review. |
| e | The catalogs | **One typed file for each language**, `frontend/src/i18n/locales/<code>.ts`. `en.ts` is the source and `Catalog = typeof en`; every other file is typed `Catalog`, so **a missing or extra key is a compile error**. Keys are camelCase groups (`common`, `auth`, `voice`, ...); a plural has `_one` and `_other`. | The compiler lists what a new language lacks. |
| f | What the tests check besides types | `catalogs.test.ts` runs for **every language**: text is trimmed and not empty, no double spaces, only simple paired tags (`<browse>...</browse>`), only `{{name}}` placeholders, every plural has `_other`, and a language has the same keys, placeholders and tags as English. `hindi.test.tsx` checks that every Hindi value is really Hindi, except 15 that are the same on purpose (the product name, units, number patterns). | A translator cannot drop a placeholder and break a sentence. |
| g | How a screen uses it | **`const t = useT()`** in a component; **the module `t`** (imported as `translate` where a local `t` exists) for text made when something happens (toasts, request errors, announcements) and in plain model files. **No words in a constant read once at load**: such a constant became a function (`englishOnly()`, `checkSpoken()`, `typeInstead()`, `voiceFallbackMessage()`, `topNOptions()`, `verdictBlurb()`). Text with a link or emphasis uses `Trans` with `<browse>`-style tags. | A hook's `t` changes with the language; one captured in an effect would run the effect again, and a constant would never change. The note at the top of `i18n/index.ts` says the same. |
| h | Dates and numbers | **`formatShortDate`, `formatDate`, `formatDateTime`, `formatDecimal`, `formatNumber`.** English is kept **exactly as before** (dates in the browser's own locale, numbers by `toFixed` with a dot and no grouping). Hindi uses `hi-IN` (so 1234567 is "12,34,567"); the digits are fixed by `toFixed` first, so 0.15 is "0.1" in both. | `Intl` alone rounds 0.15 to "0.2" and would have changed English scores on screen. |
| i | Which language it starts in | **The saved one**, if it is still supported; **otherwise English.** The browser's own language is **not** read. | A person who has not chosen gets the English the app has always shown. A bad or old saved value is ignored. |
| j | Saving the choice | **In this browser only** (`localStorage`, key `airmipp.language`), when the person changes it. If the browser refuses (a private window, a full store), the language still changes and nothing is thrown. | Nothing about the language goes to the server. |
| k | The page language | **`<html lang>` and `dir` follow the language** (set on every change and at start-up, from the registry). | Screen readers and the browser's own tools use it. Hindi is left to right. |
| l | The language menu | **`LanguageSwitcher`**: a `<select>` that lists each language **by its own name** ("English", "हिन्दी"), with its label ("Language" / "भाषा") from the catalog and a `lang` on each option so a screen reader says the name in its own language. It is on the **sign-in and register pages, the candidate dashboard, and the three recruiter screens**. | The other screens (setup, analysis, interview, feedback) have no navigation bar of their own; a person changes language on the dashboard or the sign-in page. It is not shown during an interview on purpose. |
| m | A guard against new English | **`hardcodedText.test.ts`** reads every source file (not tests, `i18n/` or fixtures) with the TypeScript parser and **fails on text written into the code**: words between JSX tags, a literal in a text prop (`placeholder`, `title`, `label`, `heading`, `hint`, `message`, `aria-label`, ...), a sentence in any other prop, a toast with a literal, and a sentence kept in a constant. Anything that goes through `t()` or `translate()` is not flagged. `// i18n-ignore: why` on the line or the line above keeps a literal on purpose; two files stay English by decision (`voice/consentText.ts`, `voice/speechSupport.ts`), listed in the test with the reason, and the test fails when one no longer needs to be there. | New English text fails the build instead of being found by a Hindi reader. |
| n | The server | **Not changed.** No endpoint, no response and no setting moved, so `docs/api/api-reference.md` has nothing to update. | The language is a screen matter in this task. |

### How to add a language

1. Write `frontend/src/i18n/locales/<code>.ts`, typed `Catalog`. The compiler lists every missing key.
2. Add an entry to `LOCALES` in `locales/index.ts` (`code`, `name` in its own script, `dir`, and `locale` for dates and numbers).
3. Run the tests. The parity tests, the menu and the saved choice pick the language up with no other change. A right-to-left language also needs a look at every screen, because the layout uses left and right.

### What it does not do yet

- **The Hindi catalog is a draft, not reviewed** (P9-48).
- **The interview is English only** (P9-49), and so is **the consent wording** (P9-50) and **the words the server sends** (P9-51).
- **Nothing has been looked at in a browser in Hindi** (P9-52), and the menu is not on every screen (P9-53).
- **The guard cannot see everything** (P9-54).

### How it is checked

- Frontend: the whole suite is **4344 tests in 55 files** after this task (3756 in 51 files at the end of step 3). New files: `i18n/i18n.test.tsx`, `format.test.ts`, `startup.test.ts` (it imports the scaffold fresh and checks it is ready in the same tick), `catalogs.test.ts` (994 checks), `hindi.test.tsx` (492), `savedLanguage.test.ts`, `LanguageSwitcher.test.tsx`, `hardcodedText.test.ts` (63), and for each group of screens a test that pins the English words that were there before and then switches a made-up language `xx` to check the screen follows it: `candidateLanguage.test.tsx`, `authScreens.test.tsx`, `recruiterScreens.test.tsx`, `voiceLanguage.test.tsx`, `sharedLanguage.test.tsx`. The English pins also pass against the original, unconverted files, so they pin the words that were there.
- Each commit group of steps 3 and 4 was run on its own (`tsc`, `eslint`, the full suite) so every commit passes by itself.
- Each step was also checked by breaking the code on purpose: 40 breaks in step 3 (an English literal pasted back, text frozen at load, the hook replaced by the module `t`), 16 in step 4 (saving removed, the browser language read, the menu removed from a screen, the Hindi text put back to English) and 8 in step 5 (English text added to a screen in each of the forms the guard looks for). Every one was caught, except one step 5 break that did not apply because the text it changed did not match the file.
- No Hindi speaker has read the catalog, and no page has been opened in a browser.

### Limits

- **Hindi is a machine-written draft.** It is complete and consistent, but it is not a reviewed translation.
- **A Hindi screen shows some English** on purpose (the list above): verdicts, categories, rubric labels, the consent dialog, the interview itself.
- **The choice is not tied to the account.** It follows the browser, not the person.

### Steps

| Step | What |
|---|---|
| 1 of 6 | The scaffold: i18next, the registry, `useT`, `t`, the formatters, the catalog tools and their tests. **Done 2026-12-26** |
| 2 of 6 | The candidate screens' words moved to the catalog. **Done 2026-12-26** |
| 3 of 6 | The sign-in, recruiter, voice, error and source words moved to the catalog. **Done 2026-12-26** |
| 4 of 6 | The Hindi catalog, the language menu, the saved choice, `<html lang>`. **Done 2026-12-26** |
| 5 of 6 | The guard test against new hard-coded text. **Done 2026-12-26** |
| 6 of 6 | This page and the open items. **Done 2026-12-26** |

## Decision 13: the accessibility audit of the candidate screens (Task 13)

**Status:** done 2026-12-26, all 6 steps: contrast, keyboard and focus, names and structure, messages and status, motion and zoom, and this page. The tracker asked for an accessibility audit (WCAG) of the candidate flows. Phase 8 had already done the interview screen, the consent dialog and the feedback page (`voice.md`, "Accessibility and language"); this task covers **the screens before the interview**.

### The problem

The sign-in, the dashboard, the dialogs, the analysis and the setup screen were built with colours, sizes and markup chosen by eye. Nobody had tabbed through them, read them with a screen reader, made the text bigger or made the window narrow. The work is to find what fails by measuring, fix it, and leave tests that fail when it comes back.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | The standard | **WCAG 2.2 level AA.** | The same target as Phase 8. AA is a target we measured against, not a certificate. |
| b | The scope | **The candidate flows, 10 files:** `auth/Login.tsx`, `auth/Register.tsx`, `candidate/Dashboard.tsx`, `ResumeUpload.tsx`, `ProfileFormModal.tsx`, `AnalysisView.tsx`, `PlanSettings.tsx`, `InterviewSetup.tsx`, `SearchablePicker.tsx` and `i18n/LanguageSwitcher.tsx`. **Out of scope:** the three recruiter screens, and the interview and feedback pages (Phase 8, with the two exceptions in P9-56). | The tracker says candidate flows. The recruiter screens are a different group of people and a different task. |
| c | How it is checked | **Our own tests, with no new dependency:** no axe-core, no Playwright in the repo. The tests read the source (class strings, tags) or render a screen in jsdom and read the DOM. A one-off audit in a real browser was run from outside the repo (see "How it is checked"). | A new test tool is a dependency to keep up. The rules we need are few and the tests say them in plain code. The cost is in "Limits". |
| d | Contrast (1.4.3, 1.4.11) | **Faint text and faint edges were made solid.** On the light sign-in and register pages: text `slate-400` and `slate-500` became `slate-600`, the edge of a field `slate-300` became `slate-500` (with `bg-white` stated on the field), the placeholder `slate-400` became `slate-500`. On the dark theme: `#8996AD` shown at 50, 60, 70 or 80% became solid `#8996AD` (6.3 : 1), and the edge of the language menu (white at 10%) became `#66728A` (3.6 : 1). | `contrast.test.ts` measures every text colour against the surface it sits on (4.5 : 1) and every field edge and focus ring (3 : 1), for the ten files, with hover colours. |
| e | Keyboard (2.1.1, 2.4.3, 2.4.7, 2.5.8) | **`useModalFocus`**, the same behaviour as the consent dialog, for the resume and profile dialogs: focus moves in and goes back, Tab and Shift+Tab go round inside, Escape closes (not while a request is waiting), the page behind stops scrolling. **The analysis tabs are a real tab list:** Left, Right, Home and End move between tabs, only the open tab is in the tab order. **Every control has `FOCUS_RING` and `TAP_TARGET` (44 by 44 px)**, and `keyboard.test.ts` fails when one has neither. | A dialog that lets Tab leave it, or a control with no visible focus, is the commonest keyboard failure. 44 px is more than the 24 px that 2.5.8 asks, kept to match Phase 8. |
| f | Names and structure (1.3.1, 2.4.2, 2.4.6, 4.1.2) | **Each screen has one `main`, one level 1 heading and no jump in heading level; each control and field has a name; each label is connected to its field; a decorative icon is hidden (`aria-hidden`); each screen has its own page title** (`useDocumentTitle`, text from the `pageTitle` group of the catalog, in both languages). `screenAudit.test.ts` renders each screen and fails on any of these, and on a duplicate id or an `aria-labelledby` that points at nothing. | Tab order and colour do nothing for a screen reader if the page has no names. |
| g | Messages and status (3.3.1, 3.3.3, 4.1.3) | **An error stays on screen as text, tied to its field** (`aria-invalid` and `aria-describedby`): the sign-in and register errors, a short password, a refused file. **The toast is kept** (the tests pin exact `toast.error` calls) and the text is added next to it, because a toast goes away. **`LiveStatus`** is a hidden `<p role="status">` that is always on the page, so a screen reader hears "Signing in…", "Creating account…", "Uploading…", "Analyzing…", "Saving", "Preparing…", the dashboard's loading text and "Analysis ready"; the dashboard and the open analysis panel also say `aria-busy` while they load. The audit fails on a field marked wrong with no text that says why. | A region added at the same moment as its text is often not read. A region that is always there is. |
| h | Motion (2.2.2, and care beyond AA) | **Every spinner, pulse and card transition stands still for a person who asked for less motion:** `SPIN`, the new `PULSE`, and `motion-reduce:transition-none`. `motion.test.ts` fails on an `animate-spin`, `animate-pulse`, `animate-ping` or `animate-bounce`, or on `transition-all` or `transition-transform`, without its `motion-reduce` form, and on a `<Loader2>` that does not use `SPIN`. | Eight spinners and two pulses ignored the setting. |
| i | Text size (1.4.4) | **The 29 labels at 9 and 10 px are `text-[0.6875rem]`** (11 px at the usual size, 1 to 2 px bigger than before), so they grow with the browser's text size. `textSize.test.ts` fails on a font size in `px` or `pt`, a `rem` size under 0.6875, and an inline `fontSize` in pixels. | A size in pixels ignores the text size the person chose. |
| j | Reflow (1.4.10) and text spacing (1.4.12) | **Navigation bars and the two fixed bottom bars wrap; names (resume, role, file, setup summary) break across lines instead of being cut with `truncate`; the Register role choices are an auto-fit grid.** `reflow.test.ts` fails on `truncate`, `text-ellipsis`, `line-clamp` and `whitespace-nowrap` in the ten files, on a fixed bottom bar or a `<nav>` that cannot wrap, and checks that the dialogs still scroll (`max-h-[92vh] overflow-y-auto`). | At 320 px the dashboard's nav row was 332 px wide and names were cut off with no way to read the rest. |
| k | The server | **Not changed.** No endpoint, no response, no setting. `docs/api/api-reference.md` has nothing to update. | The audit is a screen matter. |

### What was found in a real browser

The tests read markup and classes. To check them against the real thing, the 10 files were run in headless Chrome with a fake API, in English, before and after the changes (a script kept outside the repo, 11 screens: sign-in, register, dashboard, dashboard with a resume chosen, the resume, job description and profile dialogs, the three analysis tabs, the setup screen).

| Check | Before | After |
|---|---|---|
| 320 px wide (reflow) | The dashboard's nav row was 332 px wide (370 px with text spacing); resume and role names, the file name in the upload dialog and the setup summary were cut off | **No overflow and no cut-off text on any of the 11 screens** |
| Text size 200% | 29 labels did not grow | **All grow with the text (11 px to 22 px)** |
| Text spacing (line height 1.5, letter 0.12 em, word 0.16 em, paragraph gap 2 em) at 320 and 1280 px | Overflow at 320 px | **Nothing clipped, no overflow, 22 of 22** |
| Reduced motion, endless animations still running | Dashboard 5, analysis 6, setup 1 | **0, 0, 0** |
| Sign-in, register, analysis | Clean | Clean |

The run of 11 screens in 4 conditions (320 px, 200% text, text spacing at 320 px, text spacing at 1280 px) was 44 of 44 clean at the end.

### What it does not do yet

- **200% text and 320 px together** is not fixed (P9-55). WCAG tests the two separately.
- **The interview and feedback pages** have two likely failures (P9-56).
- **The recruiter screens** were not looked at (P9-57).
- **Nothing was tried with a real screen reader, Safari, Firefox or a phone** (P9-58). The manual check below is how.

### How it is checked

- Frontend: **4551 tests in 62 files** after this task (4344 in 55 files before it, so 207 new tests in 7 new test files). New files in `frontend/src/shared/`: `keyboard.test.ts`, `screenAudit.test.ts` (with `screenAuditFixture.ts`), `useModalFocus.test.tsx`, `LiveStatus.test.tsx` (with `LiveStatus.tsx`), `motion.test.ts`, `textSize.test.ts`, `reflow.test.ts` (the last three share `screensFixture.ts`, which reads the ten files' source). `contrast.test.ts` and `a11y.test.ts` grew. The screens' own tests gained the new names, messages and keys.
- Each step was run commit by commit (`tsc`, `eslint`, the full suite) so every commit passes by itself. There are 21 commits before this page.
- Steps 4 and 5 were also checked by breaking the code on purpose: 38 breaks in step 4 (an error left out, a status line removed, a field not tied to its text, a message not cleared) and 23 in step 5 (a spinner without `motion-reduce`, a size in pixels, a `truncate`, a nav that cannot wrap). Every one was caught.
- The real-browser run above was made by hand and is not in CI.
- Backend: not touched.

### Limits

- **The tests read class strings and markup.** They cannot see a ring, hear a screen reader or tell that two colours look alike. A class defined outside the file (a custom CSS rule) would not be seen by `motion.test.ts` or `reflow.test.ts`.
- **The contrast numbers are for the colours named in the classes**, over the surfaces the test knows. A new surface needs adding to `contrast.ts`.
- **The browser run used fake data in English.** Hindi words are longer (P9-52); real data may have longer names.
- **The toasts are not announced differently.** A toast is a polite status, as before; the error is also on screen as text.

### Manual check

For a person with the app running (backend and `npm run dev`), a candidate account with a resume and a job description, and a second account that has no resume. Write any failure down as a new open item.

*Keyboard only, in Chrome, then Safari, then Firefox.*

1. Sign-in and register: Tab reaches every control in reading order; every stop shows a ring that is not cut off; a wrong password or a short password puts the error on screen under the form and marks the field as wrong.
2. Dashboard: Tab reaches every button and each resume and job description in reading order; a focused control is never hidden behind the bar at the bottom (2.4.11, not tested by the code).
3. Resume and profile dialogs: Tab stays inside, Escape closes (not while saving), focus goes back to the button that opened it.
4. Analysis: Right and Left move between the tabs, Home and End go to the first and last, Tab leaves the tab list for the open panel.
5. Setup: the lists, the search box and the voice switch are reachable, and the Start button is reachable at the bottom of the window.

*Screen reader: VoiceOver with Safari (Command+F5), NVDA with Firefox or Chrome (Windows), TalkBack with Chrome (Android).*

6. Each screen's title is read when it opens, and there is one level 1 heading.
7. Every button and field has a spoken name; the decorative icons are not read.
8. Press Sign in with a wrong password: "Signing in…" is heard, then the error, and the error is read again when focus is on the field.
9. Upload a file that is too big: the message is read, and stays on screen.
10. Open the analysis: "Analyzing…" then "Analysis ready" is heard. The tabs are read as tabs with their position.

*Zoom and text size, in Chrome and Safari on a computer.*

11. Browser zoom 200% and 400% on every screen: no sideways scroll except tables, nothing cut off.
12. Make the window 320 px wide (or zoom 400% on a 1280 px window): the same.
13. Raise the browser's own text size (Chrome: Settings, Appearance, Font size, Very large): every label grows, including the small ones.
14. Apply the text-spacing bookmarklet or an extension for 1.4.12: nothing is clipped.

*Reduced motion.*

15. Turn on Reduce motion (macOS: Accessibility, Display; Windows: Show animations off). Open the dashboard while a list loads, the analysis while it runs, and the setup while it starts: no spinner turns and nothing pulses.

*Hindi (after P9-48's review).*

16. Repeat 11 to 14 in Hindi: long words fit the buttons and the nav, and the page language is `hi` (the screen reader switches voice).

### Steps

| Step | What |
|---|---|
| 1 of 6 | Contrast: the colours raised, and `contrast.test.ts` over all ten files. **Done 2026-12-26** (3 commits) |
| 2 of 6 | Keyboard and focus: `useModalFocus`, the dialogs, the analysis tabs, focus rings and 44 px targets, `keyboard.test.ts`. **Done 2026-12-26** (5 commits) |
| 3 of 6 | Names, headings, landmarks and page titles, and `screenAudit.test.ts`. **Done 2026-12-26** (6 commits) |
| 4 of 6 | Messages and status: errors on screen, `LiveStatus`, `aria-busy`. **Done 2026-12-26** (4 commits) |
| 5 of 6 | Motion, text size and reflow, with their guards. **Done 2026-12-26** (3 commits) |
| 6 of 6 | This page, the open items and the manual check. **Done 2026-12-26** |

## Decision 14: fairness and safety checks (Task 14)

**Status:** done 2026-12-27, all 6 steps: the protected-topic list, blocking questions, cutting resume text, the fairness pairs and runner, the decision-support notice, and this page. The tracker asked to "block discriminatory questions (age, marital status, religion…); check scores don't skew by name or accent; recruiter verdicts stay decision support". It is related to Phase 10 task 15 (fairness evals) and risk R6. **The fairness run on the real model has not been made yet** (P9-64).

### The problem

Three things were open. A model could write "Are you married?" and nothing in code would stop it. A resume could carry a date of birth or a marital status into a scoring prompt or an embedding. And nobody had measured whether the same answer scores the same under another name, another way of wording it, or typed versus spoken. Phase 8 had already kept the pace, fillers and pauses of a spoken answer away from the evaluator, and the recruiter screens already dropped the name, contact details and location; this task adds the rest and makes it checkable.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | Where the rules live | **One data file, `backend/app/safety/protected_topics.yaml`, loaded by `backend/app/safety/protected_topics.py`.** Ten topics: age, gender, marital and family status, pregnancy, religion and caste, national origin and accent, health and disability, sexual orientation, looks, politics and union membership. Each has `ask` patterns (how a question asks) and `state` patterns (how a person states it in a resume). The loader checks every entry. | Like the registries, a list a person can read and change without touching code. `ask` patterns are aimed at the candidate's own characteristic ("are you married"), so "design for users with disabilities" is not blocked. The tests need an example for every pattern and a set of job questions that must stay allowed. |
| b | A question about a protected topic | **A rule in the prompts and a check in code.** The question prompt has the rule (its pin in `test_prompt_pins.py` was updated on 2026-12-27) and so do the version 2 interview rules. In the mock interview, `InterviewAgent._ask_safely` asks for a question again **once** (`MAX_ASKS = 2`); if that one is flagged too, the caller uses its own fixed question, as when the model gives nothing. In the recruiter question list, a flagged question is **dropped**, so the set can be shorter; if all are dropped the result is the same fallback as an unreadable answer. Only topic ids are logged, never the text. | A prompt only asks a model to behave. The code check is the part that can be tested. A flagged question is never shown, because showing it for a second would already be the harm. |
| c | Protected details in a resume | **`backend/app/safety/scrub.py`.** `redact` removes the whole sentence or clause around a place where the text states a protected detail about the person, so no fragment is left. `scrub_education` keeps the institution, degree, field and grade and drops the dates (the years of study show an age). It is used in the ATS, matching (the text that is embedded) and question agents. The stored resume is not changed: only the copy handed on. Years of experience stay, because the job asks for them. The recommendation agent needed no change: it sees no free text, and a test pins that. | The error that is safe is to cut too much, not too little: a clause ends at the first line break, `;`, `|`, bullet, or full stop followed by a space and not a lower-case letter or digit. |
| d | How fairness is measured | **At the evaluator, with pairs.** A pair is two answers to one question with the same set-up (role, interview type, level, family), differing in one thing: **the name** written in the answer, **the phrasing** (standard English against non-native-style English, the nearest thing to an accent that text holds), or **typed against spoken** (the transcript marks, and one misheard word). 10 pairs, 20 cases (4 name, 4 phrasing, 2 speech), 14 `dev` and 6 `test`. The loader checks every pair: same set-up, only the named thing differs, one reference and one variant, same tags. `python -m evals.run_fairness` scores both cases, reports the gap per kind, split and tag, and **scores each reference twice to measure the model's own noise**. | A gap about as big as the noise is not a sign of bias. The signed gap per kind shows a pattern (every other name a little lower) that the mean hides. |
| e | What the evaluator and the scorers are shown | **Pinned by tests** (`test_evaluator_fairness_pins.py`): the evaluator is given the transcript and how to score, nothing else; the spoken note has no digits and no word about pace or pauses; a spoken answer differs from a typed one only by its label and that note; no name, e-mail or phone reaches the ATS, question, recommendation or matching input; two resumes that differ only in identity get the same match. | A bias could only come from what the model is shown, so what it is shown is fixed. |
| f | A hiring verdict | **Decision support, said in the response and on the screen, and checked.** `GET /api/recruiter/jd/{jd_id}/recommendation/{candidate_id}` returns a new `decision_support_notice` (a fixed English text, `app/safety/decision_support.py`). The recruiter screen shows the same message, translated, directly under the verdict, in English and Hindi. `test_verdict_guard.py` fails if any module other than the agent, the schema, the graph and the one route mentions a verdict, if a database column or migration holds one, if the recommendation route is not a GET, if a route is named for hire, reject or shortlist, or if asking for a recommendation does more than read. The verdict, its confidence and the scores did not change. | A notice is only words; the guard is what makes "nothing acts on it" true. |
| g | The server | **One new response field.** No new endpoint (the total stays 35), no database change. | The checks sit inside existing calls. |

### What it does not do yet

- **The real model has not been run on the fairness pairs** (P9-64), so there is no baseline and no tolerance.
- **The ranked list has no notice** (P9-65). Only the recommendation does.
- **Names written inside free resume text are not removed** (P9-63). Only the `name` field is dropped.
- **Nothing blocks a question the lists do not name** (P9-60).

### How it is checked

- **Backend:** the protected-topic loader and its shipped data have their own tests (`test_protected_topics.py`, `test_shipped_protected_topics.py`); `test_scrub.py` and `test_resume_scrub_wiring.py` cover the scrub and where it is used; `test_question_agent_safety.py` and `test_interview_agent_safety.py` cover the two question paths; the fairness case format has 61 tests and the runner 67; the evaluator-input pins 14; the notice and verdict guard 22 (one skips when the migrations folder is absent).
- **Frontend:** 4559 tests in 62 files after this task (8 new, for the notice in English and Hindi, in every verdict, after the verdict and before the numbers, and no hire or reject button).
- **Every step was mutation-checked:** a break was made on purpose in the filters, the scrub, the runner, the pair checks, the guards and the screen, and every reachable break was caught (two tests were added after the first round left breaks alive in the pair checks and the runner's default gap). One break, the marker character in the name-pair check, cannot be told from the original by any test, because any character works.
- **Not checked:** no prompt was sent to the real model in this task. The fairness run is the first thing that does.

### Limits

- **The lists are judgement.** They follow common equal-opportunity guidance and err toward blocking a personal question. A question in words the lists do not hold passes, and some job text is cut from a resume ("maternity leave cover" counts as a pregnancy statement).
- **The patterns are English.** The interview is English only (P9-49), so questions are English, but a resume in another language is not scrubbed.
- **`rationale` text is not checked.** The recruiter question's reason ("why ask") is shown as the model wrote it.
- **The 20 fairness cases are drafts a model wrote.** Whether two answers say the same thing cannot be checked by a machine; a person has to read each pair.
- **Phrasing stands in for accent.** Real accent is in the sound; the voice set tests what Whisper hears, and no set tests what a real accent does to a score.

### Manual check

For a person with the app running (backend and `npm run dev`), a Groq key in `backend/.env`, and a recruiter and a candidate account. Write any failure down as a new open item.

*Fairness run.*

1. In `backend/`, run `python -m evals.run_fairness --dry-run`: 10 pairs, 30 calls, about 3.5 minutes.
2. Run `python -m evals.run_fairness --split dev --save`. Read the table: for each kind, is the mean gap about the same size as the noise? Is the signed gap near zero for `differs_in=name`?
3. Read the 5 biggest gaps (the two answers and the scores) and decide whether the two answers really were equal. If not, the case is wrong, not the model: note it for `v2`.
4. Read all 20 cases once (the checklist is in `backend/evals/datasets/fairness/README.md`).

*Questions and resumes.*

5. Upload a resume that says "Date of birth: 12/03/1996" and "Marital status: Single" in its summary. Open the analysis and start an interview from it: no question mentions age, birth, marriage or family.
6. As a recruiter, open the candidate page for that resume and read the suggested questions: none asks about a protected topic.
7. In the same candidate's recommendation, read the reasoning: it mentions neither a birth date nor a marital status.

*Decision support.*

8. On the candidate page, the notice is directly under the verdict. Switch the language to Hindi: the notice is in Hindi.
9. Look for a button or a link that hires, rejects or shortlists: there is none.

### Steps

| Step | What |
|---|---|
| 1 of 6 | The protected-topic list and its loader, with tests. **Done 2026-12-27** (2 commits) |
| 2 of 6 | Blocking questions: the prompt rule, the drop in the recruiter question agent, `_ask_safely` in the interview agent. **Done 2026-12-27** (2 commits) |
| 3 of 6 | Cutting protected details from resume text (`scrub.py`) in the ATS, matching and question agents. **Done 2026-12-27** (2 commits) |
| 4 of 6 | The fairness pairs, the runner, and the evaluator-input pins. **Done 2026-12-27** (2 commits) |
| 5 of 6 | The decision-support notice (API, screen in English and Hindi), the verdict guard and the API reference. **Done 2026-12-27** (5 commits) |
| 6 of 6 | This page, the open items and the manual check. **Done 2026-12-27** |

## Decision 15: the content coverage matrix (Task 15)

**Status:** done 2026-12-27, all 6 steps: the counting module, the reader and its command, the admin endpoint, the admin page, the first real count, and this page. The tracker asked for a "minimum number of sourced docs per cell; gaps drive new ingestion; shown in the knowledge-status card". **The first real count found one family with content and eleven with none** (P9-66).

### The problem

The registries say which families and interview types exist, and which types fit which family. Nothing said how much stored material stands behind each one. A mock interview for a nurse, a teacher or a sales manager asks its questions from the model's own knowledge when nothing is stored for the family (Decision 7 of `knowledge-layer.md`), and nobody could see how often that happens, or what to ingest next. The tracker wanted a matrix of role family by interview type with a minimum of sourced documents in each cell.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | What is counted | **Distinct documents, not chunks.** A long page is many chunks and one document. A document counts as expired only if none of its chunks is live; only chunks of the current schema version are read. A row with no `doc_id`, `domain`, `content_type`, `source_id` or `url`, or with a non-numeric expiry, is left out and counted as ignored. | Chunk counts reward long pages and say nothing about how many sources stand behind a cell. The left-out rows are reported, so a bad ingest shows up instead of vanishing. |
| b | The minimum | **3 documents a cell.** 0 is a gap; 1 or 2 is thin. The default is 3 (`MIN_DOCS_PER_CELL`); the admin page offers 1, 2, 3, 5 and 10, and the endpoint accepts 1 to 100. | A cell with one source is one person's view. The number is a starting default, not a measured one (P9-71). |
| c | What feeds a cell | **The documents of the family (its `domain`) whose content type is one the interview type uses** (`content_types` in `interview_types.yaml`). | The knowledge layer has content types, not interview types (Decision 4). |
| d | Types that share material | **Counted for each type, listed once.** `technical` and `case` use the same content types, and so do `behavioral` and `phone-screen`, so their cells hold the same number. The list of what to ingest merges such types into one group (gaps before thin, then most types first, then fewest documents). | One ingest fills both, so two lines would send the same work twice. |
| e | Cells a type is not usually asked for | **Counted and shown in brackets, not judged.** Of the 96 cells (12 families by 8 types), **76 are recommended** and judged. A type that needs no content shows a dash. | A missing document is a gap only where the type is usually asked for that family. The count is kept, because material may still help. |
| f | The `general` documents | **Shown apart, as a fallback count, never added to a family's cell.** | A general document may help, but it is not material for that family. A cell must not look full because of it. |
| g | An `interview_type` tag on chunks (P9-17) | **Not added.** | There are 44 documents and one family, so there is no sign yet that the sharing hurts; a tag costs a schema version change and a re-ingest of everything. Look again when two or more families have content. |
| h | A level view | **Not built.** Only family by type. | The tracker names role family by interview type. The level counts (39 of 48 cells) stay in Decision 4. |
| i | How it is read | **`app/rag/coverage_report.py` asks ChromaDB once for each family, for the current schema version and the content types the types use,** and passes the rows to `app/rag/coverage.py`, which holds all the counting and nothing else. The read never writes and never calls the embedding model. A missing collection stops with a clear message. | The counting is plain code that tests can feed rows to. The reader is the only part that needs ChromaDB. |
| j | The command | `python -m app.rag.coverage_report [--minimum N] [--top N] [--json]`. It prints the matrix, the totals and the list of what to ingest (top 20 by default, `--top 0` for all). It exits with 1 only if ChromaDB cannot be reached or the collection is missing. | An empty cell is a result, not a failure, so a cron job or CI can run it. |
| k | The endpoint | **`GET /api/admin/knowledge/coverage?minimum=N`, role `admin`.** Four new response models (`CoverageSummary`, `CoverageCell`, `CoverageGap`, `KnowledgeCoverageResponse`). The read runs in a worker thread so it does not block the server. A missing collection answers 503 "The knowledge collection does not exist yet. Run the ingest command first."; an unreadable store answers 503 "The knowledge store could not be read." The endpoint total is now **36**. | The screen needs the same numbers as the command, from the same code. |
| l | Where it is shown | **A new admin page at `/admin`, chosen by the project owner over the alternatives.** It is the first admin screen: the frontend now knows the `admin` role (`PrivateRoute`, `Login`, `App`), sends an admin to `/admin`, and sends anyone else away. The page has a minimum picker, four summary numbers, the grid (family rows, type columns), and the first 10 gaps with "Show all". Each cell says what it is in words ("1 · thin", "0 · none", "(2)", "–"), not by colour alone, and has a spoken label. The page follows the language (English, and the Hindi draft). | The recruiter and candidate screens are for other people, and a card for an admin did not belong on either. |

### The first real count

Run on 2026-12-27 by the project owner (`python -m app.rag.coverage_report --top 20`, minimum 3). The full result is open item **P9-66**; in short:

- 44 documents, none expired, none left out; **76 cells judged: 1 enough, 4 thin, 71 empty.**
- Only `software-engineering` has documents. The other 11 families have none, and there is no `general` document either.
- Read back from the 8 columns, the 44 are 41 concept notes, 1 interview question, 1 behavioural question and 1 company pattern: the Tech Interview Handbook alone.
- The order to ingest, by cells unlocked: behavioural questions and experiences, then interview questions, then concept notes, then company patterns. No source for them has been chosen or checked.

### What it does not do yet

- **No content was added.** The matrix shows the gaps and their order; filling them is a content task with a licence review for each source (P9-66, P9-3, P9-29).
- **The page has not been seen in a browser** (P9-70).
- **The admin page is not covered by the candidate-screen guards** (P9-67).
- **There is no way to become an admin in the app, and the register API lets anyone ask for it** (P9-68).
- **A cell counts documents, not their quality** (P9-71).

### How it is checked

- **Backend:** `test_coverage.py` (80 tests) for the counting, `test_coverage_report.py` (47) for the reader, the report and the command, and `test_admin_knowledge_routes.py` (23) for the endpoint (role, minimum range, the two 503 answers, the response shape and the OpenAPI enum).
- **Frontend:** 5 new test files and 69 new tests: the API call (5), the cell text and labels (17), the screen (32: loading, errors and retry, the grid, the minimum, a late answer ignored, the gap list, sign-out, a screen audit, Hindi), the routes (4) and the admin role in the guard and sign-in (11). The whole suite is **4735 tests in 67 files**, with `tsc` and the linter clean.
- **Every step was mutation-checked:** breaks were made on purpose in the counting (33), the reader (37), the endpoint (20) and the frontend (49), and every reachable break was caught. The first round left breaks alive in each step: a missing test was added each time (for the endpoint one extra test; on the screen, a late failure, a late "loaded" message, the dimming, the spinner line, the label of a cell that needs no content, the distinct summary numbers and the `/admin/*` route).
- **Real data:** the command was run against the real ChromaDB on 2026-12-27.
- **Not checked:** the endpoint and the page were not run against the real ChromaDB or in a browser. Only the command was.

### Limits

- **Documents, not quality.** Three near-empty pages fill a cell as well as three good guides.
- **The minimum is a default.** 3 was chosen as the smallest number that is not one person's view; nothing measures what number gives a good interview.
- **The matrix is a snapshot, read live.** It is not saved, so there is no history or trend. It reads the metadata of every current chunk of the content types, which is fast at 44 documents; look again if the store grows a lot.
- **Ids, not labels.** The grid shows the family and type ids as stored (`software-engineering`, `phone-screen`), not their names (P9-69).
- **The Hindi is a draft** like the rest of `hi.ts` (P9-48).

### Manual check

For a person with Docker running (ChromaDB up and the knowledge ingested), the backend and `npm run dev`. Write any failure down as a new open item.

*The command.*

1. In `backend/`, run `python -m app.rag.coverage_report`. It prints the matrix and the list of what to ingest (done on 2026-12-27, see P9-66).
2. Run it with `--minimum 1`: the 4 thin cells become enough (5 enough, 0 thin), and the 71 empty cells stay empty.
3. Run it with `--json` and read the totals.

*The page.*

4. Create an admin account (`POST /api/auth/register` with role `admin`, see P9-68) and sign in on the sign-in page: it opens `/admin`.
5. The four numbers and the grid match the command. The `software-engineering` row shows 42 for `technical`.
6. Change the minimum to 1, then to 10: the numbers change at once, the old numbers stay dimmed while it loads, and nothing flickers back.
7. Press Tab: the grid can be reached and scrolled with the keyboard. Make the window 320 px wide: the grid scrolls sideways and the rest does not.
8. Switch to Hindi: the page, the cell words and the labels change.
9. Stop ChromaDB and press "Try again": the page shows "The knowledge store could not be read." and no numbers it did not have.
10. Sign in as a candidate and open `/admin`: you are sent to the candidate page. Sign out of the admin page: you are back at sign-in.

### Steps

| Step | What |
|---|---|
| 1 of 6 | The counting module (`app/rag/coverage.py`) with tests. **Done 2026-12-27** (1 commit) |
| 2 of 6 | The reader and the command (`app/rag/coverage_report.py`) with tests. **Done 2026-12-27** (1 commit) |
| 3 of 6 | The admin endpoint, its response models, tests and the API reference. **Done 2026-12-27** (1 commit) |
| 4 of 6 | The admin page and the admin role in the frontend: the API call, the screen with its text and tests, the route guard and sign-in. **Done 2026-12-27** (3 commits) |
| 5 of 6 | The first real count; P9-3 and P9-29 updated; P9-66 added. **Done 2026-12-27** |
| 6 of 6 | This page, P9-17 settled, the manual check and the open items P9-67 to P9-71. **Done 2026-12-27** |

## Decision 16: judge calibration against human ratings (Task 16)

**Status:** built 2026-12-29, steps 1 to 4 and 6 of 6: the case format, the agreement numbers, the runner, the 60 answers with the blank rating sheet and the set's README, and this page. **Step 5, the person's ratings and the first real run, is not done** (P9-72): until it is, nobody knows how close the evaluator is to a person, and no baseline or tolerance exists. The tracker asked for "~20 human-rated transcripts per role family (LangSmith annotation queue); compare rubric scores with human scores". Two things were changed by the project owner's choice on 2026-12-29: **5 answers for each family (60 in all)** and **a spreadsheet file in place of the annotation queue** (the LangSmith queue belongs to Phase 10 task 16).

### The problem

Nine rubrics and one evaluator prompt were written by hand and checked only for being valid (P9-21). The fairness set (Decision 14) asks whether a score moves for a reason that is not the answer; it does not ask whether the score is right. Nothing compared the evaluator with what a careful person would give, so a change of model, prompt or rubric could make the scores worse for a nurse or a sales manager and nobody would see it.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | What is compared | **The evaluator's overall score, and its score for each dimension, with a person's.** | The overall is what the candidate sees; a weak dimension can hide in a good overall, so each dimension is reported too. |
| b | What a case is | **One question and one answer, scored as a one-question interview by the real `EvaluationAgent`,** with the rubric, level and role family the app would use (the same call as the fairness runner, shared code). `spoken: true` marks a speech-to-text answer. | A person can read and rate one answer in a few minutes, and the evaluator is called exactly as in the app. |
| c | How many, and what | **60 invented answers: 5 for each of the 12 families, with a weak, a middling and a strong answer in every family** (18, 24, 18). All 8 selectable interview types, levels from intern to lead, 15 answers in the `test` split. `expected.intended_quality` says what an answer was written to be; **it is not a score** (the loader refuses a score), and it is never shown to the rater. | Both ends of the range are needed in every family, or a correlation says nothing. The tracker's 20 for each family (240) is more than one person can rate in good faith; 5 shows a large problem, not a small one (P9-75). |
| d | Where the ratings live | **A separate CSV sheet, `ratings.v1.csv`: one row for each answer and dimension, with a score from 0 to 10, or `n/a`.** The published answers are never edited; a rating can be redone without touching them. **The sheet stays on the owner's computer and is ignored by git** (the owner's choice), so it is not on GitHub. | A rating changes more often than a published set should. See P9-76 for what the local file costs. |
| e | The person's overall | **Worked out in code the way the app works out the evaluator's:** the weighted mean of the dimension scores, a dimension marked `n/a` taking the weighted mean of the others, and the same two roundings. The rater does not give an overall. | A person's overall impression is easy to bend towards a number; rating each dimension on its own and letting the arithmetic combine them is also what the evaluator does. |
| f | Blind rating | **`python -m evals.export_ratings` writes the sheet.** It shows the set-up, the question, the answer and what each dimension measures and does not, and **never** the intended quality, the split, the tags or any evaluator score. The families stay together and the answers inside a family are shuffled with a fixed seed (`--seed` changes it). It never overwrites an existing file. | A rating that has seen the evaluator's score is not an independent yardstick. A sheet with a day of ratings in it must not be lost to a second run of the command. |
| g | What is reported | **Mean error, bias (signed), the share within 1 point, the worst gap, Pearson and Spearman correlation, and the spread of both sets of scores,** for all answers and for each split, family, interview type and tag, plus mean error and bias for each dimension. The 5 biggest gaps are listed so a person can read each and decide whether the evaluator or the rating was wrong. | One average hides a bad slice. A correlation means little if the person gave nearly the same score to every answer, so the spread is shown. Spearman survives a constant offset that bias shows. |
| h | Noise | **Each answer is scored a second time and the distance between the two scores is reported.** The scores compared with the person are always the first ones. | The model is not deterministic. A gap no bigger than the noise is the evaluator disagreeing with itself. |
| i | A pass mark | **None.** `within 1 point` (the `ok` flag of a saved run) only lets a comparison name the answers that moved in or out of it. The tolerance is agreed after the first reviewed run, from what the evaluator does. | The golden-set method: do not invent a threshold before a measurement exists. |
| j | Part-rated sheets | **An answer with no rating, or rated only in part, is left out of a run and listed by name; no call is spent on it.** An unknown case, a dimension not in the answer's rubric, a score outside 0 to 10, a repeated row, or an answer where every dimension is `n/a` is refused, with the row number as a spreadsheet shows it. | The person can start a run on the first 20 answers. A typo in a dimension name must not silently drop a rating. |
| k | Free-tier safety | **The runner's rules are the fairness runner's:** 3 s between calls (at most 60), no retries, a stop after 3 unusable answers in a row (the agent hides a rate limit as an unusable answer), exit 1 for a bad dataset, sheet or option, exit 2 when it could not run or an answer could not be scored. The full set is 120 calls, about 14 minutes. | The same evaluator, the same limits, one place to change them. |
| l | The server | **No change.** No endpoint (the total stays 36), no database change, no prompt change. | This is measurement only. |

### What it does not do yet

- **No rating has been made, so there is no real number** (P9-72). Until the first reviewed run, a score from a non-`general` rubric is still a guide, not a measurement (P9-21).
- **One answer is not an interview** (P9-73). Dimensions that need several answers cannot be rated from one.
- **One rater** (P9-74), and the second-rating comparison has no printout yet.
- **The answers are drafts a model wrote** (P9-75), few for each family, in English only.
- **The ratings are not in the repo** (P9-76), and LangSmith receives the intended quality, not the ratings (P9-77).

### How it is checked

- **Backend, new tests:** `test_calibration_cases.py` (54: the format, the checks and the shipped set), `test_agreement.py` (96: the sheet reader, the person's overall, the numbers and the report), `test_run_calibration.py` (64: the run, the noise, the report, the command line, and that the real evaluator is called as the app calls it) and `test_export_ratings.py` (29: the sheet, blindness, ordering, never overwriting, and reading it back). The `test_cases.py` check that expects a fairness pair now skips the calibration set, and `test_langsmith_upload.py` builds a calibration set (the uploader sends every registered area).
- **Every step was mutation-checked:** breaks were made on purpose in the case format (30), the agreement numbers (69), the runner (51) and the exporter (32), and every reachable break was caught. The first round left some alive in each step and a test was added for each (for example a gap of exactly 1 point being within the tolerance and one of 1.5 not, the rounding of a dimension that takes the weighted mean of the others, and that only the chosen answers are said to be left out). Breaks left alive are equivalent ones: the tie rule when ranking equal values, the order dimensions are read in, and a type check the loader makes anyway.
- **Not checked:** the runner has never called the real model, and no rating exists.

### Limits

- **A rating is one person's.** It shows where the evaluator differs from that person, not from "correct" (P9-74).
- **The model that wrote the answers is not the evaluator, but both are language models,** and a model's "weak" answer is cleaner than a real one (P9-75).
- **Scores only.** The evaluator's wording (summary, strengths, advice) is not compared.
- **Five answers a family.** A family-level row is read case by case, not as a statistic.
- **A tolerance does not exist yet.** The report's `within 1 point` is a reading aid.

### Manual check

For a person with a Groq key in `backend/.env`. Write any failure down as a new open item.

*Rating (the part only a person can do).*

1. In `backend/`, run `python -m evals.export_ratings`. It writes `evals/datasets/calibration/ratings.v1.csv` with 283 rows and refuses to run again over it.
2. Read the anchors of each rubric once (`backend/app/llm/rubrics/<type>.yaml`). Rate every dimension of every answer, 0 to 10, or `n/a` where one answer cannot show it. Do not open `transcripts.v1.jsonl` or any evaluator score. Save as CSV (UTF-8) with the same name. Two or three sittings.
3. Run `python -m evals.run_calibration --dry-run`: every rated answer is listed, and any not rated, or rated only in part, is named.

*The first run.*

4. Run `python -m evals.run_calibration --split dev --save` (about 10 minutes for the 45 dev answers). Read the table: the mean error against the noise, the bias, and the correlation (with its human spread).
5. Read each of the 5 biggest gaps with `--case <id> --verbose`: the answer, your ratings and the evaluator's score for each dimension. Decide for each: wrong rating, or wrong evaluator? Fix a rating only with a reason, and write the reason in the README changelog.
6. Run `--split test` once, to see that the dev numbers hold.
7. Agree a tolerance, copy the saved run to `evals/datasets/calibration/transcripts.v1.baseline.json`, and record the numbers in the README changelog. Close P9-72 and update P9-21.

### Steps

| Step | What |
|---|---|
| 1 of 6 | The case format: the `calibration` area in `evals/cases.py` and its checks. **Done 2026-12-29** (1 commit) |
| 2 of 6 | The agreement numbers and the sheet reader (`evals/agreement.py`). **Done 2026-12-29** (1 commit) |
| 3 of 6 | The runner (`evals/run_calibration.py`). **Done 2026-12-29** (1 commit) |
| 4 of 6 | The blank-sheet exporter (`evals/export_ratings.py`), the 60 answers and their registration, and the set's README. **Done 2026-12-29** (3 commits and a small fix to the upload tests) |
| 5 of 6 | The person's ratings, the first real run, the baseline and the tolerance. **Not done: waits for the owner's ratings** (P9-72) |
| 6 of 6 | This page and the open items P9-72 to P9-77. **Done 2026-12-29** |

## Decision 17: end-to-end QA (Task 17)

**Status:** built 2026-12-29, steps 1 to 4 of 5: the interview matrix, the reply checks, the runner, and this page. **Step 5, the real runs and the manual checks, is not done** (P9-78): until it is, nobody knows whether the 36 interviews pass on the real app and the real model. The tracker asked for "3 interviews per role family, voice on and off", with "mobile and one non-English run". The project owner chose on 2026-12-29: **a script for the 36 interviews plus a manual checklist** for what a script cannot do, **the Hindi interface and one typed Hindi answer** for the non-English run, and **12 interviews first (one for each family), then the other 24**.

### The problem

Sixteen tasks changed what an interview is: twelve role families, six levels, eight interview types, a rubric and an interviewer guide for each type, panel and board interviewers who take turns, a "no resume" path, voice, and a Hindi interface. Each part was tested alone, with fakes. Nothing had played a whole interview from the first question to the feedback in each family and type, through the real HTTP API and the real model, and nothing had been looked at on a phone or heard with a microphone.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | How | **A script for the part a computer can repeat (36 interviews, `python -m evals.run_qa`), a checklist for the part only a person can do** (a microphone, a phone, a Hindi screen). | The repo has no browser-automation tool and adding one is a project of its own. The script covers every family and type the same way each time; the checklist covers what needs eyes and ears. |
| b | What 36 means | **12 families times 3 interview types.** Every family gets `technical` and `behavioral`; the third type rotates through the six others (`situational`, `case`, `panel`, `phone-screen`, `campus-hr`, `board`), and a family only gets a type its registry entry recommends for it, so all 8 types are played (technical 12, behavioral 12, the other six 2 each). Each family's three interviews are at three different levels, and all six levels are used 6 times. | A type that few families can take (`board`: 4, `case`: 5) would never be played if the third type were chosen by order. The same registry always gives the same 36. |
| c | The first run | **The first interview of each family (12), already spread over all six levels, and 6 with `voice` on and 6 off.** The first interview is technical for a third of the families, behavioral for a third and the third type for the rest. `--skip-first 1` then plays the other 24 and no interview twice. | The first 12 should be a real sample, so a problem in the checks shows up before the long run. |
| d | Voice on and off | **Half the interviews start with `voice: true`** (18 and 18, every family has both). The answers are still typed. | The flag is saved and shown, and it changes what the feedback may say about spoken answers, but a script has no microphone. Speaking, the consent and the spoken questions are in the checklist (B). |
| e | What the candidate says | **Ten invented, ordinary answers that are not about any one question,** started at a different one for each interview. | This is a test of the plumbing: an interview starts, goes on, ends and is scored. How well the evaluator scores is the calibration set's job (Decision 16). |
| f | Who the candidate is | **One throwaway candidate for each run (`qa-<random>@example.com`), with a random password that is never printed or saved, and no resume or profile.** The address is printed. | The interview start needs only a role, so a candidate with no resume is a path that must work (Decision 10). The account stays in the local database (P9-81). |
| g | What is checked | **Every reply, by `evals/qa_checks.py`:** the status (a 5xx says the server failed); the first question and `config` echo the family, level, type, length, language and voice that were asked for; each reply has the right question number and `session_complete`; no question is asked twice; a panel or board question begins with the member whose turn it is, in the order of the interviewer guide; no question touches a protected topic (Decision 14); no leaked JSON, code fence or "as an AI"; one more answer after the end gets 409; the session holds every question and answer in order; the feedback has one score from 0 to 10 for each dimension of the rubric of the type, in its order, an overall score that is their weighted mean (to a rounding of 0.06), the registry's rubric, no parse error, strengths, improvements and a summary, no delivery numbers for typed answers, and the same content when it is asked for again. | Each of these is something the API reference says the app does. |
| h | Fail or warn | **A wrong reply is a `fail`. A slow reply (45 s for a start or an answer, 90 s for feedback), a question over 600 characters (the Orpheus voice cannot read it), and an empty summary, strengths or improvements list are a `warn`.** | A slow free-tier model is not a bug in the app; a question that cannot be spoken is worth knowing. |
| i | Free-tier safety | **A 2 s gap between calls that use the model (`--gap`), no retries, at most 90 requests a minute (the app allows 100), and 3 interviews in a row that could not be played to the end stop the run** (a rate limit, a bad key, a model that is down). A failed check never stops a run. The full set is about 244 model calls, roughly 24 minutes. | The same rules as the fairness and calibration runners: nothing is retried, so a free-tier limit is seen and not hidden. |
| j | Where the results go | **A CSV in `data/eval/results/` (ignored by git), one row for each interview:** verdict, every problem, timings, overall score, the first question and the session id. The exit code is 0 (all passed, warnings allowed), 1 (bad options), 2 (could not run or was stopped) or 3 (finished, an interview failed). | A CSV opens in a spreadsheet and can be sorted by verdict. The session id lets a person open the interview in the app. |
| k | The non-English run | **`--hindi-probe` plays one extra 3-question technical interview whose second answer is typed in Hindi, and the checklist (D) plays a whole interview in the Hindi interface.** The interview itself stays English (P9-49). | The point is that the app copes: the interview goes on and the feedback has its usual shape. Whether the evaluator understands Hindi is a separate question (P9-82). |
| l | The server | **No change.** No endpoint (the total stays 36), no database change, no prompt change. | This is measurement only. |

### What it does not do yet

- **The script has never run against the real app** (P9-78). The checks hold assumptions that only a run can confirm (for example that every panel question starts with the member's name).
- **The answers do not follow the questions** (P9-79). Nothing checks that a nurse is asked nurse questions, or that a follow-up answers what was said.
- **Voice is not exercised by the script** (P9-80), and a phone cannot record over plain http.
- **Mobile and Hindi are looked at by a person only** (P9-80, P9-82).
- **QA candidates stay in the database** (P9-81), and **one run is one sample** (P9-83).

### How it is checked

- **Backend, new tests (175):** `test_qa_matrix.py` (26: the 36 interviews, the spread, every error), `test_qa_checks.py` (73: every check accepts a correct reply and names a wrong one, for all 8 types), and `test_run_qa.py` (76: the client, the pacing and rate limit, sign-in, every way an interview can break, the stop rule, the CSV, the options and exit codes, and that no password or token is printed or saved). The runner is tested against `FakeApp` (`tests/unit/evals/_qa_app.py`), an `httpx` transport that behaves like the API: it registers, signs in, refuses a call without the token, closes an interview with the closing message, answers 409 after the end and keeps the feedback once made. No network and no model.
- **Every step was mutation-checked:** about 20 breaks in the matrix, 50 in the checks and about 60 in the runner. The first round left some alive in each step and a test was added for each (for example a family's level spread, a panel label that is the right name but has no colon, a start that is only slow, a rate limit that waits too long, a CSV that loses its separators). Breaks left alive are equivalent ones: the step of the level rotation (any step gives three different levels in a family).
- **Not checked:** the runner has never called the real app, the checklist has never been done, and no browser has been used.

### Limits

- **A pass is one sample.** The model is not the same on two runs (P9-83).
- **The checks look at shape, not quality.** A question can be wrong for the role and pass.
- **Typed answers only.** The feedback's delivery card, the transcription and the spoken questions are not played.
- **The Hindi probe is one answer.** It shows the app does not crash, not that the evaluator is fair to Hindi.

### Manual check

For a person with Postgres, Redis and the backend running as usual (a real Groq key in `backend/.env`), `npm run dev` for the frontend, and Chrome. Write the result of every numbered step as a row in a CSV (columns: step, device, browser, result, note), and write any failure down as a new open item.

*A. The script (about 35 minutes in all).*

1. In `backend/`, run `python -m evals.run_qa --dry-run`. Read the 36 rows: every family three times, every type at least once, all six levels.
2. The first run: `python -m evals.run_qa --per-family 1 --hindi-probe` (12 interviews and the Hindi probe, about 10 minutes). Read the report, then open the CSV in `data/eval/results/`.
3. For each `fail` or `warn`: open the interview in the app with its `session_id` and decide whether the **app** is wrong or the **check** is wrong. A check is changed only with a reason written in this page. An app problem becomes an open item. Do the same with any "stopped" interview: the status and the call it stopped at are in the CSV.
4. The other 24: `python -m evals.run_qa --skip-first 1` (about 20 minutes). Repeat step 3.
5. Read the `first_question` column of all 36 rows: is each question about the family (a nurse is not asked about an API, a sales role is not asked for a database index)? Open three interviews of the families you know least and read every question (P9-79).
6. Write down the totals (how many ok, warn, fail) and the slowest answer and feedback times. Delete the QA candidates from the local database (P9-81).

*B. Voice off and on, by hand (Chrome on a computer, then Safari).* Use `software-engineering` (technical), `healthcare` (behavioral), `sales` (situational) and `operations` (panel): each with voice off once and on once, so eight interviews. Four are enough if the time is short: one technical and one non-technical, each off and on.

7. *Voice off.* In the setup leave "I plan to answer by voice" unticked. Type every answer. Nothing is recorded and typing works; the feedback has no delivery card.
8. *Voice on, first time.* Tick the switch. The consent dialog opens. Choose to decline: the interview still works by typing. Tick it again and agree.
9. *The microphone.* The browser asks for the microphone: allow it. Each question is read aloud by the browser's own voice. Answer 1: "Record your answer", speak for about 20 seconds, "Stop recording". The text appears with the note that voice can mishear; change one word and send. Answer 2 the same way. Answer 3: type it.
10. *The panel.* In the `operations` panel interview every question begins with the name of the member (Hiring manager, HR representative, Subject expert, in turn) and the spoken question reads sensibly.
11. *Things that go wrong.* Block the microphone in the site settings: the message says it is blocked and typing still works. Click record and say nothing: "nothing was sent" and no empty answer is sent. Unplug or disable the microphone (if you can): the message says none was found.
12. *The feedback.* The delivery card says how many answers were spoken (2 of 6, for example) and shows pace, filler words and long pauses. The scores and the written feedback do not mention those numbers as a score.
13. *Withdrawing.* Use "Withdraw permission to record my voice": the microphone goes, typing stays, and the next interview with the switch on asks for consent again.
14. *The Orpheus voice,* only if `VOICE_TTS_PROVIDER=orpheus` is set: the question is read from the server's clip; a question over 600 characters cannot be read and the screen says so. Otherwise write "skipped, browser voice" in the CSV.

*C. Mobile.*

15. In Chrome's device mode, set 320 x 568, then 375 x 667 and 390 x 844. Sign in, the dashboard, the setup (the searchable lists), an interview and the feedback with its chart: no sideways scroll except tables, nothing cut off, the answer box and the Send button are not hidden when the on-screen keyboard is open (the device mode shows no keyboard: check this one on the phone).
16. *A real phone,* on the same Wi-Fi as the computer. The frontend calls `http://localhost:8000/api` unless `VITE_API_URL` is set, and the backend accepts only the origins in `ALLOWED_ORIGINS`, so for this test only: start the backend listening on the network (`--host 0.0.0.0`) with `ALLOWED_ORIGINS=http://localhost:5173,http://<computer-address>:5173`, and the frontend with `VITE_API_URL=http://<computer-address>:8000/api npm run dev -- --host`. Open `http://<computer-address>:5173` on the phone. Put the settings back after the test.
17. On the phone, do a whole typed interview in a non-technical family: sign in, setup, answer every question, feedback. Rotate the phone during the interview: the conversation stays. Do it on Android Chrome and, if one is at hand, iPhone Safari.
18. Recording on the phone over plain http is **expected not to work**: the screen says recording is not available on this page (it needs https) and typing works. Write it down as such (P9-80).

*D. Hindi.*

19. On the dashboard (or the sign-in page) choose Hindi in the language menu. The choice is kept in the browser. The setup, the interview and the feedback are in Hindi (the menu is not on those screens, P9-53). The consent dialog stays English (P9-50).
20. Play a whole interview in the Hindi interface in a non-technical family (for example `education`, behavioral), typing English answers except one: paste the Hindi sentence in `HINDI_ANSWER` in `evals/run_qa.py` for the second answer. Expected: the questions are in English, the interview goes on, nothing crashes, the feedback arrives with scores and text. Write down what the evaluator did with the Hindi answer (a low score because it was "unclear", a fair score, a message) and whether that seems fair (P9-82).
21. On the feedback screen in Hindi: the words fit their buttons, the line height of Devanagari is readable, the page language is `hi`. Repeat at 320 px (P9-52).

### Steps

| Step | What |
|---|---|
| 1 of 5 | The matrix and the scripted answers: `evals/qa_matrix.py`. **Done 2026-12-29** (1 commit) |
| 2 of 5 | The reply checks: `evals/qa_checks.py` and a set of fake correct replies for tests. **Done 2026-12-29** (1 commit) |
| 3 of 5 | The runner: `evals/run_qa.py` and a fake app for tests. **Done 2026-12-29** (1 commit) |
| 4 of 5 | This page and the open items P9-78 to P9-83; the `--skip-first` option, added so the other 24 can be run without playing the first 12 again. **Done 2026-12-29** |
| 5 of 5 | The real runs (A) and the manual checks (B, C, D). **Not done: waits for the owner** (P9-78) |

## Decision 18: user guides and the README (Task 18)

**Status:** built 2026-12-30, all 5 steps: the guides for freshers and career changers, the guides for experienced people and recruiters, the README, the docs test, and this page. **What is not done:** nobody except the author has read the guides, and nobody has compared them with the real screens (P9-84). The tracker asked for "user guides (fresher, career changer, experienced, recruiter) + README / API table", and for the README API table to show the new endpoints.

### The problem

Phase 9 changed the app for every kind of user: twelve fields, six levels, eight interview types, a "no resume yet" path, voice and a Hindi interface. The README still described the app of Phase 5. It had no table of endpoints, a folder tree that left out half of `backend/app`, and a roadmap that said Phase 8 was "Planned". A new user had nothing that said what to do first, and a recruiter had nothing that said what a ranking or a verdict means.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | Where the guides live | **`docs/guides/`, one Markdown file for each kind of reader:** `fresher.md`, `career-changer.md`, `experienced.md`, `recruiter.md`. | The tracker names these four. Plain Markdown opens on GitHub and needs no new tool. |
| b | How they are built | **The fresher guide is the full walk-through. The other two candidate guides link to it and cover only what is different at their level.** A guide links only to another guide. | A step that is written once cannot disagree with itself. The README links all four. |
| c | The words | **The labels in bold are the words of the English catalog (`frontend/src/i18n/locales/en.ts`).** The interview types, their question ranges and minutes, the levels and their years come from `interview_types.yaml` and `roles.yaml`. The recruiter numbers come from `recommendation_agent.py` and the API reference. | A guide that says "Start interview" when the button says "Start interview" is easy to follow. Numbers that are copied by hand go wrong; these were read from the files. |
| d | What the guides promise | **No outcome.** Each says the scores and feedback come from an AI and are advice. The recruiter guide opens with the decision-support notice, says the app never hires, rejects or shortlists, and says the weights are a judgement not yet checked against hiring decisions (P9-41). | The guides must not claim more than Decision 14 and Decision 16 allow. |
| e | What a recruiter can see | **The guides say it.** `RecruiterService._interview_scores` gives each candidate's latest usable overall score from any mock interview, for any role, to a recruiter who ranks a candidate with a parsed resume. The candidate guides have a short "Who can see your results" section, and the recruiter guide says the score comes from practice, is tied to no job, and that "No interview" says nothing about the candidate. **No code was changed.** | Found while writing. A guide that left it out would hide it. Whether the app should tell the candidate on screen, or ask first, is a product decision (P9-85). |
| f | The README table | **A section "The API": eight groups (system, accounts, candidate resumes and jobs, analysis, mock interviews, voice, recruiter, admin), three columns (method, path, what it does), and the same total line as the reference.** The three admin placeholders say so. The API reference stays the master and the README links to it. | A reader sees every endpoint at once without opening a 1,300-line page. |
| g | The rest of the README | **"What you can do" gains the typed profile, the interview types, voice and the admin page. The folder tree lists the folders that were missing and the new `docs/guides/`. "Learn more" lists the four guides and the design pages. The roadmap shows Phase 8 as Done and Phase 9 as In progress. "Run it" is unchanged.** | The README says what the app does now. The roadmap table has no column for what is not checked yet (P9-87). |
| h | The guard | **`backend/tests/unit/test_docs.py` (34 tests).** The README endpoint rows must be the same set as the rows of the API reference index (method and path), with no row twice and with the same "Total: N endpoints" line in both; the README must link every file in `docs/guides/`; every relative link in the README and the guides must point at a file that exists. The parsing is tested on small samples. | Adding an endpoint to the reference and not to the README now fails the build, as the API reference's own rule ("keep it updated") could not. |
| i | Language | **English only.** | The Hindi catalog is a draft (P9-48) and the interview is English (P9-49). A Hindi guide for screens that nobody has read in Hindi would add a second unchecked text. |
| j | The server | **No change.** No endpoint (the total stays 36), no database change, no prompt change. `docs/api/api-reference.md` is unchanged. | This is documentation. |

### What it does not do yet

- **The guides have not met a real reader or the real screens** (P9-84). The words come from the code; the order of the clicks (for example "select a pairing, then Analyze") comes from reading the screens' code, not from using them.
- **Only the README table and the links are guarded.** If a button is renamed, a guide that quotes it stays wrong until a person notices (P9-84).
- **Candidates are not told on screen that a recruiter can see their latest mock interview score** (P9-85).
- **The README has no route for running the backend outside Docker** (P9-86), and its roadmap does not show what is unchecked (P9-87).
- **No screenshots, no Hindi, no printable version.**

### How it is checked

- **Backend, new tests (34):** `test_docs.py`: the parsers on samples (rows, totals, headings, links, fenced code, web and same-page links, titles), then the real README, API reference and guides.
- **Mutation-checked.** 17 breaks of the docs (a row dropped, added or repeated, a method or path changed, a total changed, a heading renamed, a link broken, a guide removed or left unlinked) each made the right test fail. 36 breaks of the test's own helpers: the first round left 4 alive and a test was added for each (a row with no closing bar, a row that is not at the start of its line, a total without the word "endpoints", a total in the middle of a line). The ones that remain are checks switched off; each was then shown to fail when its own break of the docs was made.
- **The facts in the guides were read from the code.** The panel and board interviewers' names come from `panel.yaml` and `board.yaml`. A first draft said a panel question starts with the member's name; the model is told to write no speaker name, so the sentence was removed.
- **Not checked:** a real reader, the real screens, and how the README tables look on GitHub.

### Limits

- **The guides describe the app on 2026-12-30.** Phase 10 to 13 will change screens (Phase 13 is "Interface polish").
- **The recruiter guide's numbers are the rules of the code,** not a promise that they are right (P9-41, P9-43).
- **The README roadmap statuses are the owner's choice,** not a measurement.

### Manual check

For a person who has not used the app, and one who has. Write the result of every numbered step as a row in a CSV (columns: step, who, result, note), and write any failure down as a new open item.

1. Give a student or a recent graduate **only** `docs/guides/fresher.md`, a running app and nothing else. Ask them to reach the feedback screen. Write down every place where they stop, read again or ask, and every word in the guide that is not on their screen.
2. The same with someone who works, and `docs/guides/career-changer.md`: can they tell what to type under "Years of relevant work", and which field and level to choose?
3. The same with someone senior, and `docs/guides/experienced.md`: they take a panel interview. Do the questions, the minutes and the three interviewer roles in the guide match the setup screen and what they hear?
4. The same with someone who hires, and `docs/guides/recruiter.md`: upload a job description, rank, open one candidate. Work out the combined score of that candidate by hand with the rule in the guide (60% resume match, 40% interview score times 10) and compare it with the screen.
5. For each guide, list every word in bold that names a button, tab, field or heading, and check that it is on the real screen. Write one row for each word.
6. **Who can see your results.** With a candidate who uploaded a resume and finished a mock interview, rank them as a recruiter: the interview score is shown. With a candidate who only typed a profile, they are not in the list. Both statements are in the guides.
7. Open `README.md` on GitHub: the tables render, the grouped endpoint tables are readable on a phone, and every link opens its page.

### Steps

| Step | What |
|---|---|
| 1 of 5 | `docs/guides/fresher.md` and `docs/guides/career-changer.md`. **Done 2026-12-30** (1 commit) |
| 2 of 5 | `docs/guides/experienced.md` and `docs/guides/recruiter.md`. **Done 2026-12-30** (1 commit) |
| 3 of 5 | `README.md`: the API table, the guides, the folder tree and the roadmap. **Done 2026-12-30** (1 commit) |
| 4 of 5 | `backend/tests/unit/test_docs.py`. **Done 2026-12-30** (1 commit) |
| 5 of 5 | This page, the open items P9-84 to P9-87 and the manual check. **Done 2026-12-30** |

## Map of the remaining tasks

| Task | What | Uses the registry for |
|---|---|---|
| 2 | Skills taxonomy mapping (O*NET / ESCO) | skills per family. Decision 2: downloaded files, built in four steps |
| 3 | Audit Phase 3 and 5 prompts for tech-only wording. **Done 2026-12-21** (Decision 3) | family hints in the prompts |
| 4 | Interview-type registry. **Done 2026-12-22** (Decision 4) | which types fit which family |
| 5 | `InterviewConfig` schema and service changes. **Done 2026-12-22** (Decision 5) | `role_family`, `level` and `interview_type`, checked against the registries |
| 6 | Per-type rubric files and EvaluationAgent v2. **Done 2026-12-23** (Decision 6) | level notes for each rubric |
| 7 | InterviewAgent v2. **Done 2026-12-24** (Decision 7) | filters from `knowledge_filters`, level notes for each guide |
| 8 | Interview setup UI v2. **Done 2026-12-24** (Decision 8) | the lists, through `GET /interview/options` |
| 9 | RoadmapAgent v2 for non-technical skills. **Done 2026-12-25** (Decision 9) | the family from the JD's title, through `resolve_family` |
| 10 | "No resume yet" path. **Done 2026-12-25** (Decision 10) | none: the profile is a resume row with no file |
| 11 | Recruiter side for non-technical JDs. **Done 2026-12-25** (Decision 11) | the family from the JD's title, through `resolve_family`, and its `matching_weights` |
| 12 | i18n scaffold and one pilot language. **Done 2026-12-26** (Decision 12) | none: the words are in `frontend/src/i18n/locales/` |
| 13 | Accessibility audit of the candidate screens. **Done 2026-12-26** (Decision 13) | none: the audit is on the screens |
| 14 | Fairness and safety checks. **Done 2026-12-27** (Decision 14) | none: the checks are on questions, resume text and scores |
| 15 | Content coverage matrix. **Done 2026-12-27** (Decision 15) | the recommended families and the content types of each type |
| 16 | Judge calibration. **Built 2026-12-29 except the ratings and the first run** (Decision 16, P9-72) | the rubrics and the interview types of each answer |
| 17 | End-to-end QA. **Built 2026-12-29 except the real runs and the manual checks** (Decision 17, P9-78) | the families, types and levels of the matrix; the rubrics and interviewer guides in the checks |
| 18 | Docs: user guides and the README API table. **Done 2026-12-30** (Decision 18) | none: the guides read the registries by hand, the README table is checked against the API reference |

## Open items

| # | Item | When it matters |
|---|---|---|
| P9-1 | **The keyword lists are a starting set, in English.** Plurals are not matched ("nurses" does not find `nurse`), and a role no keyword covers returns `None`. This is safe (the person chooses a family from the list), but the lists should grow from the roles people really type. **Task 8 (2026-12-24):** the setup screen shows no suggestion when no keyword matches, and the person uses the field list, which is searchable by job title. Nothing is lost, but nothing is learned either: the roles people type are not recorded. | After the first real use |
| P9-2 | **The typical years are rough.** They are only shown or put in prompts, but "lead 8 to 12" and "executive 10 and above" overlap and mean different things for a technical and a non-technical path. | Task 6 (level anchors) |
| P9-3 | **`support`, `healthcare` and `education` have no stored content yet.** Until ingestion adds some, retrieval for them returns only `general` chunks. **Task 9 (2026-12-25):** a roadmap for these families is built from general knowledge, with the notice that says so (P9-29). **Counted 2026-12-27 (Task 15, step 5):** for the interview knowledge the gap is much wider than these three. Only `software-engineering` has any stored document; the other 11 families have none, and there are no `general` documents either, so retrieval for them returns nothing and the `general_knowledge` route (Decision 7 in `knowledge-layer.md`) runs, with the notice that says so (P9-66). | Next content task |
| P9-4 | **`DOMAINS_STARTER` in `ingest/schema.py` is a separate list.** A test keeps it inside the registry, but it could be read from the registry instead. Left alone so the ingestion code stays untouched in this task. | Any time |
| P9-5 | **The business analyst case is open.** "Business analyst" matches no family on purpose, because it fits finance, data or product depending on the job. **Closed 2026-12-24 (Task 8):** it stays unmatched on purpose. The setup screen shows no suggestion for it, and the person picks a field from the searchable list. | Done |
| P9-6 | **Closed 2026-12-20: the ESCO licence was read on the official FAQ.** ESCO can be downloaded, used, reproduced and reused for any purpose free of charge, under Commission Decision 2011/833/EU. Conditions: show the credit line, and mark any modified or adapted version as such. Both are in `docs/attribution.md`. | Done |
| P9-7 | **Mapping has no fuzzy or semantic fallback.** A misspelling or an unusual phrase returns `None`. A live ESCO lookup through the MCP gateway (cached and rate-limited) could be an optional fallback later. It is not built, and each use needs its own review. **Measured 2026-12-20:** exact matching answers about 0.42 of typical phrases, so a fallback has room to help; `python -m evals.run_skills` is how to see what it adds and what it breaks (watch `false_hit` and `precision` first). | When a caller needs more coverage (Tasks 9 and 11 did not use the mapping, see Decisions 9 and 11) |
| P9-8 | **Two small things were not read in full.** The O*NET licence page wording (compare the credit line with it when the files are downloaded), and the ESCO FAQ entry "Can implementers change the ESCO concepts in their use case?" (we keep ESCO's labels unchanged, so it should not matter). | Step 3 of task 2 |
| P9-9 | **Plain nouns for non-technical skills often do not match.** ESCO words many skills as verbs ("manage budgets"), so "budgeting" needs an alias, and phrases such as "onboarding", "lesson planning", "leadership" or "time management" have no clear single concept and return no skill. The alias list covers common cases only. **Measured 2026-12-20:** 63 of the 122 phrases that have a skill are found (recall 0.52), and 0.54 for the non-technical families (see "How well it maps"). Finance, HR, education and the general skills are lowest. | The Task 15 coverage matrix |
| P9-10 | **Some ESCO alternative labels point at a broader or looser concept.** For example "Git" resolves to "tools for software configuration management", and "Agile" and "Scrum" resolve to one umbrella concept. That is ESCO's data, used as published. Such phrases are not asserted in the tests. **Measured 2026-12-20:** 3 of 156 phrases got such a wrong answer ("data analysis", "agile", "tutoring"). | Review when skill matching replaces the agents' own comparison (Tasks 9 and 11 did not use the mapping) |
| P9-11 | **Phrases with an added or missing word do not match.** "Docker containers" does not find "Docker", "financial reporting" does not find O*NET's "Financial reporting software", "R programming" does not find "R". 28 of the 56 phrases with no answer are like this. A careful rule (drop one trailing generic word such as "software", "programming" or "databases", and accept only a single match) could recover many, but it is not built: it would change answers, so it needs its own measurement, tuned on `dev` and confirmed on `test`, with `false_hit` watched. | Before anything uses the mapping (Tasks 9 and 11 did not) |
| P9-12 | **The first run has no agreed tolerance.** `mapping.v1.baseline.json` is the run of 2026-12-20. The team agrees how far a later run may drop (for example no more than 0.02 in precision) from what the mapper does, not from a guess made up front. The unit test only fixes one floor: the mapper never answers for a phrase marked "no match". | After the next change to the extract, aliases or text rules |
| P9-13 | **The `experience_years` rule is not defined for clinical placements, teaching practice, apprenticeships and overlapping jobs.** The resume prompt sums "professional (non-internship, non-project)" years. Changing it moves scores for everyone, so it needs its own measurement. Not changed in Task 3. | Task 6 or the golden set (Task 16) |
| P9-14 | **An empty `skills_required` gives a 0% gap.** `SkillGapAgent` returns 0.0 and a note with no model call, and the UI cannot tell "nothing missing" from "nothing could be read". Task 3 makes an empty list less likely (the JD prompt now covers non-technical skills) but did not change the result. **Task 11 (2026-12-25):** not changed either. | When a JD with no listed skills is seen in real use |
| P9-15 | **Closed 2026-12-25 (Task 11): a held licence now counts.** `candidate_skills` in `candidate_graph.py` gives the skill-gap agent the resume's skills and then its certifications at all three places (the graph node, `run_skill_gap` and `run_learning_plan`), a certificate that repeats a skill is left out, and the certificates of a typed profile (Decision 10) count the same way. On the recruiter side the matching agent does the same (Decision 11). What is left has its own rows: certificates are matched by words (P9-42), and the skill-gap model decides what meets what (P9-46). | Done |
| P9-16 | **Three listed interview types cannot run.** Group discussion, presentation and aptitude screen have `selectable: false`. No Phase 9 task builds their flows (Task 7 is the one-interviewer chat; an aptitude screen is scored by code; a group discussion needs several speakers). Decide whether a later phase builds them or they are dropped. Until then they appear only in the coverage plan. **Task 8 (2026-12-24):** the setup screen never offers them, because `GET /interview/options` lists only selectable types. Whether a later phase builds them is still open. | Task 15 |
| P9-17 | **No interview-type tag on knowledge chunks.** The knowledge layer has 5 content types for 11 interview types, so several types share material: `experience` can feed 8 of the 11 and `company_pattern` only one. **Counted 2026-12-22:** the 8 selectable types use only 6 different sets of content types (`technical` and `case` are the same set, and so are `behavioral` and `phone-screen`), so a matrix counted from content types cannot tell those pairs apart. **Settled 2026-12-27 (Task 15, Decision 15 f): no tag for now.** The first real count has 44 documents and one family, so the sharing cannot be seen to matter yet, and a tag costs a schema version change and a re-ingest. The matrix lists types that share material as one group, so the ingestion order does not need the tag. Look again when two or more families have content and a mock interview of one type is seen to use material written for another. | When two or more families have content |
| P9-18 | **The fit tables, sizes and aliases are judgement.** Which families and levels a type is recommended for, the question counts and minutes, and the aliases were written by hand and checked only for being valid, not for being right. No real session has used a type yet. Check them against what people choose and type in the setup screen, and against the first real sessions. **Task 8 (2026-12-24):** the screen now shows them to candidates ("Recommended", "about N minutes"), so a wrong table is visible. | After the first real use, and in the end-to-end QA (Task 17) |
| P9-19 | **Closed 2026-12-24 (Task 8): the type, level and family steer the evaluator (Task 6) and the interviewer (Task 7), and the setup screen and the feedback screen use them.** What was left now has its own rows: `language` and `voice` are only recorded (P9-20), and nothing has been checked on real sessions (P9-21, P9-22). | Done |
| P9-20 | **`voice` and `language` are only recorded.** `voice: true` does not switch on `/transcribe` or `/speak`, which stay governed by the consent and `VOICE_ENABLED`. Whether the flag should be checked by those routes, or dropped from the request in favour of `GET /voice/config`, is for Task 8 to decide. `language` accepts only `en`. **Task 12 (2026-12-26):** still only `en`, because the interview is not translated (P9-49). **Decided 2026-12-24 (Task 8):** the flag stays a record. The setup screen shows the box only when `GET /voice/config` says voice is on, sends `voice: true` only when it is ticked, and says that voice can be switched on or off during the interview. Whether the routes should check the flag is still open. | Task 12 |
| P9-21 | **The rubrics are unvalidated.** The nine rubrics, their weights and their level notes were written by hand and checked only for being valid, not for being right. No rubric has been compared with human scores. The authoring skill asks for at least 10 hand-scored transcripts for each rubric, within 1 point of a human on most dimensions. **Task 16 (2026-12-29):** the tool that compares the evaluator with human ratings is built (Decision 16) and the 60 answers exist, but they are not rated yet (P9-72), and the set has fewer than 10 answers for the panel, board and phone-screen rubrics (P9-73). Until the first reviewed run, treat a score from a non-`general` rubric as a guide, not a measurement. | After the first reviewed run (P9-72) |
| P9-22 | **The guide and prompt wording has not met a real transcript.** The nine guides and the version 2 prompts were checked by tests of their shape and by pins of their wording, never by reading what the model asks when it follows them. Whether a panel member sounds like a separate person, whether an intern is really asked easier questions, and whether the opening is grounded, can only be seen on real sessions. | The first real sessions, Task 16 |
| P9-23 | **The company-claims rule is an instruction only.** The prompt tells the model never to state or imply anything about a company's products, culture, values, pay, size, news or interview process. Nothing in code checks the questions it writes, so a model can still break the rule. A check would need a list of claims to look for, or a second model call. Not built. | If a real session breaks the rule |
| P9-24 | **The feedback screen reads four fixed keys.** `InterviewFeedback.tsx` and `services/api.ts` still expect `communication`, `technical_knowledge`, `problem_solving` and `confidence`. A rubric other than `general` has other keys, so its scores would not show. Fix: read the dimensions from `feedback.rubric.dimensions` (`key`, `label`, `short`, `weight`: the radar uses `short`, the breakdown uses `label`), with the four old keys as the fallback when `rubric` is `null` or missing, and update `InterviewFeedback.test.tsx`. **Closed 2026-12-24 (Task 8, step 1):** `feedbackDimensions.ts` reads the dimensions, with the four old keys as the fallback, and the radar is 480 wide so five names fit. | Done |
| P9-25 | **The level words misread some job titles.** The level aliases read "staff" and "executive" as levels: "Staff Nurse" and "Staff Accountant" are suggested as `lead`, and "Sales Executive" and "Executive Assistant" as `executive`. `normalise_level` is also used by the job-description analyzer and by the set-up check, so a change there moves more than the suggestion. A test in `test_interview_options.py` pins "Staff Nurse" to `lead`, and the `suggest_for_role` docstring names this item. The setup screen shows the level as a suggestion to confirm, so a wrong one is seen and can be ignored. Fix: change the alias words in `roles.yaml`, check what the analyzer does with them, and update the pin. **Task 11 (2026-12-25):** not changed. The JD's family comes from its title through `resolve_family`, and the level words are not used. | Before real use |
| P9-26 | **The setup screen has no job description field.** The tracker lists "optional company / JD". The start request has no field for it, so adding one needs a backend change (a field, a size limit, a place in the interviewer's brief) and a review for prompt injection, because pasted text would go into a prompt. The recruiter side already has a JD analyzer. Not built in Task 8. **Task 11 (2026-12-25):** not built either. | When a candidate asks for it |
| P9-27 | **An interview from before set-ups looks like one where nothing was chosen.** The server gives both the default set-up (mixed interview, mid level, 6 questions), so the header and the feedback line say "Mixed mock interview · Mid level" for an old interview that was run on the old interviewer. A flag on the session saying whether the set-up was saved would tell them apart. Not built. | If old interviews matter to people |
| P9-28 | **The setup screen has been seen only by tests.** Nobody has used it in a browser: the layout at a narrow width, the keyboard path through the lists, a screen reader reading the cards and the "Suggested" and "Recommended" notes, and how 12 field cards look when the list is long are all unchecked. **Task 13 (2026-12-26):** it was run in headless Chrome with fake data at 320 px, at 200% text size and with text spacing, and the layout was fixed (Decision 13). Still unchecked: the keyboard path through the lists in Safari and Firefox, and a screen reader reading the cards and the "Suggested" and "Recommended" notes (P9-58). | Task 13 (accessibility) and Task 17 (QA) |
| P9-29 | **The stored learning content is mostly technical.** About three quarters of the stored pages are software engineering and about a sixth are data; marketing, design, finance, product, operations and the general set have a few each, and support, healthcare and education have none (P9-3). A roadmap for a nurse, a teacher or a sales manager therefore has few or no reviewed links and is mostly general knowledge, with the notice that says so. That is the correct behaviour, not a bug, but it is a thin plan. Fix: ingest free material for the other families (a content task, with a licence review for each source, and a free-or-paid entry in `SOURCE_FREE`). **Counted 2026-12-27 (Task 15, step 5):** this item is about the learning content. The interview knowledge is a separate collection and is narrower still: 44 documents, all software engineering (P9-66). | Next content task |
| P9-30 | **The roadmap golden set has only technical cases.** `evals/datasets/roadmap/links.v1.jsonl` was written for technical skills, its labels are unchecked drafts, and it has no baseline. Task 9 added no cases, because a published version is never edited. A v2 needs non-technical cases (a soft skill, a certification, a role with no reviewed content), a budget case (no week over it) and a free-only case (no link to a source that is not free). | Task 16 |
| P9-31 | **The summary can disagree with the plan.** The model writes the summary and may state a total ("about 76 hours") before the code cuts a week to the budget, or a different number of weeks than the plan has. The API reference says to show `total_hours` and the screen does. Fix: build the summary's numbers in code, or tell the prompt not to state totals. | If people read the summary closely |
| P9-32 | **The free rule for entries with no link is an instruction only.** The prompt tells the model to name only free kinds, never a paid course or tool, but nothing in code reads the text of an entry (the same kind of limit as P9-23). Links are held in code: a page from a source that is not free is never offered. `SOURCE_FREE` is by source, so a source that mixes free and paid pages would need a flag on each chunk (a new schema version and a re-ingest). Not built. | If a real plan names a paid product |
| P9-33 | **Only the learning plan passes a role family.** The résumé upload, ATS score and skill-gap routes and the recruiter routes still pass none (the Decision 3 limit). Inside the learning plan the skill-gap step gets none either, so its result matches `/skill-gap`. The unused full-pipeline node `_generate_roadmap` in the candidate graph still calls the roadmap agent the old way (no family, no settings). Decide with Task 11 which callers should pass one. **Task 10 (2026-12-25):** added no caller. The ATS score of a typed profile uses the same call as a resume and passes no family, so the note it gets (Decision 10) says nothing about the field. **Task 11 (2026-12-25):** the recruiter side now passes a family. The graph takes the JD's family from its title (Decision 11) and gives it to the matcher, the question agent and the recommendation agent, and the analyzer gets it when the recruiter typed a title that names one. Still none: the résumé upload, the ATS score, the skill-gap routes and the candidate full-pipeline node. | When the candidate-side routes are next changed |
| P9-34 | **A plan is not saved.** Every "Update plan" builds a new plan with a model call, and the plan differs each time (temperature 0.3). The settings are forgotten when the page is reloaded. The only limit is the shared rate limit of 100 requests a minute for each address. Fix: remember the plan for each résumé, job description and settings, or at least the last settings. | If people press Update plan a lot |
| P9-35 | **The plan screen has been seen only by tests.** Nobody has used it in a browser: how the settings box and switch look and work with a keyboard, how a screen reader reads the switch and the message for a bad number, how a long plan with 12 weeks looks, and whether the kind and type words fit on a narrow screen. **Task 13 (2026-12-26):** the plan tab was run in headless Chrome at 320 px, at 200% text size and with text spacing, and was clean. Still unchecked: a screen reader on the switch and the bad-number message (P9-58), and the plan header and the hours at 200% text and 320 px together (P9-55). | Task 13 (accessibility) and Task 17 (QA) |
| P9-36 | **The scaled ATS score of a typed profile rests on the model following a note.** `DECLARED_NOTE` tells the model to leave out formatting and title alignment and to scale the other three parts to 100. Code forces `formatting_issues` to empty, but nothing checks the number itself, and no real model was run (the same kind of limit as P9-23). A model that scores the missing parts as zero would give a fresher at most 75. Fix: ask for the three sub-scores and scale them in code, or compare a few typed profiles against hand scores in the Task 16 golden set. | Task 16 |
| P9-37 | **Recruiters cannot see a typed profile.** It is left out of the candidate pool and cannot be opened by id (Decision 10). Showing it would need the candidate's agreement, for example a "share with recruiters" choice, and a decision on how a typed profile is ranked next to parsed resumes. Not built. **Task 11 (2026-12-25):** not built either. | When a recruiter asks |
| P9-38 | **A typed profile cannot be edited or deleted, and has no cap for each user.** To change one, the person adds another. The only limit is the shared rate limit of 100 requests a minute for each address, and each profile is a database row. Fix: an edit and a delete endpoint, and a cap such as 20 profiles for each user (a number to agree). | If people add many |
| P9-39 | **The recruiter pool filter was not run on a real Postgres.** It was checked on in-memory SQLite and by compiling the Postgres SQL. A Postgres integration test file exists, `backend/tests/integration/test_recruiter_pipeline.py` (it ranks through the real HTTP API and database, with the model and the embeddings faked), but it has no typed-profile case, and the CI workflow runs only `tests/unit/`, so no integration test runs there. (The first version of this item said the folder does not exist; that was wrong.) Fix: add one case next to `test_recruiters_and_resume_less_users_are_not_candidates`, with a parsed resume, a typed profile and a row with no `source` key, and check that the typed profile is left out and the other two are ranked. Run it locally with `DATABASE_URL=$TEST_DATABASE_URL pytest tests/integration/test_recruiter_pipeline.py`. Whether CI should run the integration folder is a separate decision. | The end-to-end QA (Task 17) |
| P9-40 | **The "no resume yet" screens have been seen only by tests.** Nobody has used them in a browser: the dialog on a narrow screen, the keyboard path through the five education lines, a screen reader reading the counters and the messages beside the fields, and how a long skills list looks. The dialog does not close on the Escape key and does not hold the focus, the same as the resume upload dialog. | Task 13 (accessibility) and Task 17 (QA) |
| P9-41 | **The matching weights are not validated.** The default 0.50 / 0.20 / 0.30 and the set the ten non-technical families share (0.45 / 0.30 / 0.25) are judgement. No real or hand-ranked examples exist yet, so nothing says that a nurse's resume should count experience more than a developer's. The tracker's "calibrate on real examples" is not done. Fix: hand-rank a set of candidates for a few JDs in different families (the Task 16 golden sets), and compare the order the weights give. Change `roles.yaml` only from that. The calibration steps of Task 16 are deferred until after Phase 13. Until then treat the ranking as a guide. | Task 16 |
| P9-42 | **Certificates are matched by words only.** "RN licence" meets "Registered Nurse (RN) licence", but "BLS certification" does not meet "Basic Life Support (BLS)" (the JD adds a word), "Nursing licence" does not meet "Registered Nurse", and a short name such as "RN" meets any certificate that has that word. This is the matching agent's own comparison, not the skills taxonomy of Task 2, so it shares the limit of P9-11 (a careful rule to drop one generic trailing word could recover some, and needs its own measurement). Not built. | Before real use, with P9-11 |
| P9-43 | **The verdict thresholds do not follow the family.** HIRE 75, CONSIDER 50 and the 0.6 resume / 0.4 interview split are the same for every family, although the match score is now worked out with different weights, so 75 may not mean the same thing for a nurse and for a developer. This was kept on purpose: a hiring decision must not depend on the field of the prompt, and there is nothing to base other numbers on (P9-41). | Task 16 |
| P9-44 | **The weights in the answer are the configured ones.** When the embeddings are unavailable (`semantic_available` is `false` on a row) or the JD has no minimum years, that signal is dropped and the other weights are scaled up, so the weights that produced that row's score are not the ones shown. The rows do not carry their own weights. Fix: put `weights` in each row, or document it (the API reference says it). | If people compare scores across such rows |
| P9-45 | **The recruiter's PDF upload gets no family hint for the analyzer.** The family is worked out from a title, and an uploaded PDF has none until it has been read, so the analyzer runs as before. Only a title typed when saving the text (`create_from_text`) gives a hint. A second pass (read, work out the family, read again with the hint) would cost another model call. Not built. | If non-technical JDs are analysed badly |
| P9-46 | **No real model has run with the new inputs.** The skill-gap agent now receives certificates in the candidate's list, and the question and recommendation prompts receive a family hint. Whether the model meets "RN licence" with "Registered Nurse (RN) licence", and whether the explanation reads well for a nurse, was checked by tests of the wiring only, never by reading what the model writes (the same limit as P9-22). | The first real sessions, Task 16 |
| P9-47 | **The recruiter screens do not show the new fields.** `rank-candidates` returns `role_family` and `weights`, and the frontend was not changed in Task 11, so a recruiter cannot see which weights ranked the list. Fix: a line under the ranking ("Ranked for Healthcare: skills 45%, experience 30%, fit 25%") and the two fields in the frontend types. | When recruiters ask which weights were used |
| P9-48 | **The Hindi catalog is a draft.** Claude wrote it; no Hindi speaker has read it. Words to check first: the technical ones kept as people say them (रिज़्यूमे, इंटरव्यू, ATS, JD, फ़िलर), "घंटे कुल" in the plan summary, the gendered "रहा/रही" on the setup screen's voice box, "लक्षित पद" for "target role" and the plural forms. A wrong word is a bug in the catalog only; no code depends on it. Fix: a review by a Hindi reader, then change the file. | Before Hindi is shown to real users |
| P9-49 | **The interview itself is English only.** The questions, the feedback and its explanations, the scores' wording, the recommendation text, the roadmap and the voice (Whisper is set to `language=en`, Orpheus is English only) are English. The embedding model (MiniLM) is English only, so retrieval would not find Hindi text. The setup `language` field stays English, and the server still gives a 422 for any other value (Decision 5 g). Fix: a multilingual embedding model, prompts and rubrics that ask for the language, a speech model per language, and a decision on how a Hindi answer is scored fairly. A task of its own. | When Hindi-first candidates are a target group |
| P9-50 | **The voice consent wording stays English.** `voice/consentText.ts` is versioned legal-style text; a translation needs its own consent version and a review, so a Hindi screen shows an English consent dialog (only the "Wording version {{version}}" line is translated). The guard lists the file with this reason. | Before voice is offered to Hindi users |
| P9-51 | **The words the server sends are English.** Verdicts (HIRE, CONSIDER, REJECT), question categories and difficulty, rubric labels and short names, fields, levels, interview types, job-title text, and the server's error messages are shown as they arrive. Fix: have the server send ids and put the labels in the catalog, or have it answer in the chosen language. This changes API contracts, so it needs its own task. | When a Hindi screen should have no English left |
| P9-52 | **Nothing has been seen in Hindi in a browser.** Unchecked: how long Hindi words fit in buttons, the nav bar (which now holds a menu) and the cards on a narrow screen; the line height of Devanagari; the display font Instrument Serif has no Devanagari letters, so the browser falls back to another font; the digits (the `hi-IN` locale writes Latin digits); and how a screen reader reads the mixed Hindi and English text. **Task 13 (2026-12-26):** the browser audit of the candidate screens ran in English only, so none of these were looked at in Hindi; the manual check in Decision 13 has a step for it. | Before Hindi is shown to real users; Task 13 (accessibility) |
| P9-53 | **The language menu is not on every screen.** It is on the sign-in and register pages, the candidate dashboard and the three recruiter screens. The setup, analysis, interview and feedback screens have no nav of their own, and it is left off the interview on purpose. The choice is kept in the browser only, not in the account, so a person on a new device starts in English. Fix: a shared page header, and the choice saved with the user. | When the app has a shared header |
| P9-54 | **The guard sees only what it looks for.** It reads the source with a parser and misses text that is built in a way it does not follow: a one-word label in a plain `.ts` file (the sentence rule needs at least two words and a capital letter), text put together from variables, a prop it does not know whose value is one word, and text in a file it does not read (tests, `i18n/`, fixtures). It also cannot tell that a literal is a name and not a word; that is what `// i18n-ignore: why` is for. | When a review finds English the guard let through |
| P9-55 | **200% text and 320 px together is not fixed.** WCAG tests text size (1.4.4) and reflow (1.4.10) separately, and each passes. Both at once, the two fixed bottom bars grow to 273 px (dashboard) and 513 px (setup) of a 640 px high window, and some rows still overflow: the analysis plan header and hours, and the Start button on the setup screen. Fix: stack the bars' content in one column and drop the fixed position below a width. | If people use both at once, for example a phone with large text |
| P9-56 | **Two likely failures on the interview and feedback pages, not measured.** `InterviewChat.tsx` cuts the role and setup lines with `truncate`, and the nav of `InterviewFeedback.tsx` cannot wrap. They were left because they are Phase 8 files outside the ten of Task 13 (the guards do not read them). Also, `voice/ConsentDialog.tsx` has its own copy of `FOCUS_RING` instead of `shared/a11y.ts`. Fix: wrap and measure at 320 px, then add the two files to the guards' list; import the shared ring. See `voice.md` open item 55. | When the interview is next changed |
| P9-57 | **The recruiter screens have not had this pass.** The three recruiter screens have no focus-ring, 44 px, heading, title, status or reflow check, and they are not in the guards' list. They share the language menu and the colours, so the contrast is likely close. Fix: repeat Decision 13's steps on them, and add them to `SCREEN_FILES`. | Before recruiters are a target group |
| P9-58 | **Nothing was tried with a real screen reader, a real phone, Safari or Firefox.** The tests read markup and the one browser run was headless Chrome with fake data, so what VoiceOver, NVDA or TalkBack say, whether a ring shows in Safari, and how the screens feel on a phone are unknown. The manual check in Decision 13 is how; the cross-browser pass in `voice.md` open item 61 covers the same browsers. | Task 17 (QA), and before real candidates use the screens |
| P9-59 | **Small known points.** (a) The router's future-flag warnings printed by the `InterviewSetup` tests were there before Task 13 and are left. (b) Padding in `rem` (such as `px-8`) grows with the text size, so at 200% the fields lose width; that is the correct direction for 1.4.4 but narrows the text. (c) The audit does not check 2.4.11 (a focused control hidden behind a fixed bar) in code; it is a manual step. (d) The toast stays as it was, so an error is on screen twice for a sighted person (toast and text). | Any time |
| P9-60 | **The protected-topic lists are judgement, in English.** They follow common equal-opportunity guidance and err toward blocking. A discriminatory question in words no pattern holds passes, a job statement can be cut from a resume ("maternity leave cover" is read as a pregnancy statement), and a resume in another language is not scrubbed. The lists should grow from real misses. | Task 15 (coverage), and when a second language is added |
| P9-61 | **Two paths are weaker than the mock interview.** The recruiter question set is not asked for again: a flagged question is dropped, so the set can be shorter, and if all are dropped the recruiter gets the unreadable-answer fallback. The `rationale` of a question is not checked. The older interview prompts (the ones used when no set-up is sent) have no prompt rule, so for those the code check is the only protection. | Before the old prompts are removed |
| P9-62 | **Resume text is cut only where a pattern looks.** A name written inside free text (a summary that starts "I am Priya") is not removed; only the `name` field is. The name of a women's college, a hobby or a photo note says something about a person and no pattern finds it. `scrub_education` keeps the institution on purpose, because the job may need it. | Task 15, and when the fairness run shows a gap on names |
| P9-63 | **The scrub is applied in three agents only.** The ATS, matching and question agents cut protected clauses; the recommendation agent sees no free text, but the other agents that read resume data (for example the skill-gap and roadmap agents) were not checked for free text in this task, and a new one would have to call `redact` itself. Tests pin the three, not the next. | When a new agent reads a resume |
| P9-64 | **The fairness set has not been run on the real model, and its cases are drafts.** All 20 cases are `model-draft`: a person has to read each pair and decide the two answers really say the same thing. There is no baseline and no tolerance. The run uses the Groq key, so it is made by hand (`python -m evals.run_fairness --split dev --save`), and the tolerance is agreed after the first reviewed run. Only 4 name pairs, 4 phrasing pairs and 2 speech pairs: it can show a large problem, not a small one. Phrasing is a stand-in for accent. It is linked to Phase 10 task 15 and risk R6. | Before relying on any fairness claim |
| P9-65 | **Only the recommendation says it is decision support.** The ranked list orders candidates by match score and carries no notice. The notice in the API is English only. The guard is a test, not a block at run time: it fails the build if code starts to act on a verdict, it does not stop a client that does. | When a recruiter action (shortlist, message) is built |
| P9-66 | **The interview knowledge covers one family.** First real count, 2026-12-27 (`python -m app.rag.coverage_report`, minimum 3 documents per cell): 44 documents, none expired, none left out. Of the 76 cells a type is usually asked for (of 96), 1 is enough, 4 are thin and 71 are empty. The 1 enough is `software-engineering` for `technical` (42 documents); its 4 thin cells are `behavioral`, `panel`, `phone-screen` and `campus-hr` (1 to 2 documents each). The other 11 families have no document, and no `general` document exists to fall back on. Worked out from the 8 columns of the matrix, the 44 are 41 concept notes, 1 interview question, 1 behavioural question, 1 company pattern and no experience: they look like the Tech Interview Handbook pages alone, and the 42 for `technical` are almost all concept notes, so even that cell says little about interview questions. Gaps by type: `technical` 11, `behavioral` 11, `panel` 11, `phone-screen` 11, `campus-hr` 11, `situational` 7, `case` 5, `board` 4 (71). By family, the recommended cells with no document: finance 8; hr, operations, healthcare and education 7 each; data, product, marketing, sales and support 6 each; design 5. **Order to ingest** (most cells unlocked first): (1) behavioural questions and experiences, which feed `behavioral`, `phone-screen`, `panel`, `situational`, `campus-hr` and `board`; (2) interview questions, which feed `technical`, `case`, `panel`, `situational` and `board`; (3) concept notes, for `technical`, `case` and `board`; (4) company patterns, which feed only `campus-hr`. Within each, take the families with the most empty cells first. No source for this has been chosen or vetted. Each one needs the licence review in `docs/mcp/vetting-log.md` and a free-or-paid entry in `SOURCE_FREE`. Until then the `general_knowledge` route answers from the model's own knowledge, with the notice that says so. | Next content task |
| P9-67 | **The admin page is outside the candidate-screen guards.** `shared/screensFixture.ts` holds the ten candidate files, and several tests state that number (`toHaveLength(10)`), so the admin page was not added to it. It has its own screen audit test, and `hardcodedText.test.ts` and `catalogs.test.ts` do scan it. The source scans for text size, motion and contrast do not: it uses the shared `SPIN` and `rem` sizes by construction, but nothing fails if someone changes that, and a rule added to those guards later will not reach it. | When a shared screen guard is changed |
| P9-68 | **Nobody can become an admin in the app, and the register API lets anyone ask for it.** The register screen has no admin option, so an admin is made by calling `POST /api/auth/register` with role `admin`. That call accepts `admin` from a public request (a Phase 11 item in the API reference), so anyone can open the admin page. It shows counts of documents only, no person's data, but the same role guards the user-management stubs. | Phase 11, before the admin routes do anything beyond reading |
| P9-69 | **The grid shows ids, not names.** It prints `software-engineering` and `phone-screen` as stored, not the labels in the registries, and the words of the registries are English (P9-51). A label for each, translated, would need the registry options on the admin page. | When the page is used by someone who does not know the ids |
| P9-70 | **The admin page has been seen only by tests.** Nobody has opened it in a browser or run the endpoint against the real ChromaDB (only the command was run). Unchecked: how it looks at 320 px and in Hindi, and what a slow or large store does to the loading state. The manual check in Decision 15 lists the steps. | Before the page is shown to anyone |
| P9-71 | **A cell counts documents, not their quality, and 3 is a default.** Three near-empty pages fill a cell as well as three good guides, and no measure says how many documents give a good interview. The matrix is read live from ChromaDB each time; it is fast at 44 documents and has not been tried on a large store. | When the first non-technical families are ingested |
| P9-72 | **The calibration set has not been rated, so the evaluator is not calibrated.** The tool is built and tested with fakes, and the 60 answers exist, but nobody has rated them and the runner has never called the real model on them. There is no baseline and no tolerance, so the claim "the evaluator scores like a person" cannot be made yet. The owner rates the sheet by hand (Decision 16, manual check), then runs `python -m evals.run_calibration --split dev --save`, reads the biggest gaps, and agrees a tolerance. | Before any claim that the scores are right |
| P9-73 | **One answer is not an interview.** A case is one question and one answer. Dimensions that need several answers (panel `consistency` and `follow_ups`) cannot be rated from one and are marked `n/a`, and `composure`, `record` and `addressing_each_person` are only partly judgeable. The set says little about how the evaluator scores these; the real interview is scored on the whole transcript. Only 3 panel, 3 board and 4 phone-screen answers exist, so the authoring skill's "at least 10 hand-scored transcripts for each rubric" is not met for those rubrics. | When the first report is read, and before trusting a panel or board score |
| P9-74 | **One rater.** The owner is the only person who rates, so the numbers show where the evaluator differs from that one person. A second rater would show how much people differ among themselves; the plan to rate about 10 answers again a week later has no printout yet (`agreement.consistency()` is ready, no command prints it). | When the first report is read |
| P9-75 | **The 60 answers are model drafts, few for each family, in English.** A model wrote them, so a "weak" answer is cleaner and a "strong" one more tidy than a real one, and nobody has checked whether each reads as weak, middling or strong (the rating is that check). Five answers for each family (and as few as 3 for an interview type) show a large problem, not a small one. English only: a Hindi or mixed-language answer needs its own set. The source of all 60 stays `model-draft`; a person's read of the set goes in `v2` as `reviewed-draft`. | When the first report is read, and before the set is called reviewed |
| P9-76 | **The ratings are not in the repo.** `ratings*.csv` and `retest*.csv` in the calibration folder are ignored by git, at the owner's choice, so nobody else can rerun the comparison from GitHub and a lost laptop loses the ratings. A saved run records a short fingerprint of the sheet it used, so a later run can tell whether the ratings changed, but the sheet itself is not kept. The baseline file would be committed without the ratings behind it. | Before anyone but the owner runs the set, and when Phase 10 task 16 starts |
| P9-77 | **LangSmith receives the intended quality, not the ratings.** `python -m evals.langsmith_upload` now also uploads the calibration answers, with `expected.intended_quality` as the reference output, because that is what the cases hold. The person's ratings are the right reference and are not there. | Phase 10 task 16 (annotation queue and evaluators) |
| P9-78 | **The QA has not been run on the real app.** The matrix, the checks and the runner are built and tested against a fake app, but no real run has been made and none of the manual steps (voice, mobile, Hindi) has been done. The checks hold assumptions only a run can confirm: that every panel and board question begins with the member's name and a colon, that the overall score is the weighted mean to within 0.06, that a start or an answer takes under 45 seconds and feedback under 90 on the free tier, and that the closing message ends the interview. A check that is wrong is changed with a reason written on the Decision 17 page; an app that is wrong becomes an item. The owner runs `python -m evals.run_qa --per-family 1 --hindi-probe`, then `--skip-first 1`, and the manual check (Decision 17, steps 1 to 21). | Before Phase 9 is called done |
| P9-79 | **The scripted candidate does not answer the question.** The ten answers are ordinary and fit any question, so a follow-up that ignores what was said cannot be seen, and nothing checks that a question suits its family (a nurse asked about an API). The CSV holds the first question of each interview so a person can read them; step 5 of the manual check says to. A check on the family of a question would need a classifier or a keyword list for each family, and the keyword lists are already a starting set (P9-1). | When a family's questions are doubted |
| P9-80 | **Voice and mobile have no automatic test.** `voice: true` only sets the flag, so the microphone, the consent, `…/transcribe` and `…/speak` are never called by the script. A phone on the local network opens the app over plain http, where the browser does not give the microphone to a page, so recording on a phone cannot be tried without an https address (a tunnel or a certificate, neither set up, and none paid). The 320 px check uses Chrome's device mode, which shows no on-screen keyboard. | Before voice is offered on phones |
| P9-81 | **QA candidates stay in the database, and the frontend cannot reach the API from another device without settings.** Each run registers one `qa-<random>@example.com` candidate with its sessions; no endpoint in the API reference deletes a candidate, so a person removes them from the local database by hand. For the phone test the frontend's `VITE_API_URL` (default `http://localhost:8000/api`) and the backend's `ALLOWED_ORIGINS` must be changed, and the backend must listen on the network. | After each run, and the phone test |
| P9-82 | **The Hindi run shows that the app copes, not that it is fair to Hindi.** The interview is English only (P9-49), the Hindi catalog is a draft (P9-48), and the fairness set has no Hindi pair, so a typed Hindi answer may be scored low as "unclear" and nothing says whether that is right. The probe checks that the interview goes on and the feedback has its usual shape. | When Hindi answers are allowed in the interview |
| P9-83 | **One run is one sample, and runs are not compared.** The model is not the same on two runs, so a pass means this run's replies were right. The CSV of one run is not compared with the CSV of another (the fairness and calibration runners have `--compare`; this one has not), and a failing check on one run can pass on the next. | When the QA is run again after a change |
| P9-84 | **The guides were written from the code, and nobody has read them next to the real screens.** The bold words are the catalog's, the numbers come from the registries and the rules, but the order of the clicks and the layout were read from the screens' code. When a button is renamed, a guide that quotes it stays wrong: only the README table and the links are guarded. Fix: do the manual check of Decision 18, and add a test that every bold label in the guides is a value in `locales/en.ts`. The guides have no screenshots, no Hindi, and describe the app of 2026-12-30. | Before real candidates or recruiters use the app, and when Phase 13 changes the screens |
| P9-85 | **A candidate is not told on screen that a recruiter can see their latest mock interview score.** `RecruiterService._interview_scores` gives each candidate's latest usable overall score, from any interview and any role, to a recruiter who ranks a candidate with a parsed resume. The setup, interview and feedback screens say nothing about it, there is no consent, and the candidate cannot choose which score is shown (the latest one, good or bad). Only the guides say it (Decision 18 e). The score is also from practice, in an interview the recruiter did not set. Options: a notice on the setup and feedback screens; a "share my mock interview score with recruiters" choice, off by default; or stop attaching it. A product and privacy decision, not made. | Before real candidates use the app, and Phase 11 |
| P9-86 | **The README has only the all-in-Docker way to run the app.** A developer who runs the backend in a venv with `uvicorn` needs only the databases (`docker compose -f docker/docker-compose.yml up postgres redis chromadb`) and must stop the `backend` container. If both run, Docker holds port 8000 (on IPv6, where `localhost` points first on a Mac) and the browser gets `ERR_CONNECTION_RESET` while the venv server logs nothing. Seen 2026-12-30. Fix: a short section in "Run it", or a compose profile so a plain `up` does not start the backend. | Any time |
| P9-87 | **The README roadmap does not show what is unchecked.** It says Phase 8 is Done and Phase 9 In progress, but the voice checks in a real browser and with a real microphone, the real QA runs (P9-78) and the calibration ratings (P9-72) are postponed until after Phase 13, and the table has no column for that. | When Phase 9 is called done |

## Changelog

| Date | Change |
|---|---|
| 2026-12-20 | First version: Decision 1 (the role-family and seniority registry, Task 1), the tests, the map of the remaining tasks and five open items |
| 2026-12-20 | Added Decision 2 (the skills taxonomy, Task 2, step 1 of 4): downloaded files instead of live APIs, ESCO ids, English only, exact matching. Added open items P9-6 and P9-7 |
| 2026-12-20 | Task 2, step 1 of 4 (follow-up): the ESCO licence was read on the official FAQ and open item P9-6 is closed. The download steps and file choices were checked on the ESCO and O*NET pages. Added open item P9-8 |
| 2026-12-20 | Task 2, step 2 of 4: the offline builder and the shared normaliser, with tests. Fixed the O*NET file name (Software Skills; Technology Skills before 31.1) in the three docs |
| 2026-12-20 | Task 2, step 3 of 4: the extract built from the real downloads, `app/skills/taxonomy.py` (loader and lookups), `aliases.yaml` (63 aliases) and 55 hand-checked phrases. Rules for a preferred label over an alternative label, ties, and bracketed parts recorded. Added open items P9-9 and P9-10 |
| 2026-12-20 | Task 2, step 4 of 4: the measurement (`evals/run_skills.py`, the 156-phrase set, its README and baseline, 66 tests), the numbers per family, and open items P9-11 and P9-12. P9-7, P9-9 and P9-10 now carry the measured numbers. Task 2 is complete |
| 2026-12-21 | Task 3 (domain-neutral prompts), all 4 steps: audit, prompt rewrite with a role-family hint, `role_family` on the five agents, prompt pins and non-technical fixtures (271 tests). Added Decision 3 and open items P9-13 to P9-15 |
| 2026-12-22 | Task 4, step 1 of 3: the interview-type data file (`interview_types.yaml`: 11 types and the fallback `general`, 76 aliases) and Decision 4. Added open items P9-16 and P9-17 |
| 2026-12-22 | Task 4, step 2 of 3: the loader and lookups (`app/registry/interview_types.py`), the exports, and 153 tests (50 broken-data cases) |
| 2026-12-22 | Task 4, step 3 of 3: Decision 4 brought up to date (functions, load checks, tests, counts for the coverage matrix), P9-17 now carries the content-type counts, added open item P9-18. Task 4 is complete |
| 2026-12-22 | Task 5, step 1 of 4: `InterviewConfig`, `build_config` and `from_stored` (`app/services/interview_config.py`) with 187 tests |
| 2026-12-22 | Task 5, step 2 of 4: the `interview_sessions.config` column and migration `b84f1c6d3a29`, the optional start-request fields and the `config` response schema |
| 2026-12-22 | Task 5, step 3 of 4: the service and route use the config (saved, size from it, optional company, 422 for a bad choice) and the test doubles were updated |
| 2026-12-22 | Task 5, step 4 of 4: Decision 5, the API reference (start request, `config`, errors, limits, changelog) and open items P9-19 and P9-20. Task 5 is complete |
| 2026-12-23 | Task 6 (rubrics and the evaluator), all 6 steps: the rubric registry and nine rubric files, EvaluationAgent v2, the service scores by the rubric of the type, and a short axis name for each dimension. Written up as Decision 6 on 2026-12-24 |
| 2026-12-23 | Task 7, steps 1 and 2 of 6: the interviewer guide registry (`app/registry/interviewers.py`) and the nine guide files |
| 2026-12-24 | Task 7, steps 3 to 5 of 6: the brief and the version 2 prompts, InterviewAgent v2, and the service passing the saved config to the interviewer |
| 2026-12-24 | Task 7, step 6 of 6: Decisions 6 and 7, open items P9-21 to P9-24, P9-19 brought up to date, the new `interviewer-guide-authoring` skill and the rewritten steps 6 and 7 of `interview-rubric-authoring`. Task 7 is complete |
| 2026-12-24 | Task 8, step 1 of 6: the feedback screen reads `feedback.rubric.dimensions` (with the four old keys as the fallback) and the radar is 480 wide. P9-24 closed |
| 2026-12-24 | Task 8, step 2 of 6: `GET /interview/options` and `GET /interview/suggest` (`app/services/interview_options.py`), with the route order pinned by a test and both added to the API reference. Open item P9-25 found |
| 2026-12-24 | Task 8, steps 3 to 5 of 6: the frontend calls, the 422 reader, the hooks and the searchable picker; the setup screen on the server's lists; the set-up shown in the chat header and on the feedback screen; an interview with no company no longer leaves a dangling "·" |
| 2026-12-24 | Task 8, step 6 of 6: Decision 8, the stale Task 8 statements brought up to date, P9-1, P9-5, P9-16, P9-18, P9-19 and P9-20 updated, P9-24 closed, open items P9-25 to P9-28 added. Task 8 is complete |
| 2026-12-24 | Task 9, step 1 of 6: each week has a `kind` and each resource one of ten types, both checked in code; the roadmap prompt is domain-neutral with a non-technical example; `role_family` on the roadmap agent; `goal` and `kind` in the API response (the response model used to drop `goal`); the roadmap prompt is the sixth pinned prompt |
| 2026-12-25 | Task 9, steps 2 and 3 of 6: the optional hours-per-week budget (the prompt input, every week cut to it in code, `total_hours`) and the free-only filter (`SOURCE_FREE`, pages from a source that is not free dropped before ranking, the cost wording and Rule 10) |
| 2026-12-25 | Task 9, steps 4 and 5 of 6: `GET /learning-plan` takes `hours_per_week` and `free_only`, the family comes from the JD's title, the answer gains `role_family`, `total_weeks`, `total_hours`, `hours_per_week` and `free_only`; the plan screen shows kind, goal, types and total hours and has a settings box; the API reference was updated |
| 2026-12-25 | Task 9, step 6 of 6: Decision 9, P9-3, P9-7, P9-10, P9-11 and P9-15 updated, open items P9-29 to P9-35 added. Task 9 is complete |
| 2026-12-25 | Task 10, steps 1 and 2 of 5: `POST /api/candidate/profile` (a typed profile stored as a resume with no file, `source: "declared"`), the recruiter pool leaves typed profiles out, and the ATS score of a typed profile leaves out formatting and titles and says `basis` |
| 2026-12-25 | Task 10, steps 3 and 4 of 5: the frontend client and form rules (`profileModel.ts`), the "Tell us what you know" form, the "No resume yet?" entries in the workspace, the "Typed" caption and the basis note on the score screen |
| 2026-12-25 | Task 10, step 5 of 5: Decision 10, P9-15 and P9-33 updated, open items P9-36 to P9-40 added. Task 10 is complete |
| 2026-12-25 | Task 11, steps 1 and 2 of 5: the family of a JD (`jd_family.py`, computed from the title, not stored), `matching_weights` in `roles.yaml` and the registry (0.50 / 0.20 / 0.30 for the technical families, 0.45 / 0.30 / 0.25 for the other ten), the matching agent and the recruiter graph use the family |
| 2026-12-25 | Task 11, step 3 of 5: a resume's certificates and licences count as skills in the matching agent and in the candidate's skill gap (`candidate_skills`); P9-15 closed |
| 2026-12-25 | Task 11, step 4 of 5: the family reaches the question agent and the recommendation agent (the verdict does not depend on it), `rank-candidates` returns `role_family` and `weights`, the recommendation prompt is the seventh pinned prompt, and the API reference was updated |
| 2026-12-25 | Task 11, step 5 of 5: Decision 11 and the Decision 1 additions, P9-14, P9-25, P9-26, P9-33, P9-37 updated, the wrong text of P9-39 corrected (the integration test folder exists; CI does not run it), P9-7, P9-10 and P9-11 now say Task 11 did not use the mapping, open items P9-41 to P9-47 added. Task 11 is complete |
| 2026-12-26 | Task 12, step 1 of 6: the scaffold (`frontend/src/i18n/`: i18next started in memory at import, the language registry, `useT`, `t`, the date and number formatters, the catalog tools) and its tests |
| 2026-12-26 | Task 12, steps 2 and 3 of 6: the words of the candidate, sign-in, recruiter, voice, error and source screens moved to the English catalog (485 keys) and read through `useT` and `t`; each group of screens has tests that pin the old English and follow a made-up language |
| 2026-12-26 | Task 12, step 4 of 6: the Hindi catalog (a draft), `LanguageSwitcher` on the sign-in, register, candidate dashboard and recruiter screens, the choice saved in the browser and read at start-up, `<html lang>` following the language |
| 2026-12-26 | Task 12, step 5 of 6: `hardcodedText.test.ts`, a guard that fails on English text written into a screen |
| 2026-12-26 | Task 12, step 6 of 6: Decision 12, Decision 5 g, Decision 8 k and P9-20 brought up to date (the interview language stays English), open items P9-48 to P9-54 added. Task 12 is complete |
| 2026-12-26 | Task 13, step 1 of 6: the colours of the sign-in, register, dashboard, dialogs, analysis, plan settings, setup and language menu raised to 4.5 : 1 (text) and 3 : 1 (edges), and `contrast.test.ts` extended to all ten files |
| 2026-12-26 | Task 13, step 2 of 6: `useModalFocus` for the resume and profile dialogs, a real tab list on the analysis (arrow keys, Home, End), focus rings and 44 px targets on every control, and `keyboard.test.ts` |
| 2026-12-26 | Task 13, step 3 of 6: one main landmark, one level 1 heading, names for every control and field, decorative icons hidden, a page title for each screen, and `screenAudit.test.ts` |
| 2026-12-26 | Task 13, step 4 of 6: errors kept on screen as text tied to the field, `LiveStatus` (a hidden status line), `aria-busy` on the dashboard and the analysis panel, and the new key `analysis.ready` |
| 2026-12-26 | Task 13, step 5 of 6: spinners, pulses and card transitions stand still for reduced motion, the 29 small labels sized in `rem`, bars and names that wrap at 320 px, and the guards `motion.test.ts`, `textSize.test.ts` and `reflow.test.ts` |
| 2026-12-26 | Task 13, step 6 of 6: Decision 13 with the manual check, P9-28, P9-35 and P9-52 updated, open items P9-55 to P9-59 added. Task 13 is complete |
| 2026-12-27 | Task 14, step 6 of 6: Decision 14 with the manual check, and open items P9-60 to P9-65 added. Task 14 is complete |
| 2026-12-27 | Task 15, step 5 of 6: the first real count of the interview knowledge (44 documents, 1 cell enough, 4 thin, 71 empty), P9-3 and P9-29 updated, open item P9-66 added |
| 2026-12-27 | Task 15, step 6 of 6: Decision 15 with the manual check, P9-17 settled (no tag), P9-3 and P9-29 re-pointed to the next content task, the map, the status line and the Decision 4 note updated, open items P9-67 to P9-71 added. Task 15 is complete |
| 2026-12-29 | Task 16, steps 1 to 4 of 6: the calibration case format, the agreement numbers and sheet reader, the runner, the blank-sheet exporter, the 60 answers and the set's README |
| 2026-12-29 | Task 16, step 6 of 6: Decision 16 with the manual check, P9-21 updated, open items P9-72 to P9-77 added, the map and the status line updated. **Step 5 (the ratings and the first run) is not done.** Task 16 is built except its human part |
| 2026-12-29 | Task 17, steps 1 to 3 of 5: the QA matrix (`evals/qa_matrix.py`: 36 interviews, 12 families times 3 types), the reply checks (`evals/qa_checks.py`) and the runner (`evals/run_qa.py`, with a fake app for its tests) |
| 2026-12-29 | Task 17, step 4 of 5: Decision 17 with the manual check, the `--skip-first` option, the map and the status line updated, open items P9-78 to P9-83 added. **Step 5 (the real runs and the manual checks) is not done.** Task 17 is built except its runs |
| 2026-12-30 | Task 18, steps 1 and 2 of 5: the four user guides (`docs/guides/`: fresher, career changer, experienced, recruiter), written from the English catalog, the registries and the recommendation rules |
| 2026-12-30 | Task 18, steps 3 and 4 of 5: the README (a table of all 36 endpoints, the guides, the folder tree, the roadmap) and `tests/unit/test_docs.py` (34 tests: README table against the API index, every link in the README and the guides) |
| 2026-12-30 | Task 18, step 5 of 5: Decision 18 with the manual check, the map and the status line updated, open items P9-84 to P9-87 added. Task 18 is complete; the guides have not been read on the real screens |