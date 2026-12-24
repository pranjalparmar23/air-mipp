---
name: interview-rubric-authoring
description: Write or revise a scoring rubric for mock interviews in AIR-MIPP — dimensions, anchored 0–10 levels, fairness rules and the JSON output contract — for technical and non-technical roles. Use when adding an interview type, changing evaluation dimensions, or editing evaluation_prompts.py.
---

# Authoring an interview rubric

A rubric tells the evaluator what "good" looks like for one interview type, so scores are consistent, explainable and fair. Each interview type has its own rubric file in `backend/app/llm/rubrics/<type id>.yaml`, loaded and checked by `backend/app/registry/rubrics.py` (Phase 9, task 6). The `general` rubric holds the four dimensions the app always scored (`communication`, `technical_knowledge`, `problem_solving`, `confidence`) and is the fallback for a type with no file. How the interviewer behaves is a separate file, the guide (see the `interviewer-guide-authoring` skill): one owner for each thing.

Principles: **evidence over impression, anchored levels, content over delivery, fair across roles and speakers.**

## Step 1 — Define the interview type

Write down, before any scoring text:

- Who is being interviewed and for what kind of role (technical, behavioural, sales, design, operations, finance, healthcare support, and so on).
- What a competent hire does well in that role. Use your understanding of the role, and write the rubric in **your own words**. Do not copy interview guides or question banks from other sites.
- What the mock interview can realistically observe in a text or voice conversation. Do not score what a conversation cannot show.

## Step 2 — Choose dimensions

- Use **3 to 5** dimensions. More dimensions blur together and the model scores them inconsistently.
- Each dimension gets a one-line **definition**, and a one-line **not this** that keeps it apart from its neighbours (for example, `communication` is not the same as technical correctness).
- Take the dimensions from what the interview type looks at (the `focus` list of the type in `interview_types.yaml`): about one dimension for each focus item. Reuse a key from another rubric only when it means the same thing. Each dimension also gets a `label` and a `short` axis name (16 characters at most, for the corner of a chart), and a `weight`; the weights of a rubric add up to 1 and no dimension is a token or dominates.
- Keys are `snake_case` and stable. Changing a key later breaks stored feedback and the UI.

## Step 3 — Anchor every level

For each dimension, describe what each band **looks like in a transcript**. Use observable behaviour, not adjectives.

| Band | Meaning |
|---|---|
| 0–2 | Absent, off-topic or incorrect |
| 3–4 | Present but vague, partial or shaky |
| 5–6 | Adequate: correct and relevant, little depth |
| 7–8 | Strong: specific, well reasoned, handles follow-ups |
| 9–10 | Outstanding: reserve for genuinely exceptional answers |

Example for `problem_solving` (technical role):
- 3–4: Jumps to an answer without stating assumptions; cannot explain why.
- 7–8: Clarifies the problem, compares at least two approaches, names trade-offs.

Rules that keep scoring honest:
- A short, vague or off-topic answer scores low. Do not inflate to be kind.
- Score the **candidate**, not the interviewer.
- Feedback cites what the candidate actually said.
- If a dimension was never observable in the transcript, say so instead of inventing a score (the code then fills it with the mean of the others, as it does today).

## Step 4 — Fairness rules (put them in the prompt)

- Judge **content, not delivery**: do not penalise accent, grammar, filler words, pauses or speech-recognition errors. Penalise unclear *reasoning*, not unclear *transcription*.
- Do not infer or use name, gender, age, nationality, school prestige or region.
- Do not reward length or confident tone by itself.
- Technical depth is judged against the role's needs, not against a software-engineering yardstick. Non-technical roles must not be scored as weak engineers.
- Text mode must always be a full alternative to voice.

## Step 5 — Output contract

- The prompt asks for **JSON only**: no markdown fences, no commentary, exactly the agreed keys.
- Literal braces in the prompt are doubled (`{{ }}`), because it goes through `ChatPromptTemplate`.
- Lists are capped (4 items each): `strengths`, `improvements`. `summary` is two sentences.
- **Never trust the model for arithmetic.** The overall score is computed in code from the dimension scores. Scores are clamped to 0–10 and coerced from strings.
- Parse with `parse_llm_json`. On any failure the agent returns the zeroed fallback with `_parse_error: True`.

## Step 6 — Write the file

One self-contained, versioned YAML file, `backend/app/llm/rubrics/<interview type id>.yaml` (the file name is the `id`):

```
id: <interview type id>
version: 1
audience: >                      # who is scored, in which setting
dimensions:                      # 3 to 5, as a list
  - key: <snake_case>            # stable: it is stored in feedback and shown by the app
    label: <name shown in the breakdown>
    short: <axis name, 16 characters at most>
    weight: 0.25                 # all weights add up to 1
    definition: >
    not_this: >                  # what is NOT scored here, so neighbours stay apart
    anchors:                     # exactly these five bands, quoted
      "0-2": >
      "3-4": >
      "5-6": >
      "7-8": >
      "9-10": >
level_notes:                     # one line for each level in roles.yaml: intern, entry, mid,
  intern: >                      # senior, lead, executive. The anchors are written for a
  ...                            # typical mid-level candidate; this line moves the bar
fairness_notes:                  # a non-empty list of lines
  - ...
```

Rules the loader enforces (it refuses the file and names it): no unknown keys, 3 to 5 dimensions with unique keys, weights adding up to 1, all five bands on every dimension, all six levels in `level_notes`, non-empty lines. The wording goes into the prompt as a variable, so a curly brace is only text; still, avoid them.

Increase `version` whenever wording or a dimension changes. The id and version are stored with the feedback (the `rubric` object), so scores from different versions are never compared as if equal. Remember that a score the model leaves out is filled with the weighted mean of the others, so every dimension must be observable in a conversation.

Never score delivery (accent, pauses, filler words, nervousness), and never score who the candidate appears to be. The tests check the basics of the fairness notes and that no rubric scores delivery.

## Step 7 — Wire it in (checklist)

- The file itself, in `backend/app/llm/rubrics/`. A new selectable interview type needs a rubric (`types_without_rubric` reports a gap) and a guide (see the `interviewer-guide-authoring` skill).
- `backend/tests/unit/registry/test_shipped_rubrics.py`: update `EXPECTED` (version, dimension keys and weights) and `SHORTS` in the **same commit**. A rubric file that is added or removed fails the test until you do.
- The prompt text and the JSON shape come from `backend/app/llm/prompts/rubric_block.py` and `evaluation_prompts.py` (`EVALUATION_PROMPT_V2`). A new rubric needs no code change; changing how any rubric is rendered does.
- The score is worked out in `backend/app/agents/shared/evaluation_agent.py` (`_normalize_with_rubric`): the weighted mean of the dimension scores, never from the model. The `DIMENSIONS` tuple there belongs to the old four-dimension path only.
- The API returns the rubric in the feedback (`rubric.dimensions`: `key`, `label`, `short`, `weight`). **The feedback screen must read its dimensions from there** (`frontend/src/candidate/InterviewFeedback.tsx` and `frontend/src/services/api.ts`), with the four old keys only as the fallback when `rubric` is missing. Open item P9-24 in `docs/architecture/universal-interviews.md` tracks this until it is done.
- `docs/architecture/universal-interviews.md` (Decision 6) and `docs/api/api-reference.md` if a field changes.
- The golden set and evals (see the `eval-golden-set` skill).
- Check with: `cd backend && pytest tests/unit/registry tests/unit/agents/test_evaluation_agent_rubric.py --no-cov -q`.

## Step 8 — Validate before shipping

1. **Hand-score** at least 10 transcripts per rubric, covering weak, middling and strong answers and several role types. Use synthetic transcripts or your own practice sessions, never a real person's. Open item P9-21 stays open until this has been done for every rubric.
2. Run the evaluator on the same transcripts and compare. Aim for most scores within ±1 of the human score; investigate every larger gap, then fix the **anchors**, not the data.
3. **Fairness probes:** take one strong answer and rewrite the surface (different name, a non-native phrasing, added filler words). The scores should not change materially.
4. Keep these cases as part of the golden set so later prompt or model changes are caught.

## Common mistakes

- Vague anchors ("good communication"). The model cannot tell a 6 from a 7.
- Dimensions that overlap, so one weakness is punished twice.
- Letting the model compute the overall score.
- One technical rubric reused for every role.
- Scoring delivery when the role does not need it.
- Changing keys or wording without bumping `version` and updating the pins.
- A dimension the conversation cannot show, which the code then fills with a neutral value.
- Leaving the feedback screen on the four old keys when a rubric has others.