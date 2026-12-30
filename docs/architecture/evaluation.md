# Evaluating the AI (Phase 10)

**Status:** Phase 10 started 2026-12-30. Task 3 (the dataset tooling) is built (Decision 3). The other tasks are not started.
**Owner:** Dev Lead. **Related:** `docs/architecture/tracing.md` (LangSmith projects and the trace budget), `backend/evals/datasets/README.md` (the list of golden sets), `.claude/skills/eval-golden-set/SKILL.md` (how to build one).

This page records how the platform checks that its AI got better or worse after a change. It grows one decision per task, like `universal-interviews.md`. The numbers are the tracker's task numbers, so Decisions 1, 2 and 6 (the evaluation strategy, the LangSmith conventions, the privacy rules for eval data) are missing until those tasks are built. Everything runs on the **Groq free tier** and local code; no paid service is used.

## Decisions at a glance

| # | Topic | Decision |
|---|---|---|
| 3 | Dataset tooling | **The JSONL files in git stay the only source of truth. A fingerprint file makes "a published version is never edited" something a test checks, an index test keeps the list of sets honest, and a read-only `--check` tells whether LangSmith still matches the files.** Nothing is frozen yet, because five of the six sets are still unchecked model drafts. |

## Decision 3: dataset tooling (Task 3)

**Status:** built 2026-12-30, all 4 steps: the freeze tool, the datasets index and its test, the read-only LangSmith check, and this page. **What is not done:** nothing is frozen, because a person has not yet read the cases of five of the six sets (P10-1). The privacy rule for the cases is still a sentence, not a check (Task 6, P10-4). The tracker asked for "JSONL in git, uploaded to LangSmith datasets; versioned upload script; synthetic or anonymised data only", and the first two were mostly there before Phase 10.

### The problem

By the end of Phase 9 there were six golden sets (calibration, fairness, retrieval, roadmap, voice and skills), a loader that checks every case, and a script that copies five of them to LangSmith. Four things were still only habits:

- **"A published version is never edited"** was written in the guide and in every set's README. Nothing stopped a case from being changed to make a run pass, and a changed label would have moved the baseline without anyone seeing it.
- **The list of sets** lived in five places (`DATASETS`, `ID_PREFIX` and the `Case` union in `cases.py`, the test builders, and the folders on disk). A new area could be added to three of them and be left out of a check without a failing test.
- **Nobody could tell whether LangSmith still matched the files.** The upload only said what it did while it wrote. There was no way to ask without changing anything.
- **There was no single page** that said which sets exist, what each one tells us, and how to add one.

### The choices

| # | Question | Choice | Why |
|---|---|---|---|
| a | Where the cases live | **Unchanged: JSONL in git, `backend/evals/datasets/<folder>/<name>.v<N>.jsonl`.** LangSmith holds a copy made from them and nothing is read back. | A diff of a case is reviewable, and the data is not locked into a tool. |
| b | What "published" means | **A set is published when it is frozen: its fingerprint is in `backend/evals/datasets/manifest.json`.** The fingerprint is a SHA-256 of the file taken after line endings are made `\n`, recorded with the number of cases and the date. The file is written by `python -m evals.freeze` only. | A fingerprint is exact. Taking it after the line endings are normalised gives the same value on Mac, Linux and Windows. |
| c | What the check refuses | **A frozen file that was edited or deleted, a malformed manifest, and an older version that is not frozen while a newer version exists.** The check is part of the unit tests (`tests/unit/evals/test_freeze.py`), so CI fails on it. | The third rule catches a `v2` that was started without freezing `v1`. CI runs `tests/unit/`, so no extra step was needed. |
| d | What freezing refuses | **A set with any case whose `source` is `model-draft`** (the message names up to five of them), a file with a name that is not `<name>.v<N>.jsonl`, an empty file, a line that is not a JSON object with a text `id`, and a file that is already frozen with a different fingerprint. Freezing the same unchanged file twice does nothing. | A model-written label does not count until a person has read it. If a frozen label was wrong, the answer is `v2`, not an edit. |
| e | How the skills set is handled | **It is frozen with `--file skills/mapping.v1.jsonl`,** because it has its own case format and is not an area of `cases.py`. The fingerprint reads each line only as JSON. | One manifest covers all six sets. |
| f | The index | **`backend/evals/datasets/README.md`:** a table of the six sets (file, id prefix, what it tells us, runner), the rules, the commands for checking, freezing and copying, and nine steps for adding a new area. | One page to read before touching a set. |
| g | What keeps the index honest | **`tests/unit/evals/test_datasets_index.py` (40 tests).** It fails when `DATASETS`, `ID_PREFIX`, the `Case` union, the test builders' `FOLDERS`, the folders and files on disk, and the README table disagree: an area missing from one of them, a prefix used twice or one that does not make an id like `abc-001`, a folder with no README, a dataset file with an unregistered name, a README row with a wrong file, id or runner. The skills set is named in the test as the one set that is not an area. | The tests fail on the day a set is added to only some of its places. |
| h | The drift check | **`python -m evals.langsmith_upload --check`.** For each dataset it reads LangSmith and says: not there yet, cases missing, cases that differ from the file, examples that are not in the file, case ids seen twice, or "in step". It exits 1 when it finds any of them. It cannot be combined with `--dry-run`. Without `LANGSMITH_API_KEY` it prints "nothing was checked" and exits 0, like the upload. | The question "does LangSmith still match the files?" can be asked without a risk of changing anything. |
| i | One comparison for both | **The upload and the check use the same function to sort cases into missing, different and the same.** | They cannot disagree about what differs. |
| j | What the check compares | **The inputs, the reference outputs, and the metadata keys the upload writes (case id, area, tags, split, source, added, notes, pair_with).** Keys LangSmith adds itself are ignored. An example added by hand with no case id is ignored. | The same rule as the upload (`differs`). |
| k | Cost | **The check makes no model call and no run, only reads of datasets and examples.** It creates no traces, so it does not use the trace budget in `tracing.md`. | The free plan counts traces. |
| l | The server | **No change.** No endpoint (the total stays 36), no database change, no prompt change. | This is tooling for the developer. |

### What it does not do yet

- **Nothing is frozen** (P10-1). Five sets (169 cases) are `model-draft`, so freezing refuses them. The skills set (156 cases, `hand-written`) could be frozen today; that is a decision for its owner.
- **The privacy rule is still a sentence** (P10-4). The README says "synthetic data only", and nothing checks a case for a real name or an email address. That is Task 6.
- **The skills set is not copied to LangSmith** (P10-5), because the upload copies the five areas of `cases.py`.
- **The check was never run against real LangSmith** (P10-3). It is tested with a fake client that fails the test if anything is written.
- **The check does not look at LangSmith's own split field** (P10-6), only at the `split` in the metadata.

### How it is checked

- **Backend, new tests (181):** `test_freeze.py` (110), `test_datasets_index.py` (40) and 31 new tests in `test_langsmith_upload.py` (74 in the file). The freeze tests also read the real datasets folder, so an edit to a frozen file fails the unit tests.
- **Mutation-checked, by the three steps.** The freeze tool: 58 breaks, all caught after three tests were added for survivors (a folder reached through a link, a folder named like a dataset file, exactly five drafts). The index: 17 breaks of the data (a README row renamed or given a wrong id, file or runner, a duplicate prefix, an extra area, a union that drops an area, a renamed folder, an unregistered folder, a missing folder README, a stray dataset file, a missing runner) and 23 breaks of its own helpers; one survived (a dataset file in an unregistered folder) and a test was added. The check: 34 breaks of the new code, all caught.
- **A bug found by the tests:** a date written without dashes (`20261231`) was accepted as a freeze date, because Python reads it as a date. The manifest now requires `YYYY-MM-DD`.
- **The README was read against the repo.** The phase of each set, the id prefixes, the runner flags and the skill path were checked in the files before the page was written. Two descriptions that were written from memory (the voice set and the roadmap set) were wrong and were replaced by the sentence in each set's own README.
- **Not checked:** a real LangSmith account, and how the README tables look on GitHub.

### Limits

- **A fingerprint proves a file was not edited. It does not prove its labels are right.** Only a person who reads the cases can say that.
- **Anyone can edit `manifest.json`.** The check compares the file with the manifest, so a person who changes both in one commit passes the tests. The protection is the review of that commit.
- **The check says "different", not what is different.** It reports the case ids; the person opens them. With `--verbose` it lists each id.
- **An upload never deletes.** An example that is in LangSmith and not in the file is reported by `--check` and left alone by the upload; it has to be deleted by hand in LangSmith.

### Manual check

For the person who owns the sets. Write the result of every numbered step as a row in a CSV (columns: step, who, result, note), and write any failure down as a new open item.

1. In `backend/`, run `python -m evals.freeze --list`: all six sets are listed with their case counts, and none says "frozen" with a date (until the owner freezes the skills set).
2. In a **copy** of the repository (not the real one), mark every case of one small set as `reviewed-draft` and run `python -m evals.freeze --area <area>`. The manifest gains one entry. Change one character in that file and run `python -m evals.freeze --check`: it fails and names the file. Put the character back: it passes.
3. In the same copy, create `v2` of that set by copying the file, and run `--check`: it passes (`v2` is the newest, so it need not be frozen yet). Remove the entry of `v1` from the manifest: it fails and says `v1` is not frozen while a newer version exists.
4. Set `LANGSMITH_API_KEY` in `backend/.env`. Run `python -m evals.langsmith_upload --dry-run`, then `--area roadmap`, then `--check`. The last one says "in step" for roadmap and "not in LangSmith yet" for the others, and exits 1.
5. Upload the rest, run `--check`: every dataset is "in step" and the exit code is 0.
6. In LangSmith, delete one example of the roadmap dataset by hand, and add one example with no `case_id`. `--check` says one case is missing and ignores the added one. Run the upload to put the deleted case back, then `--check` again.
7. In a copy of the repository, change one expected value of one case. `--check --verbose` says "1 different" and names the case. Do not upload from the copy.
8. In LangSmith, open the dataset's page and confirm that `--check` created nothing (the number of examples did not change).
9. Open `README.md` and `backend/evals/datasets/README.md` on GitHub: the tables render and the link to the new page opens.

### Steps

| Step | What |
|---|---|
| 1 of 4 | `backend/evals/freeze.py`, `datasets/manifest.json` and `test_freeze.py`. **Done 2026-12-30** (1 commit) |
| 2 of 4 | `backend/evals/datasets/README.md` and `test_datasets_index.py`. **Done 2026-12-30** (1 commit) |
| 3 of 4 | `--check` in `langsmith_upload.py` and its tests. **Done 2026-12-30** (1 commit) |
| 4 of 4 | This page, the README row and the open items P10-1 to P10-6. **Done 2026-12-30** |

## Open items

| # | Item | When it matters |
|---|---|---|
| P10-1 | **Nothing is frozen.** The calibration, fairness, retrieval, roadmap and voice sets (169 cases) are `model-draft`, so `freeze` refuses them. A person has to read each case, change its `source` to `reviewed-draft` or `hand-written`, and only then freeze it. The skills set (156 cases, `hand-written`) can be frozen now with `python -m evals.freeze --file skills/mapping.v1.jsonl`; the owner decides when. | Before the first baseline is trusted (Task 19), and before the CI gate (Task 17) |
| P10-2 | **Freezing is a manual step.** Nothing reminds the owner to freeze a set after its first reviewed run. The set's README says a version is published after review, but the date is not written anywhere. | When a baseline file is first added to a set |
| P10-3 | **`--check` and the upload were never run against real LangSmith.** They are tested with a fake client. The first real run (manual check, steps 4 to 8) may find a difference in what the real client returns, for example in the metadata. | The first time a key is set |
| P10-4 | **"Synthetic data only" is a sentence, not a check.** A real email or phone number in a case would pass every test. | Task 6 (eval data privacy rules) |
| P10-5 | **The skills set is not copied to LangSmith,** because it has its own format and the upload copies the five areas of `cases.py`. Whether it should be (so the mapper can be evaluated there) is open. | Task 8 (skill-gap and JD analyzer evals) |
| P10-6 | **The check ignores LangSmith's own split field.** It compares the `split` in the metadata, which the upload writes. A split changed by hand in LangSmith's screen is not noticed. | If splits are ever edited in LangSmith |

## Changelog

| Date | Change |
|---|---|
| 2026-12-30 | First version: Decision 3 (dataset tooling, Task 3, all 4 steps): the freeze tool and manifest, the datasets index and its test, the read-only `--check`, and open items P10-1 to P10-6. Added the page to the README |