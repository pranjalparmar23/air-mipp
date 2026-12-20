# Universal interviews and learning (all roles, all users)

**Status:** Phase 9 started 2026-12-20. Task 1 (the role-family and seniority registry) is built. Tasks 2 to 18 follow.
**Owner:** Dev Lead. **Related:** `docs/architecture/knowledge-layer.md` (the tags the registry maps to), `docs/architecture/voice.md` (voice on and off in the interview setup).

This page records how the platform stops assuming a software engineer. It grows one decision per task, like `knowledge-layer.md` and `voice.md`. Everything runs on the **Groq free tier** and local code; no paid service is used.

## Decisions at a glance

| # | Topic | Decision |
|---|---|---|
| 1 | Role families and seniority | **One data file, `backend/app/registry/roles.yaml`.** 12 families and 6 levels. A family id is the knowledge `domain`, its track is the knowledge `role_family`, and a level maps to the knowledge `level`. Adding a family needs no code change. |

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

## Map of the remaining tasks

| Task | What | Uses the registry for |
|---|---|---|
| 2 | Skills taxonomy mapping (O*NET / ESCO) | skills per family |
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

## Changelog

| Date | Change |
|---|---|
| 2026-12-20 | First version: Decision 1 (the role-family and seniority registry, Task 1), the tests, the map of the remaining tasks and five open items |