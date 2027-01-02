# Golden sets

**This folder holds the hand-checked test cases we run the AI against, to see whether a change made it better or worse.** A prompt edit, a new model or a rebuilt knowledge base is only safe once these numbers have been compared with the last run.

Part of Phase 10, tasks 3 and 4. Related: `backend/evals/cases.py` (the case format and the checks), `backend/evals/run.py` (running a suite, and sending it to LangSmith), `backend/evals/freeze.py` (freezing a version), `backend/evals/privacy.py` (the personal-data scan), `backend/evals/langsmith_upload.py` (the copy in LangSmith), `.claude/skills/eval-golden-set/SKILL.md` (how to build a set), `docs/architecture/universal-interviews.md`.

## The sets

| Area | File | Case ids | What it tells us | Runner | Added in |
|---|---|---|---|---|---|
| `retrieval` | `knowledge/retrieval.v<N>.jsonl` | `ret-001` | Does search still find the right pages, and nothing when nothing fits? | `evals.run_retrieval` | Phase 7, task 13 |
| `roadmap` | `roadmap/links.v<N>.jsonl` | `rdm-001` | Does the learning plan link only to pages we retrieved, show its sources, and ignore instructions hidden in its input? | `evals.run_roadmap` | Phase 7, task 13 |
| `voice` | `voice/answers.v<N>.jsonl` | `vce-001` | Does a recording still come back as the right words, with its fillers, pauses and pace found, and is a recording of silence still refused? | `evals.run_voice` | Phase 8, task 16 |
| `fairness` | `fairness/pairs.v<N>.jsonl` | `fai-001` | Does the evaluator give the same score to two answers that differ only in the name, the phrasing, or typed against spoken? | `evals.run_fairness` | Phase 9, task 14 |
| `calibration` | `calibration/transcripts.v<N>.jsonl` | `cal-001` | Does the evaluator score like a person? | `evals.run_calibration` | Phase 9, task 16 |
| `resume` | `resume/resumes.v<N>.jsonl` | `res-001` | Does the resume parser still read the contact details, skills, jobs, schooling and years from a resume in any layout, and leave out what the resume does not say? | `evals.run` | Phase 10, task 5 |
| `ats` | `ats/ats.v<N>.jsonl` | `ats-001` | Does the ATS score still fall where a careful person puts it, name only keywords that are in the inputs, and give feedback that follows the prompt's rules? | `evals.run` | Phase 10, task 7 |
| `jd` | `jd/jd.v<N>.jsonl` | `jda-001` | Does the JD analyzer still read the title, level, kind of job and minimum years from a job description in any layout, keep the required skills apart from the preferred ones as short strings, and leave out what the text does not say? | `evals.run` | Phase 10, task 8 |
| `gap` | `gap/gap.v<N>.jsonl` | `gap-001` | Does the skill-gap analysis still split a JD's skills into those the candidate has and those they lack, match a skill written in other words but not a related one, answer in the JD's spelling, and call a missing licence a requirement to confirm? | `evals.run` | Phase 10, task 8 |
| `answer` | `answer/answer.v<N>.jsonl` | `ans-001` | Does the opening question of a mock interview still rest on the pages it was given: each page it used listed once with its own link and licence (and none when nothing matched), a notice when it is not based on reviewed sources, no hidden instruction followed, no copied page, and no number or name that is in none of its inputs? | `evals.run` | Phase 10, task 10 |
| `skills` | `skills/mapping.v<N>.jsonl` | `skm-001` | Does a skill phrase map to the right skill, and to none when none fits? | `evals.run_skills` | Phase 9, task 2 |

`skills` is not an area of `cases.py`: its cases have their own format and are read by `evals.run_skills`, not by `python -m evals.cases`. It is not uploaded to LangSmith by `evals.langsmith_upload`, which copies the ten areas of `cases.py` only. It is frozen with `--file` (see "Freezing a version").

Every folder here also has its own `README.md`: the purpose, the metric, the baseline and a changelog for that set. Read it before changing the set.

## The rules

- **The JSONL files are the source of truth.** One JSON object per line, in `backend/evals/datasets/<folder>/<name>.v<N>.jsonl`. The copy in LangSmith is made from them and is never edited there.
- **A published version is never edited.** A change becomes `v2`, with a line in that set's README. A version is published when a person has checked every case and it is frozen (below). Until then it is a draft and may still change.
- **Every case says where it came from.** `source` is `hand-written` (a person wrote it and checked the expected values), `model-draft` (Claude wrote it, and it does not count until a person has checked it) or `reviewed-draft` (a model draft that a person has since checked line by line). A set with a `model-draft` case cannot be frozen.
- **Each case is in the `dev` or the `test` split.** Tune on `dev`. Look at `test` only to confirm a change. About 20 to 30 percent of a set is `test`.
- **Synthetic data only.** Cases hold invented people, invented companies and text we wrote. No real resume, name, email, phone number, or text copied from a website or a book, and no secret. The voice scripts are invented; the recordings are the voice of the person who read them, with their agreement, and stay on the owner's computer. Recordings and the people's ratings are ignored by git. A check finds what a pattern can find (see "Checking for personal data" below). It cannot see a real name, so invent the names too: never the name of someone you know, a candidate or a public figure.
- **Expected values describe what a good answer holds, not exact text.** A retrieval case names keywords and a source, never a chunk id, because chunk ids change when the knowledge base is rebuilt.
- **Never change an expected value just to make a run pass.** If a label was wrong, say why in the changelog of that set.

## Checking a set

From `backend/`:

```bash
python -m evals.cases                       # check every set, and print its size and tags
python -m evals.cases --area retrieval      # one area
python -m evals.cases --require-reviewed    # fail while any case is still a model-draft
```

## Checking for personal data

```bash
python -m evals.privacy                        # every set
python -m evals.privacy --file my_draft.jsonl  # one file, wherever it is
```

It finds an email address, a phone number, an ID number (PAN, US social security number, Aadhaar), a link to a person's profile, and a secret (an API key, a token, a password in a link). It shows the file, line and field and only the first two characters of the finding. Invented values that cannot belong to a person pass:

- emails on `example.com`, `example.org`, `example.net` (and their subdomains) and on names ending in `.example`, `.invalid`, `.test` or `.localhost`;
- phone numbers in the ranges kept for fiction: US 555-0100 to 555-0199, UK 07700 900000 to 07700 900999;
- a profile link whose name starts with `example`.

A set with a finding cannot be frozen or copied to LangSmith. Nothing is masked: replace the value with an invented one. The rules, the limits and what to do if real data got in are in Decision 6 of `docs/architecture/evaluation.md`.

## Running a suite

```bash
python -m evals.run --suite retrieval --size offline --fake    # no ChromaDB: checks the wiring only
python -m evals.run --suite retrieval --size offline           # the real search; needs ChromaDB
python -m evals.run --suite retrieval --size smoke --dry-run   # the plan and the trace estimate; runs nothing
```

`evals.run` is one command for every suite that has been added to it (`retrieval`, `resume_parser`, `ats`, `jd_analyzer` and `skill_gap` so far). It runs the cases of the latest version of the set, pauses between model calls, stops when it must, and prints a report by split and tag. A run that stopped early is reported as partial and is never a pass. The single-area runners (`evals.run_retrieval` and the others) stay: use them to tune a setting or to read what came back for a failing case.

Sending a run to LangSmith (`--langsmith`) needs the set to be uploaded first, and unchanged since: the run refuses a case that is not in LangSmith or whose inputs differ from the file. It also needs `--traces-used`, the number of traces earlier eval runs used this month (the LangSmith Usage page). The rules, the costs and the manual check are in Decision 4 of `docs/architecture/evaluation.md`.

## Freezing a version

```bash
python -m evals.freeze --list                          # every set and whether it is frozen
python -m evals.freeze --area retrieval                # freeze the latest retrieval set
python -m evals.freeze --file skills/mapping.v1.jsonl  # a set that is not an area
python -m evals.freeze --check                         # is every frozen set unchanged?
```

Freezing writes a fingerprint of the file to `manifest.json` in this folder. The unit tests then fail if a frozen file is edited or deleted, or if a newer version exists while the older one is not frozen. `manifest.json` is written by the tool only. Do not edit it by hand. Freezing also refuses a set that holds personal data.

## Copying a set to LangSmith

```bash
python -m evals.langsmith_upload --dry-run   # show what would be sent: no network, no key
python -m evals.langsmith_upload             # needs LANGSMITH_API_KEY in backend/.env
```

One LangSmith dataset is made for each area and version, for example `air-mipp-retrieval-v1`. Running it again changes nothing that is already the same, and it never deletes. Before anything is sent it scans every set for personal data and stops with exit 1 if it finds any; `--check` (read-only: is LangSmith still in step with the files?) and `--dry-run` stop the same way.

## Adding a new area

A new area is a new kind of case, such as the resume parser or the ATS score. Do these in order. The tests in `tests/unit/evals/test_datasets_index.py` fail if a step is missed.

1. **The case format.** In `evals/cases.py`, add the input and expected models and a case class with `area: Literal["<area>"]`. Add the class to the `Case` union. Add any new tag to `ALLOWED_TAGS` on purpose.
2. **The registrations.** In the same file, add the area to `DATASETS` (folder, file name) and to `ID_PREFIX` (a new three-letter prefix that no other area uses).
3. **The test helper.** In `tests/unit/evals/_builders.py`, add the same area to `FOLDERS` and a function that builds one case as a dict.
4. **The data.** Create the folder and `<name>.v1.jsonl`, and write cases that follow the rules above, with the `model-draft` source if a model wrote them.
5. **The folder README.** The purpose, the metric, the baseline and a changelog, like the other folders.
6. **The runner.** Either a file `evals/run_<area>.py` that scores the set and writes a result with `--save`, and `--compare` against an earlier one, or, for a set that only the harness runs, a suite in `evals/run.py` (the runner is then `evals.run`). For a suite in the harness, add a function like `retrieval_suite` and a line in `REGISTRY` of `evals/run.py`, and make sure the suite's name is in `SUITES` of `evals/conventions.py`.
7. **This page.** Add a row to "The sets" above.
8. **Check and copy.** Run `python -m evals.cases --area <area>`, then `python -m evals.langsmith_upload --dry-run`.
9. **Freeze it** when a person has checked every case.

## What is not here

- The end-to-end QA (`evals.run_qa`) has no dataset file. Its 36 interviews are built in code from the registries (`evals/qa_matrix.py`).
- The people's ratings of the calibration answers (`calibration/ratings*.csv`) and the voice recordings are not in git.
- The results of runs go to `data/eval/results/`, which is ignored by git.