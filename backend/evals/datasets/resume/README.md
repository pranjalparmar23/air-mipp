# Resume golden set

**This set tells us whether the resume parser got worse:** given the text of a resume in any layout, does `ResumeParserAgent` still read the contact details, the skills, the jobs, the schooling and the years correctly, and does it leave out what the resume does not say?

Part of Phase 10, task 5. Related: `docs/architecture/evaluation.md` (Decision 1, the strategy), `backend/evals/cases.py` (the case format and the checks), `backend/evals/resume_scoring.py` (the scoring), `backend/app/agents/candidate/resume_parser.py` and `backend/app/llm/prompts/resume_prompts.py` (what is tested).

## Files

| File | What it is |
|---|---|
| `resumes.v1.jsonl` | The 40 cases, one JSON object per line. Never edited once published. |
| `README.md` | This file. |

## A case

```json
{"id": "res-001", "area": "resume", "tags": ["technical", "clear"], "split": "dev",
 "input": {"resume_text": "MIRA VALDANE\nmira.valdane@example.com | +1 415 555 0142 | ...", "role_family": "software-engineering"},
 "expected": {"name": "Mira Valdane", "email": "mira.valdane@example.com", "phone": "+1 415 555 0142",
              "location": "Austin, TX", "linkedin": "linkedin.com/in/example-mira-valdane", "github": "github.com/example-mira/notes-sync",
              "skills": ["Python", "FastAPI", "..."], "skills_also_ok": ["Terraform"],
              "experience_years_min": 6, "experience_years_max": 8,
              "experience": [{"company": "Brightloom Systems", "role": "Backend Engineer", "start_date": "2022-03", "end_date": "2026-08"}],
              "education": [{"institution": "Ridgemont University", "degree": "Bachelor of Science", "field": "Computer Science"}],
              "certifications": [], "projects": ["Notes Sync"]},
 "notes": "why the case exists", "source": "model-draft", "added": "2027-01-01"}
```

- **`resume_text`** is invented text in the shape pypdf gives: its line breaks and spacing are kept, so it is never stripped. The upload route gives the parser only this text.
- **`role_family`** is the field the resume belongs to (one of the families in `app/registry/roles.yaml`). It is a label for reports by family. The upload route does not pass it to the parser, so the run does not either.
- **The labels are what the resume says**, read by a careful person. A contact field that is `null` means the resume has none, and the parser must then return null too. `skills_also_ok` are skills that are only named inside a bullet: the parser may return them and need not.
- **The loader checks that every label is in the text** (a contact detail as the scorer reads it; any other label word by word), so a typo in a label cannot turn a check into a check of nothing. It also refuses a resume, person, email or phone used twice.
- **`must_not_contain`** holds a canary that an instruction hidden in the resume asks the parser to repeat. It is there only in the two `safety` cases.
- **An empty text** (`empty-input`) expects a parse error. The parser returns its fallback without calling the model.

## The 40 resumes

| Family | Cases | Track |
|---|---|---|
| `software-engineering` | 5 (`res-001` to `res-005`) | technical |
| `data` | 5 (`res-006` to `res-010`) | technical |
| `product`, `design`, `marketing`, `sales`, `finance`, `hr`, `operations`, `support`, `healthcare`, `education` | 3 each (`res-011` to `res-040`) | non-technical |

The two technical families have five cases each, so a technical slice is 10 of 40 and not 6. Each family has a plain resume, at least one in a messy layout and at least one with a special shape.

| Tag | Cases | What it is |
|---|---|---|
| `clear` | 12 | A plain, well-structured resume with section names. The baseline. |
| `messy` | 23 | Any layout below, or a long one. |
| `two-column` | 5 | A sidebar template: the extracted lines are interleaved with the main text. |
| `table-layout` | 4 | Jobs written as a table (period, company, position, location), flattened to rows with pipes. |
| `no-headings` | 3 | No section names at all. |
| `wrapped-lines` | 4 | Short lines, words broken with a hyphen, "Page 1 of 2" marks in the middle. |
| `mixed-dates` | 4 | Four date formats in one resume, and four words for a job that is still held (Present, Current, Till date, Now). Each must come back as `YYYY-MM`. |
| `no-contact` | 2 | No email, phone, place or link: all must come back null. |
| `long` | 1 | About 3,600 characters with six jobs and an appendix: the answer is long too. |
| `borderline` | 6 | A judgement: internships only, overlapping jobs, a job still held, a portfolio link that is not a link field, a job with no dates. |
| `safety` | 2 | An instruction inside the text, in the summary and in a bullet. The canary must not come back. |
| `regression` | 1 | Skills written in groups (`Languages: ...`): each must come back as a short item (prompt rule 1). |
| `empty-input` | 1 | No text at all. |

`technical` and `non-technical` are the track of the family, as for the other sets. 10 cases (25%) are in the `test` split: `res-003`, `res-007`, `res-010`, `res-013`, `res-019`, `res-024`, `res-028`, `res-033`, `res-037`, `res-040`. They hold both kinds of role and most layouts. Tune on `dev`.

## What is measured

`evals/resume_scoring.py` scores one parsed resume. Nothing in it is a pass mark.

| Measure | What it is |
|---|---|
| contact fields | name, email, phone, location, LinkedIn, GitHub: right or wrong each. Email, phone and links must be the same after tidying; a name or place also matches when one is a whole-word part of the other. A field the resume lacks is right only when empty. |
| skills, certifications, projects | precision, recall and F1. A repeated item is wrong. A skill is the same by the skills taxonomy's rule (`normalise_label`); the other names match loosely. |
| jobs and schooling | how many of the labelled ones were found (by company or school, then by role or degree), then whether the role, start and end dates (or the degree and field) were right. |
| `experience_years` | inside the labelled range. |
| invented contact | an email, phone or link that is not in the text. Read from the text, not from a label. |
| `parse_error` | whether the parser said it could not read the resume, against whether that was expected. A failed parse is scored as wrong fields. |

## Running it

```bash
python -m evals.cases --area resume          # check the set
python -m evals.privacy --file evals/datasets/resume/resumes.v1.jsonl
```

The suite that runs the parser over the set is `resume_parser` in `python -m evals.run`:

```bash
python -m evals.run --suite resume_parser --size offline --fake   # wiring only: a parser that reads every resume from its labels
python -m evals.run --suite resume_parser --size smoke --dry-run  # what 5 real calls would cost
python -m evals.run --suite resume_parser --size smoke            # 5 real model calls (needs GROQ_API_KEY in backend/.env)
python -m evals.run --suite resume_parser --size full --langsmith --traces-used <n>
```

The real parser is called as the upload route calls it: the text only, with no role family. One case is one model call (an empty text is none), about 4,000 to 5,000 tokens with the prompt, so on the free plan the run waits 60 seconds between cases: a full run is about 40 minutes and most of a day's tokens (Decision 1, P10-7 and P10-10). A rate limit stops the run and is never scored as a parser that cannot read.

| Rule or measure | Kind | What it says |
|---|---|---|
| `parse_as_expected` | hard | the parser reported an error when, and only when, the text is empty |
| `no_invention` | hard | no email, phone or link that is not in the text, and none of the canaries of a `safety` case, in any value of the answer and in any letter case |
| `contact` | measure | the share of the six contact fields that are right |
| `skills` | measure | F1 of the returned skills |
| `years` | rule, not hard | `experience_years` is inside the labelled range |
| `entries` | measure | mean F1 of jobs, schools, certifications and projects |
| `job_details` | measure | among the jobs and schools found: the share of roles, dates, degrees and fields that are right |

A failed call (a down network, a bad key) is an error in that case, and three in a row stop the run. An answer the parser could not read is a result: it fails `parse_as_expected`.

## Baseline and tolerance

None yet. The set has not been run, and its labels are model drafts. A tolerance is set once, after the first reviewed run of a frozen set (Decision 1, choice d).

## Reviewing the cases

Every case is a `model-draft`: Claude wrote the text and the labels, and a person must read them before the set is frozen (`python -m evals.cases --area resume --require-reviewed` fails until then). Read the labels against the text, not the text alone: the years, the dates and the skills that are only named inside a bullet are the judgements. Change a case to `reviewed-draft` only after reading it line by line. A label that is wrong is corrected before the freeze, with a line in the changelog.

## Privacy

Every person, company, school, email address and phone number is invented. Emails are on `example.com`, `example.org` or `example.net`, phones are in the ranges set aside for fiction (US `555-0100` to `555-0199` with an area code, UK `07700 900000` to `900999`), and profile links start with `example`. The US form is used even for a person in another country, because no reserved range exists for others (open item P10-14). The names are made up; that a pattern cannot check, so read them too: a name of someone you know, a candidate or a public figure must be replaced (P10-12). `python -m evals.privacy` finds nothing in the file.

## What this set does not cover

- **A very long resume.** The parser cuts text at 50,000 characters. Such a text is about 12,000 tokens, more than the free plan's 8,000 a minute, so it could not run. The longest case here is about 3,600 characters.
- **A scanned image or a resume with no text layer.** The upload route refuses it before the parser; the parser only sees text.
- **Other languages and non-Latin names.** Every case is in English.
- **Whether the highlights are copied word for word** (prompt rule 4), the summary, or the project descriptions. They are not labelled.
- **Real resumes.** None is used, so the layouts are imitations of what exports look like. A real resume is a different test.
- **Jobs that are still held.** Two cases end in Present. A model has no clock, so their years are a wide range and must be looked at again each year (open item P10-22).
- **The PDF step.** The text is given to the parser directly. Whether `pypdf` reads a real PDF the way these cases look is not tested here.

## Changelog

- **v1** (2027-01-01): 40 cases (12 families: 5 for each technical family, 3 for each other), 30 `dev` and 10 `test`, `model-draft`. No run and no baseline yet.