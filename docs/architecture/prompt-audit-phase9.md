# Prompt audit for tech-only assumptions (Phase 9, task 3)

**Status:** all 4 steps done 2026-12-21. Step 1 was this audit (the findings below are as written then). Steps 2 to 4 changed the prompts, the five agents and the tests; what became of each finding is in "Result" after the findings, and the design is in Decision 3 of `docs/architecture/universal-interviews.md`. Two more problems were found later and are added to the tables below: A-6 (in step 2) and S-5 (in step 4). Related: `docs/architecture/universal-interviews.md` (the registry, Decision 1), `backend/app/llm/prompts/` (the prompts), `backend/app/agents/` (the code that uses them).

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
| A-6 | `ats_agent.py` `_trim_resume_for_scoring` (found in step 2) | The resume view sent to the model has skills, years, experience, education and projects. It drops `certifications`. | A licence requirement (RN, CPA, teaching certificate) cannot be matched, even when the resume lists it. Sending certifications changes the input for technical resumes too (for example an AWS certificate). | **High** (non-technical), Low (technical) | Step 3: send certifications for everyone (decision D6). |

### SkillGap

| ID | Where | What | Effect | Severity | Fix |
|---|---|---|---|---|---|
| S-1 | `skill_prompts.py` line 14 | "You are a **technical** recruiter". | Likely tilts the reading of every skill list to software. | Low | "recruiter". |
| S-2 | `skill_prompts.py` lines 46-67 | Both match lists ("same spelling" and "do not match") are software only: Postgres, K8s, JS, AWS, Docker. | With no non-technical pair, the model decides "CPR" vs "cardiopulmonary resuscitation" or "P&L" vs "profit and loss" on its own. The Task 2 measurement shows the taxonomy finds only about half the skills, so this comparison stays the main matcher. | Medium | Add reviewed non-technical pairs to both lists (you review them in step 2). |
| S-3 | `skill_prompts.py` line 83 | The example note says missing skills are "learnable in 2-3 weeks". | Likely: the model invents learning times for a licence or registration (RN, CPA, teaching certificate), which cannot be learned in weeks. | Medium | Rule: required licences and certifications are named as such, with no time estimate. |
| S-4 | `skill_gap_agent.py` lines 61-69 | If `jd_skills` is empty the agent returns `gap_percentage: 0.0` and the note "No required skills specified in the JD." with no model call. | A JD whose skills were never extracted (see J-1) shows a 0% gap, which reads as a perfect match. | **High** (with J-1) | Fixed upstream by J-1. The agent's result is left as it is and recorded as open item P9-14 (see D5). |
| S-5 | `graphs/candidate_graph.py` lines 87-90, 136 and 168 (found in step 4) | The graph passes the resume's `skills` list as the candidate's skills, in all three places that call `SkillGapAgent`. `certifications` are not part of it. | **Caused by the J-1 fix.** The JD prompt now lists required licences and certificates in `skills_required` ("RN licence", "CPA"). A nurse who holds the licence has it in `certifications`, so the gap shows the licence as **missing**. The roadmap uses the same gap, so it would plan to "learn" a licence the person holds. For a technical user the same happens with a required certificate. | **High** (non-technical) | **Not fixed.** Needs a decision (open item P9-15): add the resume's certifications to the candidate skills at the three call sites. |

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
| X-3 | **No test pins the text of these five prompts.** Only `test_evaluation_agent.py` imports a prompt. A reword can change what the model sees with nothing failing. | Medium | Step 4 adds `tests/unit/llm/test_prompt_pins.py`: a fingerprint of each prompt's full text, so any edit fails a test. "Exactly today's text" could not hold, because the fixes in step 2 change text for everyone, so the test pins the **new** text. |

## Result (steps 2 to 4)

| ID | Status | Where it was dealt with |
|---|---|---|
| R-1 | Fixed | `resume_prompts.py`: rule 7 says what `tech_stack` and the link fields hold and that licences go in `certifications`. Names kept (D1). |
| R-2, R-3 | Fixed | A non-technical skills example in rule 1, and a second worked example (a staff nurse). |
| R-4 | **Not changed** | Open item P9-13. |
| A-1 | Fixed | `ats_prompts.py`: with no required skills, score the 40 points from responsibilities and qualifications, and say so in the summary. |
| A-2 | Fixed | `ats_agent.py`: duties and qualifications are sent when `skills_required` is empty (D3). |
| A-3, A-4 | Fixed | The formatting row and rule 3 no longer assume a skills or projects section; neutral recommendation wording; a second (nurse) example scoring 84. |
| A-5 | Fixed | "Adjacent" is defined as a closely related role in the same field; the hint lists the family's example roles. |
| A-6 | Fixed | `ats_agent.py`: certifications are sent (D6). |
| S-1, S-2 | Fixed | "recruiter"; non-technical pairs added to both match lists (proposed in step 2, for the owner to review) (MS Excel, P&L, CPR, CRM, RN; and do-not-match pairs such as Accounting and Auditing, Nursing and Phlebotomy). |
| S-3 | Fixed | Required licences are named as such, with no learning time; a second (nursing) example. |
| S-4 | **Not changed** | D5 and open item P9-14. |
| S-5 | **Open** | Found in step 4. Open item P9-15. |
| J-1 | Fixed | `skills_required` now covers skills, tools, methods, certifications and licences, with non-technical examples. |
| J-2 | Fixed | `role_level` hints for Trainee, Fresher, Graduate, Manager, Head of, Supervisor and "Staff Nurse" (a title, not the staff level). Values kept (D2). |
| J-3, J-4, J-5 | Fixed | A second (Staff Nurse) example, neutral guide examples, a rule for shift-based and per-diem roles. |
| Q-1, Q-3 | Fixed | The "technical" category is described as knowledge or craft of the role's field; the family hint is available. Names kept. |
| Q-2 | Not in this task | Tasks 4 and 7. |
| X-1 | Fixed | One non-technical example beside each technical one (resume, ATS, skill gap, JD). |
| X-2 | Measured | See below. |
| X-3 | Fixed | `tests/unit/llm/test_prompt_pins.py`. |

**Token cost, measured on the final text (4 characters per token, rough):**

| Prompt | Before | After |
|---|---|---|
| Resume | 917 | 1,426 |
| ATS | 807 | 1,216 |
| Skill gap | 680 | 1,008 |
| JD | 1,046 | 1,481 |
| Question | 354 | 372 |
| **Total** | **3,804** | **5,503** |

That is about 1,700 more tokens for an upload that runs all five, before any hint. A hint adds about 80 to 115 tokens to each prompt it goes into. The ATS input also grows by a few lines (certifications always; duties only for a JD with no skills). Check the totals against the Groq free-tier limits before relying on them; the second examples are the part to remove first if they are too much.

**What the tests pin.** Prompt text (a fingerprint of each of the five), the hint and its insertion point, that no family means the same chain and input as before, that a family adds the hint in front of the inputs, the ATS input changes, and five invented cases (nurse with and without listed skills, teacher, accountant, salesperson) plus a backend engineer run through all five agents with a scripted model. 271 tests were added in total.

## Changed after this task: the Question prompt (Task 14, step 2)

The Question prompt was changed once more on 2026-12-27, in Task 14 step 2 (commit `82d9a07`). It gained one rule of four lines: ask only about the role, the field and the candidate's own work and judgement, never write a question about age, gender, marital or family status, pregnancy, religion, caste, nationality, ethnicity, accent, health, disability, sexual orientation, appearance or politics, and do not use the profile to guess any of these. Nothing else in the prompt moved.

- **The pin was updated, not bypassed.** The fingerprint of the Question prompt in `tests/unit/llm/test_prompt_pins.py` is now `caf26d18…`, and the comment beside it says where the text changed and why. The other four prompts are as they were.
- **The token table above is for Task 3's text.** Its Question row (372) was measured before this rule. The rule adds 345 characters, about 86 tokens at the same rough 4 characters per token, so the Question prompt is now about 458 and the total about 5,590. The table was left as measured, so it still describes the Task 3 result.
- **The prompt is not the protection.** A model can ignore a rule, so the question agent also checks each question in code and drops any that names a protected topic (Decision 14 in `docs/architecture/universal-interviews.md`). The prompt rule only lowers how often that happens.
- **Open items here are unchanged.** P9-13 to P9-15 are not touched by this change.

## Checked and found fine

- The scoring rules in code are neutral: the ATS score is clamped to 0-100, the gap percentage is recomputed from counts, and question categories are forced into an allowed set. Nothing in those depends on a technical role.
- `recommendation_prompts.py` is neutral. The question agent already removes name and contact details before the model sees a resume (since Task 14 step 3 it also cuts protected statements from the resume text, see Decision 14).
- Dates, contact fields, education and "never invent data" rules in the resume and JD prompts are neutral.

## How the role-family hint works (built in steps 2 and 3)

The registry already has, for each family, `label`, `description`, `track` and `example_roles`. `app/llm/prompts/family_hint.py` turns those into a short block ("This role is in the Healthcare family: ... Example roles: ..." plus one line on the track), 331 to 463 characters, and `with_family_hint` inserts it in front of the line each prompt names as its insertion point (`HINT_BEFORE`). The hint is added to the prompt **text before it becomes a template**, so a prompt gets no new input variable and the agents' calls did not have to change.

Each agent method takes an optional `role_family` (`parse`, `analyze`, `generate`). It is passed **per call, not to the constructor**, because the recruiter graph is cached and its agents serve every request. `app/agents/_family_chain.py` returns the agent's own chain with no family (or `general`, or an id the registry does not know), and otherwise a chain with the hint, built once per family and kept. The hint carries what the model cannot guess (what the field is, what its roles are called), and the neutral rewrite carries the rest. The registry has no per-family advice such as "licences matter here". Adding that is D4.

**No caller passes a family yet.** The graphs, services and routes call the agents as before, because nothing at those call sites knows the family (`role_family` is not in any request or stored row). It is passed once `InterviewConfig` exists (Task 5) and in the recruiter and fresher work (Tasks 10 and 11).

## Decisions (defaults I will use unless you say otherwise)

| # | Question | Default | Why |
|---|---|---|---|
| D1 | Rename `tech_stack` and `github`? | **No, keep the names.** Reword their meaning in the prompt. | `tech_stack` is used in the schema, the ATS and question agents, the matching agent and stored resume rows. A rename needs a data migration for no gain in this task. |
| D2 | `role_level` vocabulary? | **Keep junior / mid / senior / lead / principal / staff**, add non-technical title hints. Move to the registry's ids in Task 5. | Stored values and the pass-through to the ATS and question prompts stay the same. |
| D3 | Send responsibilities and qualifications to the ATS? | **Only when `skills_required` is empty** (first 6 of each, strings only). | A technical JD, which lists skills, keeps today's JD input. (One small change for everyone: a `null` `skills_required` is now sent as `[]`.) |
| D4 | Per-family advice in `roles.yaml`? | **No.** Use `label`, `description`, `track` and `example_roles` only. Add a `prompt_hint` field later if the golden set shows it is needed. | It would change the Task 1 file, its loader checks and its tests. |
| D5 | Change `SkillGapAgent`'s empty-JD result? | **No.** Fix the cause in the JD prompt (J-1). Record the 0% gap as open item P9-14 for the recruiter-side work (Task 11). | It is a result shape the UI already renders. |
| D6 | Send `certifications` to the ATS? (A-6, step 3) | **Yes, for everyone**: strings only, at most 10. | A licence can be the main requirement and the model never saw it. It adds a few tokens for a technical resume. |
| D7 | Where does `role_family` go? (step 3) | **A keyword argument on each agent call, default `None`.** | The recruiter graph is cached (`lru_cache`), so a constructor argument could not change per request. With no family the agent runs the same chain as before. |

## Plan

| Step | What | Files (estimate) |
|---|---|---|
| 1 of 4 | This audit. **Done 2026-12-21** | `docs/architecture/prompt-audit-phase9.md` |
| 2 of 4 | Neutral rewrite of the five prompts and the hint helper. **Done 2026-12-21** | 5 prompt files, `app/llm/prompts/family_hint.py`, `tests/unit/llm/test_family_hint.py` (106 tests) |
| 3 of 4 | Optional `role_family` argument on the five agents (default none), the ATS changes D3 and D6. **Done 2026-12-21** | 5 agent files, `app/agents/_family_chain.py`, `tests/unit/agents/test_role_family_wiring.py` (57 tests) |
| 4 of 4 | Pinning tests, non-technical fixtures with a scripted model, this doc and Decision 3. **Done 2026-12-21** | `tests/unit/llm/test_prompt_pins.py` (46 tests), `tests/unit/agents/test_non_technical_fixtures.py` (62 tests), 2 docs |

One conflict was settled in step 2: fixes such as J-1, A-1 and A-3 change the text for **everyone**, not only when a family is given, so "identical to today's" could only hold for text no fix touched. The pinning test therefore pins the new text. Only 18 lines of the original prompts were changed or removed in step 2; the rest was added.

## Open items raised here

| # | Item |
|---|---|
| P9-13 | `experience_years` rule (R-4): clinical placements, teaching practice, apprenticeships and overlapping jobs are not defined. Changing it moves scores for everyone, so it needs its own measurement. |
| P9-14 | An empty `skills_required` makes `SkillGapAgent` return a 0% gap with a note and no model call (S-4). The UI cannot tell "nothing missing" from "nothing could be read". Revisit with the recruiter work (Task 11). |
| P9-15 | **A held licence shows as missing (S-5).** `candidate_graph.py` passes only the resume's `skills` to the skill-gap agent, in three places, while the JD prompt now puts required licences and certificates in `skills_required`. Proposed fix: pass the resume's skills plus its certifications at those three places, with a test. It changes the gap input for technical users who hold a certificate, so it needs a decision before it is built. |

## Limits

No prompt was sent to the real model, in the audit or afterwards. The effects marked "likely" are predictions from how the prompts are written. The step 4 tests use a scripted model: they show what the model is **shown** (the hint, the certifications, the duties, no personal details) and that the code copes with realistic replies. They cannot show that the real model answers well. Nothing here replaces the golden-set and judge-calibration work (Task 16).