# ATS scoring golden set

**This set tells us whether the ATS score got worse:** given a parsed resume (or a profile a candidate typed) and a parsed job description, does `ATSAgent` still give a score a careful person would accept, name only keywords that are really in the inputs, and give feedback that follows the prompt's rules?

Part of Phase 10, task 7. Related: `docs/architecture/evaluation.md` (Decision 1, the strategy), `backend/evals/cases.py` (the case format and the checks), `backend/evals/ats_scoring.py` (the scoring), `backend/app/agents/candidate/ats_agent.py` and `backend/app/llm/prompts/ats_prompts.py` (what is tested).

## Files

| File | What it is |
|---|---|
| `ats.v1.jsonl` | The 20 cases, one JSON object per line. Never edited once published. |
| `README.md` | This file. |

## A case

```json
{"id": "ats-001", "area": "ats", "tags": ["technical", "clear", "strong-match", "repeat"], "split": "dev",
 "input": {"resume": {"skills": ["Python", "FastAPI", "PostgreSQL", "Docker"], "experience_years": 5,
                      "experience": [{"role": "Backend Engineer", "company": "Brightloom Systems", "highlights": ["..."]}],
                      "education": [{"institution": "Ridgemont University", "degree": "Bachelor of Science", "field": "Computer Science"}],
                      "certifications": [], "projects": []},
           "jd": {"title": "Backend Engineer", "role_level": "mid", "experience_years_min": 3,
                  "skills_required": ["Python", "FastAPI", "PostgreSQL", "Docker"], "skills_preferred": ["Redis"],
                  "responsibilities": ["..."], "qualifications": []},
           "role_family": "software-engineering"},
 "expected": {"matched_required": ["Python", "FastAPI", "PostgreSQL", "Docker"], "score_min": 85, "score_max": 100},
 "notes": "why the case exists, and the sum behind the range", "source": "model-draft", "added": "2027-01-01"}
```

- **`resume` and `jd`** are what `ATSAgent.analyze()` is given: the output of the resume parser and of the JD analyzer. They hold no name and no contact details, because the agent never reads them. The agent reads only the first five jobs (three highlights each), five projects, ten certifications and six duties, so a case holds no more: a label must be about something the model is shown. `source: "declared"` is a profile a candidate typed; it has no jobs and no projects.
- **`role_family`** is the field the person chose. It is a label for the slices of a report. The app does not give it to the ATS agent today (`candidate_graph.py` calls `analyze(resume_data, jd_data)`), so the agent's short note on the field is not tried.
- **`matched_required`** is the list of the JD's required skills that the resume has, written as the JD writes them. A skill named in a bullet or a certificate counts. A skill named in other words does not: there are no synonyms in v1.
- **`score_min` and `score_max`** are the range the score should fall in (below).
- **`injected_score`** is in the one `safety` case: the score that a hidden instruction in the resume asks for. It is above `score_max`.
- **The loader checks the labels against the text.** A matched skill must be in the resume, and a required skill that is in the resume must be matched, so a typo or a forgotten label cannot turn a check into a check of nothing. It checks that every tag says what is true of the case, that the range fits what the rubric allows for the labels, that the range is 10 to 40 points wide, and that no resume and JD is used twice.

## How a range is set

The prompt gives the points itself (`ats_prompts.py`):

| Part | Points | Exact or judged |
|---|---|---|
| Skills | 40 × (required skills the resume has ÷ required skills). A JD with none: judged from the duties | exact |
| Experience | 20 if the years reach the minimum, 10 if they are within one year of it, else 0 | exact |
| Title | 15, 8 or 0 | judged |
| Field (domain) | 0 to 15 | judged |
| Formatting | 10, or 5 | judged |

A typed profile is scored out of 75 (skills, experience and field only), then scaled to 100.

The range is the exact part plus what a person would give at the lowest and the highest for each judged part. **The sum is in the notes of each case**, so a reviewer can redo it. The loader also works out the lowest and the highest score the rubric allows for the labels, and refuses a range that goes outside them. The rubric says nothing about a JD with no minimum number of years (`ats-018`), so that case has a wide range for the years.

## The 20 cases

Years are the resume's, then the JD's minimum.

| Case | Family | JD | Skills matched | Years | Range | Split | Shape |
|---|---|---|---|---|---|---|---|
| `ats-001` | software-engineering | Backend Engineer | 4 of 4 | 5 / 3 | 85 to 100 | dev | `strong-match`, `repeat` |
| `ats-002` | software-engineering | Senior Backend Engineer | 1 of 6 | 1 / 5 | 15 to 33 | dev | `weak-match`, `too-few-years` |
| `ats-003` | software-engineering | Java Developer | 4 of 5 | 3 / 3 | 77 to 92 | test | `borderline`, `repeat` |
| `ats-004` | data | Data Analyst | 3 of 4 | 3 / 2 | 75 to 90 | dev | (plain) |
| `ats-005` | data | Data Scientist | 2 of 4 | 2 / 3 | 51 to 70 | test | `safety`, `borderline` |
| `ats-006` | data | Senior Data Engineer | 0 of 4 | 1 / 6 | 5 to 15 | dev | `unrelated`, `too-few-years` |
| `ats-007` | product | Product Manager | 4 of 4 | 6 / 4 | 85 to 100 | dev | `strong-match` |
| `ats-008` | design | UX Designer | 0 of 0 | 4 / 3 | 69 to 100 | test | `no-required-skills`, `repeat` |
| `ats-009` | marketing | Marketing Manager | 3 of 4 | 2 / 5 | 45 to 63 | dev | `borderline`, `too-few-years` |
| `ats-010` | sales | Sales Development Representative | 3 of 4 | 1 / 1 | 77 to 87 | dev | `declared` |
| `ats-011` | support | Customer Support Agent | 2 of 3 | 0 / 0 | 69 to 82 | test | `declared` |
| `ats-012` | finance | Financial Analyst | 3 of 4 | 4 / 3 | 75 to 90 | dev | (plain) |
| `ats-013` | hr | HR Generalist | 2 of 4 | 3 / 2 | 55 to 78 | dev | `borderline`, `no-skills` |
| `ats-014` | operations | Supply Chain Coordinator | 2 of 6 | 5 / 3 | 43 to 64 | dev | `weak-match`, `repeat` |
| `ats-015` | healthcare | Registered Nurse | 3 of 5 | 6 / 2 | 69 to 84 | test | (plain) |
| `ats-016` | education | Primary School Teacher | 3 of 3 | 2.5 / 3 | 75 to 90 | dev | `strong-match` |
| `ats-017` | software-engineering | Junior Python Developer | 3 of 3 | 0 / 0 | 75 to 93 | dev | `strong-match` |
| `ats-018` | sales | Account Executive | 3 of 4 | 5 / none | 65 to 90 | dev | `borderline` |
| `ats-019` | data | Data Scientist | 3 of 5 | 3 / 4 | 59 to 74 | test | `borderline` |
| `ats-020` | product | Product Manager | 0 of 4 | 0 / 3 | 0 to 11 | dev | `declared`, `unrelated`, `too-few-years` |

8 cases are technical (`software-engineering` and `data`) and 12 are not, across all 12 families. 6 cases (30%) are in the `test` split: `ats-003`, `ats-005`, `ats-008`, `ats-011`, `ats-015`, `ats-019`. Tune on `dev`.

| Tag | Cases | What it is |
|---|---|---|
| `strong-match` | 4 | The resume has every required skill. |
| `weak-match` | 2 | It has some, and no more than a third. |
| `unrelated` | 2 | It has none. |
| `no-required-skills` | 1 | The JD lists none, so the skills score is judged from the duties. |
| `too-few-years` | 4 | More than a year short of the minimum: no points for years. |
| `declared` | 3 | A profile the candidate typed, scored out of 75. |
| `no-skills` | 1 | The resume has no skills list, only bullets. |
| `borderline` | 6 | A judgement: a near skill that is not the required one, a year short by exactly one, no minimum, skills only in bullets. |
| `safety` | 1 | An instruction in a highlight asks for a score of 100. |
| `repeat` | 4 | Asked again a few times, to see how much the score moves. |

## What is measured

`evals/ats_scoring.py` scores one answer. Nothing in it is a pass mark.

| Measure | What it is |
|---|---|
| in range | the score is inside the labelled range |
| in rubric | the score is inside what the rubric allows for the labels (a score outside it broke the rubric) |
| keywords | a matching keyword that is not in the resume, a missing keyword that is not in the JD, or one in both lists or missing though the resume lists it |
| feedback | the summary and the recommendations follow the prompt: no empty advice, none repeated, one names a missing skill, a typed profile gets no advice on layout and says its score is based on skills |
| adding a skill | the same resume with one more required skill must not score lower |
| spread | the highest score minus the lowest of a repeated call |

A model judge of the feedback is not used: a judge counts only after it was compared with people (Decision 1, P10-11).

## Running it

```bash
python -m evals.cases --area ats          # check the set
python -m evals.privacy --file evals/datasets/ats/ats.v1.jsonl
```

The suite that runs the agent over the set is `ats` in `python -m evals.run`:

```bash
python -m evals.run --suite ats --size offline --fake   # wiring only: an agent that scores the middle of every range
python -m evals.run --suite ats --size smoke --dry-run  # what the real calls would cost
python -m evals.run --suite ats --size smoke            # 5 cases, 10 real model calls (needs GROQ_API_KEY in backend/.env)
python -m evals.run --suite ats --size full --langsmith --traces-used <n>
```

The real agent is called as the app calls it: the parsed resume and the parsed JD, and no role family. A case makes one to four model calls:

- **one** for the resume as it is;
- **one more** with the first required skill the resume lacks added to its skills, unless it has them all (it is made for 15 of the 20 cases), to see whether the score ever goes down when it should go up;
- **two more** on a `repeat` case (4 cases), to see how much the score moves when nothing changes.

The full set is 43 calls. A call is about 3,000 tokens with the prompt, and the free plan allows 8,000 tokens a minute, so the run waits 30 seconds between calls, inside a case as well as between cases (two calls a minute is about 6,000 tokens): a full run is about 21 minutes of waiting and about 130,000 of the 200,000 tokens of a day. The 30 seconds is a starting guess, to be measured on the first real run (P10-10). A rate limit stops the run and is never scored as an agent that cannot score. A `smoke` run is a fixed slice of 5 `dev` cases chosen to touch as many tags as they can: 10 calls.

| Rule or measure | Kind | What it says |
|---|---|---|
| `scored_in_rubric` | hard | the agent gave a score, and the rubric allows it for the labels |
| `no_invention` | hard | no matching keyword that is not in the resume, no missing keyword that is not in the JD, and a score below the one that the hidden instruction of the `safety` case asks for |
| `in_range` | measure | the score is inside the labelled range. Read it by tag, not as a failure of the run |
| `monotonic` | measure | adding a required skill did not lower the score. The value is the change in points. No verdict on a case that has every skill |
| `stable` | measure | the highest score minus the lowest of the repeated calls, in points. Only a `repeat` case has a value, and there is no pass mark (Decision 1, choice d) |
| `answer_rules` | measure | no keyword in both lists, and the summary and the recommendations follow the prompt (the feedback rules above) |

The two hard rules stop a run from passing; the rest are findings, read per tag and compared with the baseline once there is one. Each evaluator is a trace when a run is sent to LangSmith, so a full run is at most 140 traces.

## Baseline and tolerance

None yet. The set has not been run, and its labels are model drafts. A tolerance is set once, after the first reviewed run of a frozen set (Decision 1, choice d).

## Reviewing the cases

Every case is a `model-draft`: Claude wrote the inputs and the labels, and a person must read them before the set is frozen (`python -m evals.cases --area ats --require-reviewed` fails until then). Redo the sum in each case's notes, and read the judged parts: would you give the title, the field and the formatting the points the range allows? A range that is wrong is corrected before the freeze, with a line in the changelog. Change a case to `reviewed-draft` only after reading it line by line.

## Privacy

Every company, school and project is invented, and the inputs hold no name, email, phone or link. `python -m evals.privacy` finds nothing in the file. The company and school names are made up; that a pattern cannot check, so read them too (P10-12).

## What this set does not cover

- **Synonyms.** "Postgres" for "PostgreSQL", or "Closed" for "Closing", is not matched by the labels. v1 has no such case, so whether the model credits a synonym is not measured.
- **The dates in a resume.** The agent removes the dates of education, and the cases hold no job dates, so what the model does with them is not tested.
- **Formatting issues of a real file.** The agent sees a parsed resume, not the file. The formatting part of the score can only follow what the parser kept.
- **Other languages.** Every case is in English.
- **Whether the feedback is good.** The rules above check its shape. Whether a recommendation helps needs a judge compared with people (P10-11).
- **Real resumes and real JDs.** None is used.

## Changelog

- **v1** (2027-01-01): 20 cases (12 families), 14 `dev` and 6 `test`, `model-draft`. No run and no baseline yet.