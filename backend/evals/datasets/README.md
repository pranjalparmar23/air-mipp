# Golden sets

**This folder holds the hand-checked test cases we run the AI against, to see whether a change made it better or worse.** A prompt edit, a new model or a rebuilt knowledge base is only safe once these numbers have been compared with the last run.

Part of Phase 10, task 3. Related: `backend/evals/cases.py` (the case format and the checks), `backend/evals/freeze.py` (freezing a version), `backend/evals/langsmith_upload.py` (the copy in LangSmith), `.claude/skills/eval-golden-set/SKILL.md` (how to build a set), `docs/architecture/universal-interviews.md`.

## The sets

| Area | File | Case ids | What it tells us | Runner | Added in |
|---|---|---|---|---|---|
| `retrieval` | `knowledge/retrieval.v<N>.jsonl` | `ret-001` | Does search still find the right pages, and nothing when nothing fits? | `evals.run_retrieval` | Phase 7, task 13 |
| `roadmap` | `roadmap/links.v<N>.jsonl` | `rdm-001` | Does the learning plan link only to pages we retrieved, show its sources, and ignore instructions hidden in its input? | `evals.run_roadmap` | Phase 7, task 13 |
| `voice` | `voice/answers.v<N>.jsonl` | `vce-001` | Does a recording still come back as the right words, with its fillers, pauses and pace found, and is a recording of silence still refused? | `evals.run_voice` | Phase 8, task 16 |
| `fairness` | `fairness/pairs.v<N>.jsonl` | `fai-001` | Does the evaluator give the same score to two answers that differ only in the name, the phrasing, or typed against spoken? | `evals.run_fairness` | Phase 9, task 14 |
| `calibration` | `calibration/transcripts.v<N>.jsonl` | `cal-001` | Does the evaluator score like a person? | `evals.run_calibration` | Phase 9, task 16 |
| `skills` | `skills/mapping.v<N>.jsonl` | `skm-001` | Does a skill phrase map to the right skill, and to none when none fits? | `evals.run_skills` | Phase 9, task 2 |

`skills` is not an area of `cases.py`: its cases have their own format and are read by `evals.run_skills`, not by `python -m evals.cases`. It is not uploaded to LangSmith by `evals.langsmith_upload`, which copies the five areas of `cases.py` only. It is frozen with `--file` (see "Freezing a version").

Every folder here also has its own `README.md`: the purpose, the metric, the baseline and a changelog for that set. Read it before changing the set.

## The rules

- **The JSONL files are the source of truth.** One JSON object per line, in `backend/evals/datasets/<folder>/<name>.v<N>.jsonl`. The copy in LangSmith is made from them and is never edited there.
- **A published version is never edited.** A change becomes `v2`, with a line in that set's README. A version is published when a person has checked every case and it is frozen (below). Until then it is a draft and may still change.
- **Every case says where it came from.** `source` is `hand-written` (a person wrote it and checked the expected values), `model-draft` (Claude wrote it, and it does not count until a person has checked it) or `reviewed-draft` (a model draft that a person has since checked line by line). A set with a `model-draft` case cannot be frozen.
- **Each case is in the `dev` or the `test` split.** Tune on `dev`. Look at `test` only to confirm a change. About 20 to 30 percent of a set is `test`.
- **Synthetic data only.** Cases hold invented people, invented companies and text we wrote. No real resume, name, email, phone number, voice recording, or text copied from a website or a book, and no secret. Recordings and the people's ratings stay on the owner's computer and are ignored by git. (Phase 10, task 6 will turn this rule into a check.)
- **Expected values describe what a good answer holds, not exact text.** A retrieval case names keywords and a source, never a chunk id, because chunk ids change when the knowledge base is rebuilt.
- **Never change an expected value just to make a run pass.** If a label was wrong, say why in the changelog of that set.

## Checking a set

From `backend/`:

```bash
python -m evals.cases                       # check every set, and print its size and tags
python -m evals.cases --area retrieval      # one area
python -m evals.cases --require-reviewed    # fail while any case is still a model-draft
```

## Freezing a version

```bash
python -m evals.freeze --list                          # every set and whether it is frozen
python -m evals.freeze --area retrieval                # freeze the latest retrieval set
python -m evals.freeze --file skills/mapping.v1.jsonl  # a set that is not an area
python -m evals.freeze --check                         # is every frozen set unchanged?
```

Freezing writes a fingerprint of the file to `manifest.json` in this folder. The unit tests then fail if a frozen file is edited or deleted, or if a newer version exists while the older one is not frozen. `manifest.json` is written by the tool only. Do not edit it by hand.

## Copying a set to LangSmith

```bash
python -m evals.langsmith_upload --dry-run   # show what would be sent: no network, no key
python -m evals.langsmith_upload             # needs LANGSMITH_API_KEY in backend/.env
```

One LangSmith dataset is made for each area and version, for example `air-mipp-retrieval-v1`. Running it again changes nothing that is already the same, and it never deletes.

## Adding a new area

A new area is a new kind of case, such as the resume parser or the ATS score. Do these in order. The tests in `tests/unit/evals/test_datasets_index.py` fail if a step is missed.

1. **The case format.** In `evals/cases.py`, add the input and expected models and a case class with `area: Literal["<area>"]`. Add the class to the `Case` union. Add any new tag to `ALLOWED_TAGS` on purpose.
2. **The registrations.** In the same file, add the area to `DATASETS` (folder, file name) and to `ID_PREFIX` (a new three-letter prefix that no other area uses).
3. **The test helper.** In `tests/unit/evals/_builders.py`, add the same area to `FOLDERS` and a function that builds one case as a dict.
4. **The data.** Create the folder and `<name>.v1.jsonl`, and write cases that follow the rules above, with the `model-draft` source if a model wrote them.
5. **The folder README.** The purpose, the metric, the baseline and a changelog, like the other folders.
6. **The runner.** A file `evals/run_<area>.py` that scores the set and writes a result with `--save`, and `--compare` against an earlier one.
7. **This page.** Add a row to "The sets" above.
8. **Check and copy.** Run `python -m evals.cases --area <area>`, then `python -m evals.langsmith_upload --dry-run`.
9. **Freeze it** when a person has checked every case.

## What is not here

- The end-to-end QA (`evals.run_qa`) has no dataset file. Its 36 interviews are built in code from the registries (`evals/qa_matrix.py`).
- The people's ratings of the calibration answers (`calibration/ratings*.csv`) and the voice recordings are not in git.
- The results of runs go to `data/eval/results/`, which is ignored by git.