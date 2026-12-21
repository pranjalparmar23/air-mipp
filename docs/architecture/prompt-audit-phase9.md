# Prompt audit for tech-only assumptions (Phase 9, task 3, step 1)

**Status:** step 1 of 4 done 2026-12-21. This is the audit only: nothing in the code or the prompts has changed yet. Steps 2 to 4 (neutral rewrite, role-family wiring, tests and docs) follow the plan at the end. Related: `docs/architecture/universal-interviews.md` (the registry, Decision 1), `backend/app/llm/prompts/` (the prompts), `backend/app/agents/` (the code that uses them).

## What was audited

The tracker names five agents: ResumeParser, ATS, SkillGap, JDAnalyzer and Question. Each was read in full, with the code that fills its inputs and uses its output.

| Agent | Prompt (`backend/app/llm/prompts/`) | Code read |
|---|---|---|
| ResumeParser (Phase 3) | `resume_prompts.py` | `agents/candidate/resume_parser.py`, `database/schemas.py` |
| ATS (Phase 3) | `ats_prompts.py` | `agents/candidate/ats_agent.py` |
| SkillGap (Phase 3) | `skill_prompts.py` | `agents/candidate/skill_gap_agent.py` |
| JDAnalyzer (Phase 5) | `jd_prompts.py` | `agents/recruiter/jd_analyzer.py`, `database/schemas.py` |
| Question (Phase 5) | `question_prompts.py` | `agents/recruiter/question_agent.py` |

Also looked at, because the task says "Phase 5 prompts": `recommendation_prompts.py` has no tech-only assumption (it explains a verdict that code already decided, and tells the model not to mention personal characteristics). `matching_prompts.py` defines `MATCHING_PROMPT`, but nothing in `app/` or `tests/` imports it, so it is dead text and is left alone.

**How to read the findings.** *High* means a non-technical user can get a wrong score or a hidden gap. *Medium* means likely lower quality. *Low* means wording. Everything here is read from the files, not run: how the real model reacts to these prompts is **not** tested (that is the golden set and judge calibration, Task 16). Where a finding predicts model behaviour it says "likely".

## Findings

### ResumeParser

| ID | Where | What | Effect on non-technical resumes | Severity | Fix |
|---|---|---|---|---|---|
| R-1 | `resume_prompts.py` line 51, 23; `schemas.py` `ProjectItem.tech_stack`, `ParsedResume.github` | The schema is "exactly these keys", and its only place for tools is `tech_stack`, its only place for links is `github`. | A portfolio, publications, licences or volunteering have no field. They are dropped or pushed into `projects` or `certifications`. | Medium | Keep the key names (see D1). Reword the prompt: `tech_stack` holds "tools, software, equipment or methods used", licences and registrations go in `certifications`. |
| R-2 | `resume_prompts.py` lines 60-62 | The skills rule has one good example, all software: `["Python", "FastAPI", "PostgreSQL", "Docker"]`. | Likely: a nurse or teacher gets sentence-like or empty skills. | Medium | Add one non-technical good example next to it. |
| R-3 | `resume_prompts.py` lines 77-141 | The only worked example is a backend engineer, 4 years, ending `"projects": []`. | Likely few-shot bias: the model copies the example's shape and vocabulary. | Medium | Add a second, short, non-technical example (see X-2 for the cost). |
| R-4 | `resume_prompts.py` line 64 | `experience_years` sums "professional (non-internship, non-project)" years. | Clinical placements, teaching practice and apprenticeships are unclear, and overlapping jobs may count twice. This also applies to technical resumes. | Low | **Not changed** in this task: it would move scores for everyone. Recorded as open item P9-13. |

### ATS

| ID | Where | What | Effect | Severity | Fix |
|---|---|---|---|---|---|
| A-1 | `ats_prompts.py` line 18 | Skills score is `matched_required / total_required * 40`. | If the JD has no required skills the formula divides by zero, and the prompt does not say what to do. JD parsing allows this (`jd_prompts.py` rule 2) and, see J-1, non-technical JDs are likely to hit it. The model improvises up to 40 points. | **High** | Say what to do: score the 40 points from responsibilities and qualifications, and say so in the summary (step 2). |
| A-2 | `ats_agent.py` `_trim_jd_for_scoring` | The JD view sent to the model has title, level, minimum years and the two skill lists. It drops `responsibilities` and `qualifications`. | For a JD whose requirements sit in those two lists, the model has nothing to score against. Related: the rubric's "domain/industry keywords" (15 points, line 21) refers to JD keywords that are not sent for anyone. | **High** | Step 3: send `responsibilities` and `qualifications` **only when `skills_required` is empty**. Technical JDs keep exactly today's input (see D3). |
| A-3 | `ats_prompts.py` line 22, rule 3 (line 45) | Formatting: 10 points if the resume has "skills, experience, education" sections. Flags "no skills section" and "no project details". | CVs without a skills section (clinical, teaching, executive) and roles with no projects lose points or get flagged for something that does not apply. | Medium | Reword: project details only where projects are normal for the role; a missing skills section only flagged if no skills appear anywhere. |
| A-4 | `ats_prompts.py` line 47, 55-83 | The recommendation example says "your technical stack". The worked example is a backend engineer with Kubernetes, Terraform and "an open-source infra project". | Likely: generic advice for a non-technical user mentions "technical stack" or open source. | Medium | Neutral wording plus a second example. |
| A-5 | `ats_prompts.py` line 20 | "15 if titles overlap, 8 if adjacent, 0 if unrelated", and "adjacent" is not defined. | For titles such as "Staff Nurse" and "Ward Sister" the model has nothing to judge adjacency by. | Low | The family hint lists the family's example roles (from the registry). |

### SkillGap

| ID | Where | What | Effect | Severity | Fix |
|---|---|---|---|---|---|
| S-1 | `skill_prompts.py` line 14 | "You are a **technical** recruiter". | Likely tilts the reading of every skill list to software. | Low | "recruiter". |
| S-2 | `skill_prompts.py` lines 46-67 | Both match lists ("same spelling" and "do not match") are software only: Postgres, K8s, JS, AWS, Docker. | With no non-technical pair, the model decides "CPR" vs "cardiopulmonary resuscitation" or "P&L" vs "profit and loss" on its own. The Task 2 measurement shows the taxonomy finds only about half the skills, so this comparison stays the main matcher. | Medium | Add reviewed non-technical pairs to both lists (you review them in step 2). |
| S-3 | `skill_prompts.py` line 83 | The example note says missing skills are "learnable in 2-3 weeks". | Likely: the model invents learning times for a licence or registration (RN, CPA, teaching certificate), which cannot be learned in weeks. | Medium | Rule: required licences and certifications are named as such, with no time estimate. |
| S-4 | `skill_gap_agent.py` lines 61-69 | If `jd_skills` is empty the agent returns `gap_percentage: 0.0` and the note "No required skills specified in the JD." with no model call. | A JD whose skills were never extracted (see J-1) shows a 0% gap, which reads as a perfect match. | **High** (with J-1) | Fixed upstream by J-1. The agent's result is left as it is and recorded as open item P9-14 (see D5). |

### JDAnalyzer

| ID | Where | What | Effect | Severity | Fix |
|---|---|---|---|---|---|
| J-1 | `jd_prompts.py` line 39 | `skills_required` is "**technical** skills, tools, frameworks, languages". | A sales, HR or nursing JD ("negotiation", "payroll", "patient assessment", "CPR") may yield an empty list. That empty list triggers A-1 and S-4. | **High** | Widen to "skills, tools, methods, certifications or licences that are explicitly required". Risk: more items for technical JDs too, which changes their ATS and gap denominators, so the step 4 tests pin a technical JD's output. |
| J-2 | `jd_prompts.py` lines 29-31; `schemas.py` line 155 | `role_level` is one of junior, mid, senior, lead, principal, staff, "inferred from title keywords". The registry's levels are intern, entry, mid, senior, lead, executive. | "Manager", "Director", "Head of", "Associate", "Trainee" and "Fresher" have no mapping, so they come back null or as an odd word. | Medium | Keep the current values and add non-technical hints (see D2). Moving to the registry's ids is Task 5. |
| J-3 | `jd_prompts.py` lines 66-118 | The only worked example is a Senior Backend Engineer. | Same few-shot bias as R-3. | Medium | Second short non-technical example. |
| J-4 | `jd_prompts.py` lines 47, 50 | Guides say "design systems, mentor juniors" and "BS in CS, worked at scale". | Wording only. | Low | Neutral examples. |
| J-5 | `jd_prompts.py` line 33 | `employment_type` allows full-time, part-time, contract, internship, temporary. | Shift-based, per-diem, locum and commission-only roles have no natural value. | Low | Hint only: map them to the nearest value, never invent a new one. |

### Question

| ID | Where | What | Effect | Severity | Fix |
|---|---|---|---|---|---|
| Q-1 | `question_prompts.py` line 30; `question_agent.py` lines 31, 117 | Categories are "technical", "skill-gap", "experience", "behavioral". Any unknown value is forced to "technical". | "Technical" is an odd label for a nurse or a salesperson, and the default is silently "technical". The recruiter screen (`CandidateDetail.tsx` line 296) shows the category as a text badge and does not branch on it, so a rename would be safe for the UI, but the API type is a plain string, so other callers are unchecked. | Low | Keep the values. Describe them in the prompt: "technical = knowledge or craft specific to the role's field". Renaming belongs with the interview-type registry (Task 4). |
| Q-2 | `question_prompts.py` lines 16-25 | The question types are gap, depth and behavioural. | Roles such as sales, support, healthcare and education are often assessed with scenario or role-play questions. | Low | **Not in this task.** It belongs to Tasks 4 and 7 (interview types and the interview agent). |
| Q-3 | `question_prompts.py` (no role hint) | The prompt has no idea what "good" looks like for the role's field. | Likely: generic questions for fields with their own norms (patient safety, safeguarding, compliance). | Medium | The family hint, once the role family is known. |

### Across all five

| ID | What | Severity | Fix |
|---|---|---|---|
| X-1 | Four of the five prompts (resume, ATS, JD, skill gap) teach with a backend-engineer example or a software stack. Examples teach the model more strongly than rules do. | Medium | One short non-technical example beside each technical one. |
| X-2 | **Token cost.** Rough sizes today (4 characters per token): resume 917, ATS 807, skill gap 680, JD 1,046, question 354. A second example adds about 300 to 400 tokens to a prompt. Groq's free tier has token limits per minute and per day, and an upload runs several of these in a row. | Medium | Keep added examples short; add the family hint only when a family is known (see below). Check your free-tier limits before step 2 is merged. |
| X-3 | **No test pins the text of these five prompts.** Only `test_evaluation_agent.py` imports a prompt. A reword can change what the model sees with nothing failing. | Medium | Step 4 adds a test that, with no role family, each prompt renders **exactly** today's text, so a technical user's request does not change by accident. |

## Checked and found fine

- The scoring rules in code are neutral: the ATS score is clamped to 0-100, the gap percentage is recomputed from counts, and question categories are forced into an allowed set. Nothing in those depends on a technical role.
- `recommendation_prompts.py` is neutral. The question agent already removes name and contact details before the model sees a resume.
- Dates, contact fields, education and "never invent data" rules in the resume and JD prompts are neutral.

## How the role-family hint would work (for step 2)

The registry already has, for each family, `label`, `description`, `track` and `example_roles`. A small helper would turn those into a short block (for example "This role is in the *Healthcare* family: ... Example roles: ..."), and each prompt would take it as an optional extra input. **With no family the block is empty and the prompt text is identical to today's.** The hint carries what the model cannot guess (what the field is, what its roles are called), and the neutral rewrite carries the rest. The registry has no per-family advice such as "licences matter here". Adding that is D4.

## Decisions (defaults I will use unless you say otherwise)

| # | Question | Default | Why |
|---|---|---|---|
| D1 | Rename `tech_stack` and `github`? | **No, keep the names.** Reword their meaning in the prompt. | `tech_stack` is used in the schema, the ATS and question agents, the matching agent and stored resume rows. A rename needs a data migration for no gain in this task. |
| D2 | `role_level` vocabulary? | **Keep junior / mid / senior / lead / principal / staff**, add non-technical title hints. Move to the registry's ids in Task 5. | Stored values and the pass-through to the ATS and question prompts stay the same. |
| D3 | Send responsibilities and qualifications to the ATS? | **Only when `skills_required` is empty.** | Technical JDs keep exactly today's input. |
| D4 | Per-family advice in `roles.yaml`? | **No.** Use `label`, `description`, `track` and `example_roles` only. Add a `prompt_hint` field later if the golden set shows it is needed. | It would change the Task 1 file, its loader checks and its tests. |
| D5 | Change `SkillGapAgent`'s empty-JD result? | **No.** Fix the cause in the JD prompt (J-1). Record the 0% gap as open item P9-14 for the recruiter-side work (Task 11). | It is a result shape the UI already renders. |

## Plan

| Step | What | Files (estimate) |
|---|---|---|
| 1 of 4 | This audit. **Done 2026-12-21** | `docs/architecture/prompt-audit-phase9.md` |
| 2 of 4 | Neutral rewrite of the five prompts and the hint helper. With no family the text must stay identical to today's for the technical path, so the neutral wording goes in only where the audit found a problem, and the new examples are added as extra text. | 5 prompt files, 1 new helper (`app/llm/prompts/family_hint.py`), tests for the helper |
| 3 of 4 | Optional `role_family` argument on the five agents (default none), the ATS rule D3, and the wiring. | 5 agent files and their tests |
| 4 of 4 | Pinning tests (no family gives today's text), non-technical fixtures with a fake model, doc update (Decision 3 here, open items P9-13 and P9-14), tracker note. | tests, docs |

One conflict to settle in step 2: fixes such as J-1, A-1 and A-3 change the text for **everyone**, not only when a family is given, so "identical to today's" can only hold for prompts that need no such fix. For the others the pinning test pins the new text and the change is listed. I will say so in the step 2 message, with the exact lines that changed.

## Open items raised here

| # | Item |
|---|---|
| P9-13 | `experience_years` rule (R-4): clinical placements, teaching practice, apprenticeships and overlapping jobs are not defined. Changing it moves scores for everyone, so it needs its own measurement. |
| P9-14 | An empty `skills_required` makes `SkillGapAgent` return a 0% gap with a note and no model call (S-4). The UI cannot tell "nothing missing" from "nothing could be read". Revisit with the recruiter work (Task 11). |

## Limits

Read, not run: no prompt was sent to the real model. The effects marked "likely" are predictions from how the prompts are written. Nothing here replaces the golden-set and judge-calibration work (Task 16).