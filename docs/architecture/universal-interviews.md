# Universal interviews and learning (all roles, all users)

**Status:** Phase 9 started 2026-12-20. Task 1 (the role-family and seniority registry) is built. Task 2 (the skills taxonomy) is decided (Decision 2); steps 1 to 3 of 4 are built (paper trail, builder, extract and lookups). Tasks 3 to 18 follow.
**Owner:** Dev Lead. **Related:** `docs/architecture/knowledge-layer.md` (the tags the registry maps to), `docs/architecture/voice.md` (voice on and off in the interview setup).

This page records how the platform stops assuming a software engineer. It grows one decision per task, like `knowledge-layer.md` and `voice.md`. Everything runs on the **Groq free tier** and local code; no paid service is used.

## Decisions at a glance

| # | Topic | Decision |
|---|---|---|
| 1 | Role families and seniority | **One data file, `backend/app/registry/roles.yaml`.** 12 families and 6 levels. A family id is the knowledge `domain`, its track is the knowledge `role_family`, and a level maps to the knowledge `level`. Adding a family needs no code change. |
| 2 | Skills taxonomy | **Built offline from downloaded files, not from live APIs.** ESCO skills are the canonical ids (`esco:<id>`); O*NET Software Skills add tool names ESCO lacks. English only. Matching is exact and conservative: an unknown skill returns `None`, never a guess. The agents are not changed in this task. |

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
- `years_min` is not a whole number, or `years_max` is below it.

### How to add a family

1. Add an entry under `families:` in `backend/app/registry/roles.yaml` with a lowercase slug id, a track, a description, example roles and keywords.
2. Run `pytest tests/unit/registry`. A phrase that clashes with another family fails the load with both names.
3. Content for the new family comes from ingestion (Phase 7 adapters); until then retrieval for the new family can return only `general` chunks (open item P9-3).

### Why not an endpoint yet

The setup screen is the first thing that needs the lists (Task 8), and the interview configuration is the first code that needs the lookups (Task 5). The read-only endpoint is added with Task 8, together with its entry in `docs/api/api-reference.md`.

## Tests (Task 1)

`backend/tests/unit/registry/test_roles.py`, 99 tests, about 0.2 seconds:

- the real file loads, has 12 families and 6 levels, and every example role and alias resolves back to its own family or level;
- the registry and `ingest/schema.py` stay in step (every starter domain is covered; every track and level is a value the retriever accepts);
- every family and level pair gives filters the retriever's own checks accept;
- each load rule above has a test that breaks the data on purpose and expects the message.

## Decision 2: the skills taxonomy (Task 2)

**Status:** decided 2026-12-20, step 1 of 4 (the paper trail). The data and the code arrive in steps 2 to 4; until then nothing in this section is built.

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

### Steps

| Step | What |
|---|---|
| 1 of 4 | The paper trail: vetting-log records, attribution entries, `.gitignore`, this decision |
| 2 of 4 | The offline builder `backend/scripts/build_skills_taxonomy.py`, the shared text rule `backend/app/skills/normalise.py`, and their tests on small invented fixtures. **Done 2026-12-20** |
| 3 of 4 | The extract `backend/app/skills/data/skills.v1.json` built from the real downloads; `backend/app/skills/taxonomy.py` (loader and lookups), `aliases.yaml`, and their tests. **Done 2026-12-20** |
| 4 of 4 | Measured numbers (how many typical skills resolve, per family), open items, the tracker note |

## Map of the remaining tasks

| Task | What | Uses the registry for |
|---|---|---|
| 2 | Skills taxonomy mapping (O*NET / ESCO) | skills per family. Decision 2: downloaded files, built in four steps |
| 3 | Audit Phase 3 and 5 prompts for tech-only wording | family hints in the prompts |
| 4 | Interview-type registry | which types fit which family |
| 5 | `InterviewConfig` schema and service changes | `role_family` and `level` fields, checked here |
| 6 | Per-type rubric files and EvaluationAgent v2 | level anchors |
| 7 | InterviewAgent v2 | filters from `knowledge_filters` |
| 8 | Interview setup UI v2 | the lists, through the endpoint added then |
| 9 to 18 | Roadmap, fresher path, recruiter side, i18n, accessibility, fairness, coverage, calibration, QA, docs | the same lists and filters |

## Open items

| # | Item | When it matters |
|---|---|---|
| P9-1 | **The keyword lists are a starting set, in English.** Plurals are not matched ("nurses" does not find `nurse`), and a role no keyword covers returns `None`. This is safe (the person chooses a family from the list), but the lists should grow from the roles people really type. | Task 8, and after the first real use |
| P9-2 | **The typical years are rough.** They are only shown or put in prompts, but "lead 8 to 12" and "executive 10 and above" overlap and mean different things for a technical and a non-technical path. | Task 6 (level anchors) |
| P9-3 | **`support`, `healthcare` and `education` have no stored content yet.** Until ingestion adds some, retrieval for them returns only `general` chunks. | Task 15 (coverage matrix) |
| P9-4 | **`DOMAINS_STARTER` in `ingest/schema.py` is a separate list.** A test keeps it inside the registry, but it could be read from the registry instead. Left alone so the ingestion code stays untouched in this task. | Any time |
| P9-5 | **The business analyst case is open.** "Business analyst" matches no family on purpose, because it fits finance, data or product depending on the job. | Task 8 |
| P9-6 | **Closed 2026-12-20: the ESCO licence was read on the official FAQ.** ESCO can be downloaded, used, reproduced and reused for any purpose free of charge, under Commission Decision 2011/833/EU. Conditions: show the credit line, and mark any modified or adapted version as such. Both are in `docs/attribution.md`. | Done |
| P9-7 | **Mapping has no fuzzy or semantic fallback.** A misspelling or an unusual phrase returns `None`. A live ESCO lookup through the MCP gateway (cached and rate-limited) could be an optional fallback later. It is not built, and each use needs its own review. | After the first measured numbers (step 4 of task 2) |
| P9-8 | **Two small things were not read in full.** The O*NET licence page wording (compare the credit line with it when the files are downloaded), and the ESCO FAQ entry "Can implementers change the ESCO concepts in their use case?" (we keep ESCO's labels unchanged, so it should not matter). | Step 3 of task 2 |
| P9-9 | **Plain nouns for non-technical skills often do not match.** ESCO words many skills as verbs ("manage budgets"), so "budgeting" needs an alias, and phrases such as "onboarding", "lesson planning", "leadership" or "time management" have no clear single concept and return no skill. The alias list covers common cases only. Step 4 measures how many typical phrases resolve per family. | Step 4 of task 2, then the Task 15 coverage matrix |
| P9-10 | **Some ESCO alternative labels point at a broader or looser concept.** For example "Git" resolves to "tools for software configuration management", and "Agile" and "Scrum" resolve to one umbrella concept. That is ESCO's data, used as published. Such phrases are not asserted in the tests. | Review when skill matching replaces the agents' own comparison (Tasks 9 and 11) |

## Changelog

| Date | Change |
|---|---|
| 2026-12-20 | First version: Decision 1 (the role-family and seniority registry, Task 1), the tests, the map of the remaining tasks and five open items |
| 2026-12-20 | Added Decision 2 (the skills taxonomy, Task 2, step 1 of 4): downloaded files instead of live APIs, ESCO ids, English only, exact matching. Added open items P9-6 and P9-7 |
| 2026-12-20 | Task 2, step 1 of 4 (follow-up): the ESCO licence was read on the official FAQ and open item P9-6 is closed. The download steps and file choices were checked on the ESCO and O*NET pages. Added open item P9-8 |
| 2026-12-20 | Task 2, step 2 of 4: the offline builder and the shared normaliser, with tests. Fixed the O*NET file name (Software Skills; Technology Skills before 31.1) in the three docs |
| 2026-12-20 | Task 2, step 3 of 4: the extract built from the real downloads, `app/skills/taxonomy.py` (loader and lookups), `aliases.yaml` (63 aliases) and 55 hand-checked phrases. Rules for a preferred label over an alternative label, ties, and bracketed parts recorded. Added open items P9-9 and P9-10 |