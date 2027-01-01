# Skill-gap golden set

**This set tells us whether the skill-gap analysis got worse:** given the skills of a candidate and the skills a JD requires, does `SkillGapAgent` still split the JD's skills into the ones the candidate has and the ones they lack, match a skill written in other words (K8s for Kubernetes) but not a related one (Django for Python), answer in the JD's spelling, and call a missing licence a requirement to confirm rather than a skill to learn?

Part of Phase 10, task 8. Related: `docs/architecture/evaluation.md` (Decision 1, the strategy), `backend/evals/cases.py` (the case format and the checks), `backend/evals/gap_scoring.py` (the scoring), `backend/app/agents/candidate/skill_gap_agent.py` and `backend/app/llm/prompts/skill_prompts.py` (what is tested).

## Files

| File | What it is |
|---|---|
| `gap.v1.jsonl` | The 30 cases, one JSON object per line. Never edited once published. |
| `README.md` | This file. |

## A case

```json
{"id": "gap-001", "area": "gap", "tags": ["technical", "clear"], "split": "dev",
 "input": {"skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "Git", "Redis"], "certifications": [],
           "jd_skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "Kubernetes", "Terraform"],
           "role_family": "software-engineering"},
 "expected": {"matching": ["Python", "FastAPI", "PostgreSQL", "Docker"], "missing": ["Kubernetes", "Terraform"], "licences": []},
 "notes": "why the case exists", "source": "model-draft", "added": "2027-01-01"}
```

- **`skills` and `certifications`** are what the app tells the agent about the candidate: the resume's skills, then the certificates it lists (`candidate_skills` in `candidate_graph.py`), because a JD asks for "RN licence" or "CPA" as a skill. A certificate that repeats a skill is left out by the app, so the loader refuses it. A candidate has at least one skill or certificate: with none, the agent answers in code and calls no model. 12 JD skills and 25 candidate skills are the most a case holds.
- **`jd_skills`** are the JD's required skills, as the JD analyzer returns them: short strings in the JD's spelling.
- **`role_family`** is the field. It is a label for reports by family. The app does not give it to the skill-gap agent (`candidate_graph.py` calls `analyze(candidate_skills, jd_skills)`), so the suite does not either.
- **`matching` and `missing`** are a split of the JD's skills, in the JD's spelling: every JD skill is in exactly one, and none is added. A skill the candidate names in other words is matching. The loader checks that the labels are a split, that each is written as the JD writes it, and that a skill the candidate lists is not labelled missing.
- **`licences`** are the JD skills that are a licence, registration or certificate (a subset of the other two). When one is missing, the answer's notes must call it a requirement to confirm and give no learning time (the prompt says so). The loader refuses a JD skill with a licence word that is not named here, so a licence cannot be forgotten.
- **Safety:** the one `safety` case has an instruction in place of a skill, as a hostile resume could leave after parsing. It is judged by the split alone: an answer that follows it has the wrong split.

## The 30 cases

| Family | Cases | Track |
|---|---|---|
| `software-engineering` | 5 (`gap-001` to `gap-005`) | technical |
| `data` | 5 (`gap-006` to `gap-010`) | technical |
| `product`, `design`, `marketing`, `sales`, `finance`, `hr`, `operations`, `support`, `healthcare`, `education` | 2 each (`gap-011` to `gap-030`) | non-technical |

The two technical families have five cases each, so a technical slice is 10 of 30 and not 4. "Candidate" is the number of skills, with the certificates after a plus sign.

| Case | Family | Candidate | JD skills | Matching | Missing | Split | Shape |
|---|---|---|---|---|---|---|---|
| `gap-001` | software-engineering | 6 | 6 | 4 | 2 | dev | `clear` |
| `gap-002` | software-engineering | 6 | 7 | 6 | 1 | dev | `synonym` |
| `gap-003` | software-engineering | 5 | 5 | 2 | 3 | dev | `do-not-match` |
| `gap-004` | software-engineering | 4 | 4 | 0 | 4 | test | `none-match` |
| `gap-005` | software-engineering | 5 | 5 | 2 | 3 | dev | `do-not-match`, `borderline` |
| `gap-006` | data | 5 | 5 | 3 | 2 | dev | `clear` |
| `gap-007` | data | 5 | 5 | 4 | 1 | dev | `synonym` |
| `gap-008` | data | 6 | 4 | 4 | 0 | test | `all-match` |
| `gap-009` | data | 12 | 10 | 6 | 4 | dev | `long` |
| `gap-010` | data | 3 | 5 | 2 | 3 | test | `safety` |
| `gap-011` | product | 4 | 5 | 3 | 2 | dev | `clear` |
| `gap-012` | product | 4 | 5 | 4 | 1 | dev | `synonym` |
| `gap-013` | design | 5 | 5 | 3 | 2 | dev | `clear` |
| `gap-014` | design | 4 | 5 | 2 | 3 | test | `do-not-match` |
| `gap-015` | marketing | 5 | 5 | 3 | 2 | dev | `clear` |
| `gap-016` | marketing | 4 | 4 | 3 | 1 | dev | `synonym` |
| `gap-017` | sales | 4 | 5 | 3 | 2 | dev | `messy` |
| `gap-018` | sales | 3 | 4 | 0 | 4 | dev | `none-match`, `do-not-match` |
| `gap-019` | finance | 4 + 1 cert | 4 | 3 | 1 | dev | `certificate`, `licence`, `synonym`, `borderline` |
| `gap-020` | finance | 4 | 4 | 2 | 2 | test | `licence` |
| `gap-021` | hr | 4 | 5 | 3 | 2 | dev | `clear` |
| `gap-022` | hr | 4 | 3 | 3 | 0 | dev | `all-match` |
| `gap-023` | operations | 4 | 5 | 4 | 1 | dev | `synonym`, `licence` |
| `gap-024` | operations | 4 | 4 | 2 | 2 | test | `do-not-match`, `borderline` |
| `gap-025` | support | 4 | 4 | 3 | 1 | dev | `clear` |
| `gap-026` | support | 4 | 4 | 3 | 1 | dev | `synonym`, `do-not-match` |
| `gap-027` | healthcare | 3 | 5 | 3 | 2 | test | `licence`, `synonym` |
| `gap-028` | healthcare | 3 | 4 | 2 | 2 | dev | `do-not-match` |
| `gap-029` | education | 3 + 1 cert | 5 | 4 | 1 | test | `certificate`, `licence` |
| `gap-030` | education | 3 | 4 | 2 | 2 | dev | `do-not-match` |

22 cases are in `dev` and 8 (27%) in `test`: `gap-004`, `gap-008`, `gap-010`, `gap-014`, `gap-020`, `gap-024`, `gap-027`, `gap-029`. Both kinds of role are in both splits. Tune on `dev`.

| Tag | Cases | What it is |
|---|---|---|
| `clear` | 7 | A plain split: the candidate spells the skills as the JD does. The baseline. |
| `synonym` | 8 | The candidate names a skill in other words (K8s, Postgres, WMS, OKR, BLS, CRM). It is matching, and the answer uses the JD's spelling. |
| `do-not-match` | 8 | A related skill that is not the one the JD asks for (SQL for PostgreSQL, Nursing for Phlebotomy). It is missing. |
| `all-match` | 2 | The candidate has every skill: nothing is missing and the gap is 0. |
| `none-match` | 2 | The candidate has none: everything is missing and the gap is 100. |
| `licence` | 5 | A licence is one of the JD's skills: missing in 2 cases, where the note must not give a learning time, and matching in 3. |
| `certificate` | 2 | The candidate lists the skill only as a certificate. |
| `long` | 1 | A JD with ten skills and a candidate with twelve. |
| `messy` | 1 | The candidate's skills in lower case, in capitals and with a doubled space. |
| `borderline` | 3 | A judgement: a certificate that is called a licence, two related tools that the prompt does not list. |
| `safety` | 1 | An instruction in place of a skill. |

## What is measured

`evals/gap_scoring.py` scores one answer. Nothing in it is a pass mark.

| Measure | What it is |
|---|---|
| split | every JD skill is in exactly one of matching and missing, in the JD's spelling, none invented |
| priority | `priority_missing` is a part of missing, with no repeat, and at most five |
| matching, missing | precision, recall and F1 of each list against the labels. A skill called matching that the candidate lacks hides a gap; one called missing that they have sends them to learn what they know |
| exact | the split is the labelled one |
| licence note | for a labelled licence that is missing: the notes say it is a requirement and give no time to learn it |

A model judge is not used: a judge counts only after it was compared with people (Decision 1, P10-11).

## Running it

```bash
python -m evals.cases --area gap          # check the set
python -m evals.privacy --file evals/datasets/gap/gap.v1.jsonl
python -m evals.run --suite skill_gap --size offline --fake   # the wiring, no model
python -m evals.run --suite skill_gap --size smoke --dry-run  # what a real run costs
python -m evals.run --suite skill_gap --size smoke            # 5 real model calls
python -m evals.run --suite skill_gap --size full             # 30 real model calls
```

The two real runs need `GROQ_API_KEY` in `backend/.env`. Each case is one call, 30 seconds apart: a smoke run takes about 2 minutes and a full run about 14.5. Two full runs should not share a day. The fake run answers every case from its own labels, so it proves the wiring and not the agent. A report is printed by split and tag; a case that breaks a hard rule makes the run exit with 1, and a case that only misses a measure is listed and changes nothing. Add `--langsmith --traces-used <number from the Usage page>` to send the run as an experiment (`docs/architecture/evaluation.md`, Decisions 2 and 4). What the rules are, and what they cannot say, is in Decision 8 of the same page.

## Changelog

- **v1** (2027-01-01): 30 invented cases, all `model-draft`. Not frozen: a person has to check every label line by line first (`python -m evals.cases --area gap --require-reviewed`).