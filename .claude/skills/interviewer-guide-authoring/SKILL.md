---
name: interviewer-guide-authoring
description: Write or revise an interviewer guide for AIR-MIPP mock interviews — the YAML file that says who the AI interviewer is, how it opens, how it picks the next question, what it never does, how hard to ask at each level and who the voices are on a panel. Use when adding an interview type, rewording how an interviewer behaves, or editing a file in backend/app/llm/interviewers/.
---

# Authoring an interviewer guide

A guide tells the AI interviewer how to run **one kind of interview**, in any field. The guides are data: one YAML file per interview type in `backend/app/llm/interviewers/<type id>.yaml`, plus `general.yaml` for the mixed mock interview the app has always run. `backend/app/registry/interviewers.py` loads and checks them. The interviewer turns the guide into the "brief" of the version 2 prompts.

Principles: **one owner for each thing, any field, one question at a time, never personal, the code picks the speaker.**

## One owner for each thing

Do not write in a guide what another file owns.

| What | Owner |
|---|---|
| What the interview looks at (its focus), its length, its fit for families and levels | `interview_types.yaml` (the `focus` list of the type) |
| How an answer is scored | the rubric in `backend/app/llm/rubrics/` (see the `interview-rubric-authoring` skill) |
| How the interviewer behaves | the guide (this skill) |
| What the field is (nursing, sales, finance) | the role-family hint, built from `roles.yaml` |

If a guide repeats a focus item or a scoring rule, the two copies drift apart.

## Step 1 — Define the interview

Before any wording, write down in your own words (do not copy interview guides or question banks from other sites):

- What a real interviewer in this setting does: who they are, how formal, how long a question is.
- How such an interview starts, and how it moves from one question to the next (probe once, then move on? pass between members?).
- What a good interviewer in this setting never does.
- Whether it has one interviewer or several. Only a `panel` delivery (see `delivery` in `interview_types.yaml`) has voices.

## Step 2 — Write the file

```
id: <interview type id>          # also the file name without .yaml
version: 1
persona: >                       # one line: who the interviewer is and the tone they keep
style: >                         # one line: how a question is asked (one at a time, how long)
opening: >                       # one line: how the first question is chosen
next_question: >                 # one line: how each later question is chosen
avoid:                           # 1 to 8 lines
  - ...
voices: []                       # [] for one interviewer, or 2 to 5 of the form below
  # - name: Hiring manager       # shown before the question; 30 characters at most
  #   concern: >                 # what this person cares about, so their questions differ
level_notes:                     # exactly the six levels in roles.yaml
  intern: >
  entry: >
  mid: >
  senior: >
  lead: >
  executive: >
```

Rules the loader enforces (it refuses the file and names it):

- The file name is the `id`. `version` is a whole number of 1 or more.
- Every line is at most 400 characters and has **no curly brace**: the text goes into a prompt template, where a brace would be read as a field.
- `avoid` has 1 to 8 lines. `voices` is empty or has 2 to 5 entries. A voice name has no colon, is unique ignoring case, and is 30 characters at most.
- `level_notes` has exactly one line for each seniority level, and no other keys.
- No unknown keys anywhere.

## Step 3 — Write for every field, not for software

The guides serve nurses, teachers, accountants and engineers alike. The field comes from the role-family hint, not from the guide.

- No wording that assumes software ("code", "developer", "algorithm", "database", "debug", "API"). The tests refuse these words.
- Give the level notes by what changes, not by how many years: intern and entry are approachable and about potential and basics; mid is working depth; senior presses on judgement and trade-offs; lead and executive ask about teams, decisions and accountability.
- `style` should say **one question at a time**, and keep the question short.

## Step 4 — Personal topics

An interviewer never asks about caste, religion, marriage or marital status, pregnancy, nationality, or salary history. A guide may name such a topic **only inside `avoid`**, to say do not ask about it. Never in `persona`, `style`, `opening`, `next_question`, a voice or a level note. The tests check this by whole words.

## Step 5 — Voices (panel and board only)

- The **code** chooses who speaks, in file order, cycling; the model never decides. Changing the order changes who asks which question, so do it on purpose.
- The question text starts with the member's name and a colon ("Hiring manager: ..."); a name the model writes by itself is stripped. So `name` must be short and read well before a question.
- Give each voice a `concern` that is genuinely different, so the candidate feels they are speaking to different people.
- The panel members do not react to each other or discuss the candidate in front of them.

## Step 6 — One thing in YAML that bites

A list item that contains a colon followed by a space (`: `) is read by YAML as a **mapping**, not a line of text, and the loader refuses the file. This hit three guides. Reword the line (use a dash, a comma or "that is"), or put the whole item in quotes. This applies to `avoid` lines in particular.

## Step 7 — Wire it in (checklist)

- Raise `version` in the file whenever any wording changes, however small.
- `backend/tests/unit/registry/test_shipped_interviewers.py`: update the line for the guide in `EXPECTED` (version and voice names, in order) **in the same commit**. A guide file that is added or removed fails the test until you do.
- A new selectable interview type needs a guide (`types_without_guide` reports a gap), a rubric, and an entry in `interview_types.yaml`.
- Nothing is repeated between guides: a line pasted into two guides fails a test.
- `docs/architecture/universal-interviews.md`: Decision 7 and the changelog.
- Check with: `cd backend && pytest tests/unit/registry tests/unit/llm tests/unit/agents/test_interview_agent_v2.py --no-cov -q`.

## Step 8 — Validate before relying on it

The tests check the **shape** of a guide, never what the model does with it.

1. Run a few real sessions of the type, for a technical and a non-technical role, at an entry and a senior level.
2. Read the questions. Is it one question at a time? Do the levels differ? Is the opening grounded? On a panel, does each member sound different? Is anything on the `avoid` list happening?
3. Fix the wording, raise `version`, and keep the transcripts as cases for the golden set (see the `eval-golden-set` skill). Use synthetic or your own practice transcripts, never a real person's.

Open items P9-22 (wording untested on real transcripts) and P9-23 (the company-claims rule is only an instruction) in `docs/architecture/universal-interviews.md` stay open until this has been done.

## Common mistakes

- Repeating the focus of the type or a scoring rule inside a guide.
- Role-specific or software wording in a guide meant for every field.
- A personal topic written as something to ask.
- A colon followed by a space inside a list item.
- A curly brace anywhere in the text.
- Changing wording without raising `version` and updating the pin.
- Voices that sound the same, or a voice list on a type that is not a panel.