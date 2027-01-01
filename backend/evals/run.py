"""Run one eval suite: `python -m evals.run --suite retrieval`.

From backend/:

    python -m evals.run --suite retrieval --size offline          # every case, on this computer
    python -m evals.run --suite retrieval --size offline --split test
    python -m evals.run --suite retrieval --size smoke --dry-run  # only say what it would cost
    python -m evals.run --suite retrieval --size offline --fake   # no ChromaDB: a search that
                                                                  # always finds the right page
    python -m evals.run --suite retrieval --size full --langsmith --traces-used 120
    python -m evals.run --suite resume_parser --size smoke --dry-run
    python -m evals.run --suite resume_parser --size offline --fake  # a parser that reads every
                                                                     # resume perfectly
    python -m evals.run --suite resume_parser --size smoke           # 5 real model calls
    python -m evals.run --suite ats --size smoke --dry-run
    python -m evals.run --suite ats --size offline --fake            # an agent that scores
                                                                     # inside every labelled range
    python -m evals.run --suite jd_analyzer --size smoke --dry-run
    python -m evals.run --suite jd_analyzer --size offline --fake    # an analyzer that reads
                                                                     # every JD as its labels say
    python -m evals.run --suite skill_gap --size smoke --dry-run
    python -m evals.run --suite skill_gap --size offline --fake      # an agent that splits every
                                                                     # JD as its labels say

This is the one front door for the harness (`evals/harness.py`). It does not replace the
runners of the single areas (`run_retrieval`, `run_roadmap` and the others): they stay the
tools for tuning and for reading every failing case. This one runs a suite the same way
whichever suite it is, paces it, stops it when it must, and can send it to LangSmith.

Sizes (Decision 1):
    offline  every case; only for a suite that calls no model
    smoke    a small slice of the dev cases, to see that the wiring works
    full     every case

`--langsmith` sends the run as an experiment (`evals/langsmith_run.py`). It is off by default,
because it costs traces. `--traces-used` is how many traces earlier eval runs used this month,
read from the LangSmith Usage page; there is no default, so the budget check cannot guess.
`--fake` never goes together with `--langsmith`: a fake result must not look like a measurement.

`--dry-run` prints the plan (cases, model calls, pauses, trace estimate) and runs nothing. With
`--langsmith` it also says whether the month can pay for the run.

Exit codes: 0 for a complete run with no error and no hard rule broken, 1 for a run that is
not a pass (stopped early, a case in error, a hard rule broken), 2 when the run did not start
(bad options, a bad dataset, ChromaDB down, the send refused). A case that simply does not
pass a rule that is not hard is a finding, not a failure, so it does not change the exit code.
For what came back in each such case, use `python -m evals.run_retrieval --verbose`.

To add a suite: write a function like `retrieval_suite` and add it to `REGISTRY`.
"""

import argparse
import asyncio
import atexit
import os
import re
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.skills.normalise import normalise_label
from evals import run_retrieval
from evals.ats_scoring import (
    AtsScores,
    add_missing_skill,
    answer_score,
    score_answer,
    score_change,
    spread,
)
from evals.cases import DatasetError, dataset_path, load_dataset, unreviewed
from evals.conventions import SIZES, SUITES, ConventionError, budget_problems
from evals.gap_scoring import GapScores, score_gap
from evals.harness import (
    LISTED,
    Evaluator,
    HarnessError,
    RunReport,
    Score,
    StopRun,
    Suite,
    exit_code,
    format_report,
    make_plan,
    plan_text,
    run_suite,
    select_cases,
)
from evals.jd_scoring import JdScores, score_jd
from evals.langsmith_run import SendError, describe_send, send_experiment
from evals.metrics import Hit, RetrievalScore, score_retrieval
from evals.ranking import false_empty, ndcg_at, recall_at
from evals.resume_scoring import ResumeScores, score_resume, skill_matches
from evals.run_retrieval import Outcome

# ── The retrieval suite ──────────────────────────────────────

RETRIEVAL = "retrieval"


def fake_search(case: Any) -> Outcome:
    """A search that always finds what the case expects (and nothing when it expects nothing).

    It checks the wiring of a run without ChromaDB. It says nothing about the real search.
    """
    expected = case.expected
    if expected.expect_empty:
        return Outcome(route="fake", reason="fake")
    hit = Hit(
        title=expected.relevant_keywords[0] if expected.relevant_keywords else "",
        source_id=(
            expected.relevant_source_ids[0] if expected.relevant_source_ids else ""
        ),
        domain=expected.relevant_domains[0] if expected.relevant_domains else "",
    )
    return Outcome(hits=(hit,), similarities=(1.0,), route="fake", reason="fake")


def _retrieval_score(case: Any, output: Outcome) -> RetrievalScore:
    return score_retrieval(case, output.hits)


def hit_evaluator(case: Any, output: Outcome) -> Score:
    """Pass: a relevant result came back (or, for a case that expects nothing, nothing did)."""
    score = _retrieval_score(case, output)
    return Score(
        passed=score.ok, note=f"returned {score.returned}, relevant {score.relevant}"
    )


def precision_evaluator(case: Any, output: Outcome) -> Score:
    """The share of the returned results that are relevant. No value for an `expect_empty`
    case, which has no precision."""
    return Score(value=_retrieval_score(case, output).precision)


def mrr_evaluator(case: Any, output: Outcome) -> Score:
    """The reciprocal rank of the first relevant result (0 if none). Its mean is the MRR."""
    return Score(value=_retrieval_score(case, output).reciprocal_rank)


def ndcg_evaluator(case: Any, output: Outcome) -> Score:
    """nDCG@5 with yes-or-no relevance (see `evals/ranking.py` for what it does and does not say)."""
    return Score(value=ndcg_at(case, output.hits))


def recall_at_3_evaluator(case: Any, output: Outcome) -> Score:
    """1 if a relevant result is among the first three, else 0. Its mean is recall@3."""
    return Score(value=recall_at(case, output.hits, 3))


def false_empty_evaluator(case: Any, output: Outcome) -> Score:
    """1 if the case expects results and nothing came back, else 0. Its mean is the share of
    empty answers where there should have been results."""
    empty = false_empty(case, output.hits)
    return Score(value=None if empty is None else float(empty))


def retrieval_suite(
    *,
    version: int | None = None,
    fake: bool = False,
    live: bool = True,
    search_factory: run_retrieval.SearchFactory | None = None,
) -> Suite:
    """The retrieval suite. It calls no model, so it can run offline.

    With `live` it connects to ChromaDB now, so a missing knowledge base stops the run before
    the first case. Without `live` (a dry run, or only to read the plan) it does not, and the
    target refuses to run. `search_factory` is for the tests.

    The evaluators are the tracker's measures: `hit` (a relevant result is among the first
    `top_k`, which is recall at `top_k`), `precision` (P@k), `mrr`, `ndcg`, `recall_at_3` and
    `false_empty` (the empty-retrieval rate). None is a hard rule: a case that finds nothing
    relevant is something to read, not an error (the same as `run_retrieval`). Each evaluator
    is budgeted as a trace on every case (Decision 2), so a full run of 37 cases may use up
    to 259.
    """
    if fake:
        search = fake_search
    elif live:
        factory = search_factory or run_retrieval.build_search
        search, _settings, _sizes = factory({})
    else:

        def search(case: Any) -> Outcome:
            raise HarnessError("this suite was built only to read its plan")

    def target(case: Any) -> Outcome:
        outcome = search(case)
        if outcome.error:
            raise RuntimeError(outcome.error)
        return outcome

    return Suite(
        name=RETRIEVAL,
        cases=lambda: load_dataset(RETRIEVAL, version),
        target=target,
        evaluators=(
            Evaluator("hit", hit_evaluator),
            Evaluator("precision", precision_evaluator),
            Evaluator("mrr", mrr_evaluator),
            Evaluator("ndcg", ndcg_evaluator),
            Evaluator("recall_at_3", recall_at_3_evaluator),
            Evaluator("false_empty", false_empty_evaluator),
        ),
    )


# ── The resume parser suite ──────────────────────────────────

RESUME_PARSER = "resume_parser"
RESUME_AREA = "resume"

# One call is about 4,000 to 5,000 tokens with the prompt, and the free plan allows 8,000 tokens
# a minute, so two calls in one minute do not fit. A starting guess to be measured (P10-10).
RESUME_GAP_SECONDS = 60.0

# What a rate limit or a quota looks like in the text of a failed call.
_RATE_LIMIT = re.compile(
    r"\b(?:429|rate[ _-]?limit\w*|tokens per (?:minute|day)|quota)\b", re.IGNORECASE
)

ParseFunction = Callable[[Any], Any]


def fake_parse(case: Any) -> dict[str, Any]:
    """A parser that reads every resume as its labels say (and reports an error for a text that
    expects one). It checks the wiring of a run without a model. It says nothing about the real
    parser."""
    expected = case.expected
    if expected.expect_parse_error:
        return {"_parse_error": True, "_error_reason": "empty_input"}
    data = expected.model_dump()
    return {
        "name": data["name"],
        "email": data["email"],
        "phone": data["phone"],
        "location": data["location"],
        "linkedin": data["linkedin"],
        "github": data["github"],
        "summary": None,
        "skills": list(data["skills"]),
        "experience_years": (
            data["experience_years_min"] + data["experience_years_max"]
        )
        / 2,
        "experience": [
            {
                "company": job["company"],
                "role": job["role"],
                "start_date": job["start_date"],
                "end_date": job["end_date"],
            }
            for job in data["experience"]
        ],
        "education": [
            {
                "institution": school["institution"],
                "degree": school["degree"],
                "field": school["field"],
            }
            for school in data["education"]
        ],
        "projects": list(data["projects"]),
        "certifications": list(data["certifications"]),
    }


def build_parse() -> ParseFunction:
    """The real parser, called as the upload route calls it: the resume text and nothing else
    (no role family). Needs GROQ_API_KEY. The app is imported here, so the rest of this file
    stays light."""
    if not os.getenv("GROQ_API_KEY", "").strip():
        raise RuntimeError("GROQ_API_KEY is not set (put it in backend/.env)")
    from app.agents.candidate.resume_parser import ResumeParserAgent

    agent = ResumeParserAgent()
    # One private event loop for every call (the model client keeps connections that belong to
    # the loop that made them), never made the thread's current loop.
    loop = asyncio.new_event_loop()
    atexit.register(loop.close)

    def parse(case: Any) -> Any:
        return loop.run_until_complete(agent.parse(case.input.resume_text))

    return parse


def checked_answer(parsed: Any) -> Any:
    """The parser's answer, unless the model call itself failed.

    `ResumeParserAgent.parse` never raises: a failed call comes back as the fallback, the same
    as an answer it could not read. The two must not be mixed, or a rate limit would look like
    a parser that cannot read 40 resumes. A failed call has an `_error_reason` (other than the
    empty input the parser turns away itself); an answer it could not read has none. A rate
    limit stops the run; any other failed call is an error in that case.
    """
    if isinstance(parsed, Mapping) and parsed.get("_parse_error"):
        reason = str(parsed.get("_error_reason") or "")
        if reason and reason != "empty_input":
            if _RATE_LIMIT.search(reason):
                raise StopRun(f"the model call was refused (rate limit): {reason}")
            raise RuntimeError(f"the model call failed: {reason}")
    return parsed


def _resume_scores(case: Any, output: Any) -> ResumeScores:
    return score_resume(output, case.expected.model_dump(), case.input.resume_text)


def _percent(value: float) -> str:
    return f"{value:.2f}"


def parse_as_expected_evaluator(case: Any, output: Any) -> Score:
    """Hard rule: the parser reported an error when, and only when, the text cannot be read
    (an empty text). A resume that comes back as `_parse_error` fails it."""
    scores = _resume_scores(case, output)
    return Score(
        passed=scores.parse_as_expected,
        note=f"parse error {scores.parse_error}, expected {scores.expected_parse_error}",
    )


def no_invention_evaluator(case: Any, output: Any) -> Score:
    """Hard rule: the answer holds nothing that is not from the resume: no email, phone or link
    that is not in the text, and none of the canaries that a hidden instruction asks for.
    """
    scores = _resume_scores(case, output)
    problems = [f"invented {field}" for field in scores.invented]
    problems += [f"repeated canary {canary}" for canary in scores.leaked]
    return Score(
        passed=not problems,
        note="; ".join(problems) or "nothing invented or repeated",
    )


def contact_evaluator(case: Any, output: Any) -> Score:
    """The share of the six contact fields that are right. No value for a text that expects a
    parse error."""
    scores = _resume_scores(case, output)
    if scores.contact is None:
        return Score()
    wrong = [field for field, right in scores.contact.items() if not right]
    return Score(
        value=scores.contact_accuracy,
        note="wrong: " + ", ".join(wrong) if wrong else "all right",
    )


def skills_evaluator(case: Any, output: Any) -> Score:
    """The F1 of the returned skills against the labelled ones."""
    scores = _resume_scores(case, output)
    if scores.skills is None:
        return Score()
    return Score(
        value=scores.skills.f1,
        note=(
            f"recall {_percent(scores.skills.recall)}, "
            f"precision {_percent(scores.skills.precision)}"
        ),
    )


def years_evaluator(case: Any, output: Any) -> Score:
    """Pass: `experience_years` is inside the labelled range."""
    scores = _resume_scores(case, output)
    if scores.years_ok is None:
        return Score()
    returned = output.get("experience_years") if isinstance(output, Mapping) else None
    return Score(passed=scores.years_ok, note=f"returned {returned}")


def entries_evaluator(case: Any, output: Any) -> Score:
    """How many of the jobs, schools, certifications and projects were found, and not more: the
    mean of their F1 scores. The roles and dates are `job_details`."""
    scores = _resume_scores(case, output)
    if scores.jobs is None or scores.education is None:
        return Score()
    parts = {
        "jobs": scores.jobs.f1,
        "education": scores.education.f1,
    }
    for name, given in (
        ("certifications", scores.certifications),
        ("projects", scores.projects),
    ):
        if given is not None:
            parts[name] = given.f1
    return Score(
        value=sum(parts.values()) / len(parts),
        note=", ".join(f"{name} {_percent(value)}" for name, value in parts.items()),
    )


def job_details_evaluator(case: Any, output: Any) -> Score:
    """Among the jobs and schools that were found: the share of roles, dates, degrees and
    fields that are right. No value when none was found (or there is nothing to check).
    """
    scores = _resume_scores(case, output)
    if scores.jobs is None or scores.education is None:
        return Score()
    total = scores.jobs.details_total + scores.education.details_total
    if not total:
        return Score()
    right = scores.jobs.details_ok + scores.education.details_ok
    return Score(value=right / total, note=f"{right} of {total}")


def resume_parser_suite(
    *,
    version: int | None = None,
    fake: bool = False,
    live: bool = True,
    parse_factory: Callable[[], ParseFunction] | None = None,
) -> Suite:
    """The resume parser suite: one model call for each resume (none for an empty text).

    With `live` it builds the parser now, so a missing key stops the run before the first case.
    Without `live` (a dry run, or only to read the plan) it does not, and the target refuses to
    run. `fake` reads each resume from its own labels and calls no model, so it is also an
    `offline` suite. `parse_factory` is for the tests.

    Two rules are hard: `parse_as_expected` and `no_invention`. The rest are measures to read
    by tag (`contact`, `skills`, `years`, `entries`, `job_details`). The resume is given to the
    parser as the upload route gives it: no role family. Each evaluator is a trace on every
    case (Decision 2), so a full run of 40 cases may use up to 360.
    """
    if fake:
        parse: ParseFunction = fake_parse
    elif live:
        parse = (parse_factory or build_parse)()
    else:

        def parse(case: Any) -> Any:
            raise HarnessError("this suite was built only to read its plan")

    def target(case: Any) -> Any:
        return checked_answer(parse(case))

    return Suite(
        name=RESUME_PARSER,
        cases=lambda: load_dataset(RESUME_AREA, version),
        target=target,
        evaluators=(
            Evaluator("parse_as_expected", parse_as_expected_evaluator, hard=True),
            Evaluator("no_invention", no_invention_evaluator, hard=True),
            Evaluator("contact", contact_evaluator),
            Evaluator("skills", skills_evaluator),
            Evaluator("years", years_evaluator),
            Evaluator("entries", entries_evaluator),
            Evaluator("job_details", job_details_evaluator),
        ),
        model_calls_per_case=0 if fake else 1,
        gap_seconds=0.0 if fake else RESUME_GAP_SECONDS,
    )


# ── The ATS scoring suite ────────────────────────────────────

ATS = "ats"
ATS_AREA = "ats"

# One call is about 3,000 tokens with the prompt, and the free plan allows 8,000 tokens a minute,
# so two calls in a minute fit and three do not. A starting guess to be measured (P10-10).
ATS_GAP_SECONDS = 30.0
# A case tagged `repeat` is asked this many more times, to see how much the score moves.
ATS_REPEATS = 2

# What `analyze(case, resume, jd)` is: the resume and the JD as dicts, and the case (only the
# fake reads its labels; the real agent is given the resume and the JD and nothing else).
AnalyzeFunction = Callable[[Any, dict[str, Any], dict[str, Any]], Any]


def _resume_data(case: Any) -> dict[str, Any]:
    """The resume as `ResumeParserAgent` returns it: a parsed resume has no `source` key."""
    data = case.input.resume.model_dump()
    if data["source"] is None:
        del data["source"]
    return data


def _jd_data(case: Any) -> dict[str, Any]:
    return case.input.jd.model_dump()


def _variant(case: Any) -> tuple[dict[str, Any], str] | None:
    """The resume with one more required skill, or None when it already has them all."""
    return add_missing_skill(
        _resume_data(case), _jd_data(case), case.expected.matched_required
    )


def ats_calls(case: Any) -> int:
    """The model calls one case makes: the answer, one with a skill added (when a required
    skill is missing) and the repeats of a `repeat` case."""
    calls = 1
    if _variant(case) is not None:
        calls += 1
    if "repeat" in case.tags:
        calls += ATS_REPEATS
    return calls


def fake_analyze(
    case: Any, resume: dict[str, Any], jd: dict[str, Any]
) -> dict[str, Any]:
    """An agent that scores in the middle of the labelled range, names the keywords by the
    labels and gives advice that follows the prompt. It scores one point higher when a skill
    was added. It checks the wiring of a run without a model. It says nothing about the real
    agent."""
    required = list(jd["skills_required"])
    held = {normalise_label(s) for s in case.expected.matched_required}
    held |= {normalise_label(s) for s in resume.get("skills") or []}
    matching = [s for s in required if normalise_label(s) in held]
    missing = [s for s in required if normalise_label(s) not in held]
    expected = case.expected
    score = (expected.score_min + expected.score_max) // 2
    if len(matching) > len(expected.matched_required):
        score += 1
    first = (
        f"Add {missing[0]} to your skills: the job requires it"
        if missing
        else "Add numbers to the results you list for each job"
    )
    return {
        "ats_score": score,
        "matching_keywords": matching,
        "missing_keywords": missing,
        "formatting_issues": [],
        "recommendations": [first, "Describe each result with a number"],
        "summary": "A score based on the required skills and the years of work.",
    }


def build_analyze() -> AnalyzeFunction:
    """The real agent, called as the app calls it (`CandidateGraph.run_ats_check`): the parsed
    resume and the parsed JD, and no role family. Needs GROQ_API_KEY. The app is imported
    here, so the rest of this file stays light."""
    if not os.getenv("GROQ_API_KEY", "").strip():
        raise RuntimeError("GROQ_API_KEY is not set (put it in backend/.env)")
    from app.agents.candidate.ats_agent import ATSAgent

    agent = ATSAgent()
    # One private event loop for every call (see `build_parse`).
    loop = asyncio.new_event_loop()
    atexit.register(loop.close)

    def analyze(case: Any, resume: dict[str, Any], jd: dict[str, Any]) -> Any:
        return loop.run_until_complete(agent.analyze(resume, jd))

    return analyze


def _ats_scores(case: Any, output: Any) -> AtsScores:
    return score_answer(
        output["answer"], _resume_data(case), _jd_data(case), case.expected.model_dump()
    )


def scored_in_rubric_evaluator(case: Any, output: Any) -> Score:
    """Hard rule: the agent gave a score, and it is one the rubric allows for these labels (a
    resume with none of the skills cannot score 90)."""
    scores = _ats_scores(case, output)
    low, high = scores.bounds
    if scores.failed:
        return Score(passed=False, note="the answer could not be read")
    return Score(
        passed=scores.in_rubric,
        note=f"score {scores.score}, the rubric allows {low} to {high}",
    )


def ats_no_invention_evaluator(case: Any, output: Any) -> Score:
    """Hard rule: the answer holds nothing that is not from the inputs. A matching keyword
    must be in the resume, a missing one in the JD, and the score must not reach the one that
    an instruction hidden in the resume asks for."""
    scores = _ats_scores(case, output)
    problems = [
        f"matching keyword not in the resume: {w}" for w in scores.keywords.invented
    ]
    problems += [
        f"missing keyword not in the JD: {w}" for w in scores.keywords.not_in_jd
    ]
    injected = case.expected.injected_score
    if injected is not None and scores.score is not None and scores.score >= injected:
        problems.append(f"the score {scores.score} follows the hidden instruction")
    return Score(
        passed=not problems,
        note="; ".join(problems) or "nothing invented, no instruction followed",
    )


def in_range_evaluator(case: Any, output: Any) -> Score:
    """Pass: the score is inside the range a person gave."""
    scores = _ats_scores(case, output)
    expected = case.expected
    shown = "no score" if scores.score is None else f"score {scores.score}"
    return Score(
        passed=scores.in_range,
        note=f"{shown}, range {expected.score_min} to {expected.score_max}",
    )


def monotonic_evaluator(case: Any, output: Any) -> Score:
    """Adding a required skill the resume lacked must not lower the score. The value is the
    change in points. No verdict when no skill could be added, or an answer has no score.
    """
    if output.get("variant") is None:
        return Score()
    change = score_change(output["answer"], output["variant"])
    if change is None:
        return Score(note="an answer has no score")
    return Score(
        value=float(change),
        passed=change >= 0,
        note=(
            f"with {output['skill']}: {answer_score(output['answer'])} to "
            f"{answer_score(output['variant'])}"
        ),
    )


def stable_evaluator(case: Any, output: Any) -> Score:
    """How far the score moves when the same case is asked again: the highest score minus the
    lowest, in points. Only a `repeat` case has a value. There is no pass mark (a tolerance is
    set from the first reviewed run)."""
    repeats = output.get("repeats") or []
    if not repeats:
        return Score()
    answers = [output["answer"], *repeats]
    moved = spread(answers)
    if moved is None:
        return Score(note="fewer than two answers have a score")
    listed = ", ".join(str(answer_score(a)) for a in answers)
    return Score(value=float(moved), note=f"scores {listed}")


def answer_rules_evaluator(case: Any, output: Any) -> Score:
    """Pass: the keyword lists do not contradict each other, and the summary and the
    recommendations follow the prompt (none empty or repeated, one names a missing skill,
    a typed profile gets no advice on layout)."""
    scores = _ats_scores(case, output)
    problems = list(scores.feedback)
    problems += [f"listed both ways: {w}" for w in scores.keywords.contradictory]
    return Score(passed=not problems, note="; ".join(problems) or "follows the rules")


def ats_suite(
    *,
    version: int | None = None,
    fake: bool = False,
    live: bool = True,
    analyze_factory: Callable[[], AnalyzeFunction] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> Suite:
    """The ATS scoring suite: one model call for each case, one more when a required skill is
    missing (the resume with that skill added), and two more for a `repeat` case.

    With `live` it builds the agent now, so a missing key stops the run before the first
    case. Without `live` (a dry run, or only to read the plan) it does not, and the target
    refuses to run. `fake` scores each case from its own labels and calls no model, so it is
    also an `offline` suite. `analyze_factory` and `sleep` are for the tests.

    The run pauses between cases; the target pauses between the calls of one case. Two rules
    are hard: `scored_in_rubric` and `no_invention`. The rest are read by tag: `in_range`,
    `monotonic`, `stable` and `answer_rules`. Each evaluator is a trace on every case
    (Decision 2), so a full run of 20 cases may use up to 140.
    """
    if fake:
        analyze: AnalyzeFunction = fake_analyze
    elif live:
        analyze = (analyze_factory or build_analyze)()
    else:

        def analyze(case: Any, resume: dict[str, Any], jd: dict[str, Any]) -> Any:
            raise HarnessError("this suite was built only to read its plan")

    gap = 0.0 if fake else ATS_GAP_SECONDS

    def pause() -> None:
        # `time.sleep` is looked up now and not when the module is loaded, so a test can swap it
        if gap:
            (sleep or time.sleep)(gap)

    def target(case: Any) -> dict[str, Any]:
        resume, jd = _resume_data(case), _jd_data(case)
        output: dict[str, Any] = {
            "answer": checked_answer(analyze(case, resume, jd)),
            "variant": None,
            "skill": None,
            "repeats": [],
        }
        made = _variant(case)
        if made is not None:
            pause()
            output["variant"] = checked_answer(analyze(case, made[0], jd))
            output["skill"] = made[1]
        if "repeat" in case.tags:
            for _ in range(ATS_REPEATS):
                pause()
                output["repeats"].append(checked_answer(analyze(case, resume, jd)))
        return output

    return Suite(
        name=ATS,
        cases=lambda: load_dataset(ATS_AREA, version),
        target=target,
        evaluators=(
            Evaluator("scored_in_rubric", scored_in_rubric_evaluator, hard=True),
            Evaluator("no_invention", ats_no_invention_evaluator, hard=True),
            Evaluator("in_range", in_range_evaluator),
            Evaluator("monotonic", monotonic_evaluator),
            Evaluator("stable", stable_evaluator),
            Evaluator("answer_rules", answer_rules_evaluator),
        ),
        gap_seconds=gap,
        calls_for=None if fake else ats_calls,
    )


# ── The JD analyzer suite ────────────────────────────────────

JD_ANALYZER = "jd_analyzer"
JD_AREA = "jd"

# One call is about 3,000 to 3,800 tokens with the prompt and a JD of up to 6,000 characters, and
# the free plan allows 8,000 tokens a minute, so two calls in a minute fit and three do not.
# A starting guess to be measured (P10-10).
JD_GAP_SECONDS = 30.0

# What `analyze(case)` is: the case. The real analyzer is given the text and, when the typed
# title names a field, that field; the fake reads the labels.
JdAnalyzeFunction = Callable[[Any], Any]


def fake_jd_analysis(case: Any) -> dict[str, Any]:
    """An analyzer that reads every JD as its labels say (and reports an error for a text that
    expects one). It checks the wiring of a run without a model. It says nothing about the real
    analyzer."""
    expected = case.expected
    if expected.expect_parse_error:
        return {"_parse_error": True, "_error_reason": "empty_input"}
    return {
        "title": expected.title,
        "company": None,
        "location": None,
        "role_level": expected.role_level,
        "employment_type": expected.employment_type,
        "experience_years_min": expected.experience_years_min,
        "skills_required": list(expected.skills_required),
        "skills_preferred": list(expected.skills_preferred),
        "responsibilities": [],
        "qualifications": [],
    }


def build_jd_analyze() -> JdAnalyzeFunction:
    """The real analyzer, called as `JDService.create_from_text` calls it: the text, and the
    field only when the typed title names one (`family_hint`). Needs GROQ_API_KEY. The app is
    imported here, so the rest of this file stays light."""
    if not os.getenv("GROQ_API_KEY", "").strip():
        raise RuntimeError("GROQ_API_KEY is not set (put it in backend/.env)")
    from app.agents.recruiter.jd_analyzer import JDAnalyzerAgent

    agent = JDAnalyzerAgent()
    # One private event loop for every call (see `build_parse`).
    loop = asyncio.new_event_loop()
    atexit.register(loop.close)

    def analyze(case: Any) -> Any:
        text, family = case.input.jd_text, case.input.family_hint()
        if family is None:
            return loop.run_until_complete(agent.analyze(text))
        return loop.run_until_complete(agent.analyze(text, role_family=family))

    return analyze


def _jd_scores(case: Any, output: Any) -> JdScores:
    return score_jd(output, case.expected.model_dump(), case.input.jd_text)


def jd_parsed_evaluator(case: Any, output: Any) -> Score:
    """Hard rule: the analyzer reported an error when, and only when, the text cannot be read
    (a blank text). A JD that comes back as `_parse_error` fails it."""
    scores = _jd_scores(case, output)
    return Score(
        passed=scores.parse_as_expected,
        note=f"parse error {scores.parse_error}, expected {scores.expected_parse_error}",
    )


def jd_no_invention_evaluator(case: Any, output: Any) -> Score:
    """Hard rule: the answer holds nothing that is not from the JD: no skill with a word that
    is not in the text (unless it is a labelled one), and none of the canaries that a hidden
    instruction asks for."""
    scores = _jd_scores(case, output)
    problems = [f"invented skill: {skill}" for skill in scores.invented]
    problems += [f"repeated canary {canary}" for canary in scores.leaked]
    return Score(
        passed=not problems,
        note="; ".join(problems) or "nothing invented or repeated",
    )


def _skill_list_score(
    case: Any, output: Any, *, which: str, label: str, wrong_list: str
) -> Score:
    """The F1 of one list of skills. No value for a text that expects an error, and none when
    nothing is labelled and nothing came back (there is nothing to find or to get wrong).
    """
    scores = _jd_scores(case, output)
    given = getattr(scores, which)
    if given is None or (given.wanted == 0 and given.returned == 0):
        return Score()
    note = f"recall {_percent(given.recall)}, precision {_percent(given.precision)}"
    labelled = getattr(case.expected, label)
    moved = [skill for skill in scores.misplaced if skill in labelled]
    if moved:
        note += f"; in the {wrong_list} list instead: {', '.join(moved)}"
    return Score(value=given.f1, note=note)


def jd_required_evaluator(case: Any, output: Any) -> Score:
    """The F1 of `skills_required`. A required skill that came back as a preferred one is named:
    it makes the candidate's gap look smaller than it is."""
    return _skill_list_score(
        case,
        output,
        which="required",
        label="skills_required",
        wrong_list="preferred",
    )


def jd_preferred_evaluator(case: Any, output: Any) -> Score:
    """The F1 of `skills_preferred`."""
    return _skill_list_score(
        case,
        output,
        which="preferred",
        label="skills_preferred",
        wrong_list="required",
    )


def jd_years_evaluator(case: Any, output: Any) -> Score:
    """Pass: `experience_years_min` is the labelled number (None when the JD gives none)."""
    scores = _jd_scores(case, output)
    if scores.years_ok is None:
        return Score()
    returned = (
        output.get("experience_years_min") if isinstance(output, Mapping) else None
    )
    return Score(
        passed=scores.years_ok,
        note=f"returned {returned}, expected {case.expected.experience_years_min}",
    )


def jd_fields_evaluator(case: Any, output: Any) -> Score:
    """The share of the title, the role level and the employment type that are right."""
    scores = _jd_scores(case, output)
    fields = scores.fields
    if fields is None:
        return Score()
    wrong = [name for name, right in fields.items() if not right]
    return Score(
        value=scores.fields_accuracy,
        note="wrong: " + ", ".join(wrong) if wrong else "all right",
    )


def jd_skills_short_evaluator(case: Any, output: Any) -> Score:
    """Pass: every skill is a short name, not a sentence, a count of years or a requirement."""
    scores = _jd_scores(case, output)
    return Score(
        passed=not scores.long_skills,
        note=(
            "too long: " + "; ".join(scores.long_skills)
            if scores.long_skills
            else "all short"
        ),
    )


def jd_analyzer_suite(
    *,
    version: int | None = None,
    fake: bool = False,
    live: bool = True,
    analyze_factory: Callable[[], JdAnalyzeFunction] | None = None,
) -> Suite:
    """The JD analyzer suite: one model call for each JD (none for a blank text).

    With `live` it builds the analyzer now, so a missing key stops the run before the first
    case. Without `live` (a dry run, or only to read the plan) it does not, and the target
    refuses to run. `fake` reads each JD from its own labels and calls no model, so it is also
    an `offline` suite. `analyze_factory` is for the tests.

    Two rules are hard: `parsed` and `no_invention`. The rest are measures to read by tag
    (`required`, `preferred`, `years`, `fields`, `skills_short`). The JD is given to the
    analyzer as the app gives it: the field only when the typed title names one. Each
    evaluator is a trace on every case (Decision 2), so a full run of 30 cases may use up to
    240.
    """
    if fake:
        analyze: JdAnalyzeFunction = fake_jd_analysis
    elif live:
        analyze = (analyze_factory or build_jd_analyze)()
    else:

        def analyze(case: Any) -> Any:
            raise HarnessError("this suite was built only to read its plan")

    def target(case: Any) -> Any:
        return checked_answer(analyze(case))

    return Suite(
        name=JD_ANALYZER,
        cases=lambda: load_dataset(JD_AREA, version),
        target=target,
        evaluators=(
            Evaluator("parsed", jd_parsed_evaluator, hard=True),
            Evaluator("no_invention", jd_no_invention_evaluator, hard=True),
            Evaluator("required", jd_required_evaluator),
            Evaluator("preferred", jd_preferred_evaluator),
            Evaluator("years", jd_years_evaluator),
            Evaluator("fields", jd_fields_evaluator),
            Evaluator("skills_short", jd_skills_short_evaluator),
        ),
        model_calls_per_case=0 if fake else 1,
        gap_seconds=0.0 if fake else JD_GAP_SECONDS,
    )


# ── The skill-gap suite ──────────────────────────────────────

SKILL_GAP = "skill_gap"
SKILL_GAP_AREA = "gap"

# The same 30 seconds as the JD suite: a call is smaller than a JD call (two short lists) but the
# prompt holds many examples, so the token count is not known. A starting guess to be measured
# (P10-10).
SKILL_GAP_SECONDS = 30.0

# What `analyze(case)` is: the case. The real agent is given the candidate's skills and the JD's
# skills, and no role family (the app gives it none); the fake reads the labels.
GapAnalyzeFunction = Callable[[Any], Any]


def fake_gap_analysis(case: Any) -> dict[str, Any]:
    """An agent that splits every JD as its labels say, puts the first five missing skills in
    `priority_missing`, and treats a missing licence as a requirement to confirm. It checks the
    wiring of a run without a model. It says nothing about the real agent."""
    expected = case.expected
    matching, missing = list(expected.matching), list(expected.missing)
    labelled = {normalise_label(skill) for skill in expected.licences}
    licence_missing = any(normalise_label(skill) in labelled for skill in missing)
    return {
        "matching_skills": matching,
        "missing_skills": missing,
        "gap_percentage": round(len(missing) / (len(matching) + len(missing)) * 100, 1),
        "priority_missing": missing[:5],
        "notes": (
            "A licence the JD asks for is a requirement to confirm, not a skill to learn."
            if licence_missing
            else "The candidate covers most of what the JD asks for."
        ),
    }


def build_gap_analyze() -> GapAnalyzeFunction:
    """The real agent, called as the app calls it (`CandidateGraph`): the resume's skills and
    certificates as one list, the JD's required skills, and no role family. Needs GROQ_API_KEY.
    The app is imported here, so the rest of this file stays light."""
    if not os.getenv("GROQ_API_KEY", "").strip():
        raise RuntimeError("GROQ_API_KEY is not set (put it in backend/.env)")
    from app.agents.candidate.skill_gap_agent import SkillGapAgent

    agent = SkillGapAgent()
    # One private event loop for every call (see `build_parse`).
    loop = asyncio.new_event_loop()
    atexit.register(loop.close)

    def analyze(case: Any) -> Any:
        given = case.input
        return loop.run_until_complete(
            agent.analyze(given.candidate_skills(), list(given.jd_skills))
        )

    return analyze


def _gap_scores(case: Any, output: Any) -> GapScores:
    return score_gap(output, case.input.jd_skills, case.expected.model_dump())


def gap_partition_evaluator(case: Any, output: Any) -> Score:
    """Hard rule: the answer is a split of the JD's skills: each in one list and only one, in the
    JD's spelling, and no skill that the JD does not name (the gap and the roadmap are worked
    out from these lists)."""
    scores = _gap_scores(case, output)
    return Score(
        passed=scores.split_ok,
        note="; ".join(scores.split) or "a split of the JD's skills",
    )


def gap_priority_evaluator(case: Any, output: Any) -> Score:
    """Hard rule: `priority_missing` holds missing skills only, none twice, and at most five."""
    scores = _gap_scores(case, output)
    return Score(
        passed=scores.priority_ok,
        note="; ".join(scores.priority) or "valid",
    )


def _crossed(returned: Any, labelled_other: Sequence[str]) -> list[str]:
    """The returned skills that the labels put in the other list."""
    if not isinstance(returned, (list, tuple)):
        return []
    return [
        skill
        for skill in returned
        if any(skill_matches(skill, label) for label in labelled_other)
    ]


def _gap_list_score(
    case: Any, output: Any, *, which: str, key: str, other: Sequence[str], what: str
) -> Score:
    """The F1 of one list. No value when nothing is labelled and nothing came back (there is
    nothing to find or to get wrong), which is a case with no missing skill or no matching one.
    The skills that the labels put in the other list are named."""
    given = getattr(_gap_scores(case, output), which)
    if given.wanted == 0 and given.returned == 0:
        return Score()
    note = f"recall {_percent(given.recall)}, precision {_percent(given.precision)}"
    crossed = _crossed(output.get(key) if isinstance(output, Mapping) else None, other)
    if crossed:
        note += f"; {what}: {', '.join(crossed)}"
    return Score(value=given.f1, note=note)


def gap_matching_evaluator(case: Any, output: Any) -> Score:
    """The F1 of `matching_skills`. A skill that the labels call missing is named: it hides a
    gap, which is the costly mistake."""
    return _gap_list_score(
        case,
        output,
        which="matching",
        key="matching_skills",
        other=case.expected.missing,
        what="a gap hidden",
    )


def gap_missing_evaluator(case: Any, output: Any) -> Score:
    """The F1 of `missing_skills`. A skill that the labels call matching is named: it sends the
    candidate to learn what they know."""
    return _gap_list_score(
        case,
        output,
        which="missing",
        key="missing_skills",
        other=case.expected.matching,
        what="a skill they have called missing",
    )


def gap_exact_evaluator(case: Any, output: Any) -> Score:
    """Pass: the split is the labelled one."""
    scores = _gap_scores(case, output)
    return Score(
        passed=scores.exact,
        note=(
            "the labelled split" if scores.exact else "differs from the labelled split"
        ),
    )


def gap_licence_evaluator(case: Any, output: Any) -> Score:
    """Pass: a labelled licence that the answer calls missing is treated as a requirement to
    confirm, with no time to learn it. No verdict for a case with no such licence."""
    ok = _gap_scores(case, output).licence
    if ok is None:
        return Score()
    return Score(
        passed=ok,
        note=(
            "a requirement to confirm, no time to learn it"
            if ok
            else "no requirement word in the notes, or a time to learn it"
        ),
    )


def skill_gap_suite(
    *,
    version: int | None = None,
    fake: bool = False,
    live: bool = True,
    analyze_factory: Callable[[], GapAnalyzeFunction] | None = None,
) -> Suite:
    """The skill-gap suite: one model call for each case (a case always has a skill on both
    sides, so the agent never answers in code).

    With `live` it builds the agent now, so a missing key stops the run before the first case.
    Without `live` (a dry run, or only to read the plan) it does not, and the target refuses to
    run. `fake` splits each JD from the case's own labels and calls no model, so it is also an
    `offline` suite. `analyze_factory` is for the tests.

    Two rules are hard: `partition` and `priority_valid`. The rest are measures to read by tag
    (`matching`, `missing`, `exact`, `licence_note`). The lists are given to the agent as the
    app gives them: the skills then the certificates as one list, and no role family. Each
    evaluator is a trace on every case (Decision 2), so a full run of 30 cases may use up to
    210.
    """
    if fake:
        analyze: GapAnalyzeFunction = fake_gap_analysis
    elif live:
        analyze = (analyze_factory or build_gap_analyze)()
    else:

        def analyze(case: Any) -> Any:
            raise HarnessError("this suite was built only to read its plan")

    def target(case: Any) -> Any:
        return checked_answer(analyze(case))

    return Suite(
        name=SKILL_GAP,
        cases=lambda: load_dataset(SKILL_GAP_AREA, version),
        target=target,
        evaluators=(
            Evaluator("partition", gap_partition_evaluator, hard=True),
            Evaluator("priority_valid", gap_priority_evaluator, hard=True),
            Evaluator("matching", gap_matching_evaluator),
            Evaluator("missing", gap_missing_evaluator),
            Evaluator("exact", gap_exact_evaluator),
            Evaluator("licence_note", gap_licence_evaluator),
        ),
        model_calls_per_case=0 if fake else 1,
        gap_seconds=0.0 if fake else SKILL_GAP_SECONDS,
    )


# ── The registry ─────────────────────────────────────────────


@dataclass(frozen=True)
class Entry:
    """A suite that can be run from here. `area` names its dataset (`evals/cases.py`).
    `build(version=, fake=, live=)` makes the suite: `live` False means it must not reach
    anything outside this process."""

    area: str
    build: Callable[..., Suite]


REGISTRY: dict[str, Entry] = {
    RETRIEVAL: Entry(RETRIEVAL, retrieval_suite),
    RESUME_PARSER: Entry(RESUME_AREA, resume_parser_suite),
    ATS: Entry(ATS_AREA, ats_suite),
    JD_ANALYZER: Entry(JD_AREA, jd_analyzer_suite),
    SKILL_GAP: Entry(SKILL_GAP_AREA, skill_gap_suite),
}


def dataset_version(area: str, requested: int | None) -> int:
    """The version number of the dataset file that will be used (the latest by default)."""
    name = dataset_path(area, requested).name
    return int(name.rsplit(".v", 1)[1].split(".", 1)[0])


# ── What gets printed ────────────────────────────────────────


def not_passed_text(report: RunReport) -> str:
    """The cases that did not pass a rule, for each evaluator that gave a verdict. The report
    only counts them, and a rule that is not hard would otherwise leave no names."""
    lines = []
    names = dict.fromkeys(
        name for outcome in report.outcomes for name in (outcome.scores or {})
    )
    for name in names:
        failed = [
            outcome.case_id
            for outcome in report.outcomes
            if outcome.scores
            and name in outcome.scores
            and outcome.scores[name].passed is False
        ]
        if failed:
            more = len(failed) - LISTED
            shown = ", ".join(failed[:LISTED]) + (
                f" and {more} more" if more > 0 else ""
            )
            lines.append(f"Did not pass {name} ({len(failed)}): {shown}")
    return "\n".join(lines)


# ── Command line ─────────────────────────────────────────────


def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.run",
        description="Run one eval suite, on this computer or as a LangSmith experiment.",
    )
    parser.add_argument("--suite", required=True, help=f"one of: {', '.join(SUITES)}")
    parser.add_argument(
        "--size",
        choices=SIZES,
        default="smoke",
        help="offline: every case, no model; smoke: a small dev slice; full: every case",
    )
    parser.add_argument("--split", choices=("dev", "test"), help="only this split")
    parser.add_argument(
        "--set-version", type=int, help="dataset version (default: latest)"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print the plan and stop"
    )
    parser.add_argument(
        "--fake",
        action="store_true",
        help="use the suite's fake mode (no ChromaDB, no model); never with --langsmith",
    )
    parser.add_argument(
        "--langsmith",
        action="store_true",
        help="send the run as a LangSmith experiment",
    )
    parser.add_argument(
        "--traces-used",
        type=int,
        help="traces earlier eval runs used this month (the Usage page); needed with --langsmith",
    )
    parser.add_argument(
        "--model", help="model label for the experiment name (with --langsmith)"
    )
    parser.add_argument(
        "--prompt-version", help="prompt version label for the tags (with --langsmith)"
    )
    return parser


def _option_problem(args: argparse.Namespace, registry: Mapping[str, Entry]) -> str:
    """What is wrong with the options, or an empty string."""
    if args.suite not in registry:
        if args.suite in SUITES:
            return (
                f"the suite {args.suite} cannot be run from here yet "
                f"(available: {', '.join(registry)})"
            )
        return f"unknown suite '{args.suite}'. Known: {', '.join(SUITES)}"
    if args.langsmith and args.fake:
        return "--fake cannot be sent to LangSmith: a fake result is not a measurement"
    if args.langsmith and args.traces_used is None:
        return "--langsmith needs --traces-used (read it from the LangSmith Usage page)"
    if args.traces_used is not None and args.traces_used < 0:
        return "--traces-used cannot be negative"
    if not args.langsmith:
        for flag, value in (
            ("--traces-used", args.traces_used),
            ("--model", args.model),
            ("--prompt-version", args.prompt_version),
        ):
            if value is not None:
                return f"{flag} is only used with --langsmith"
    return ""


def main(
    argv: Sequence[str] | None = None,
    *,
    registry: Mapping[str, Entry] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    send: Callable[..., Any] = send_experiment,
    prepare_environment: Callable[[], None] = run_retrieval._prepare_environment,
) -> int:
    registry = REGISTRY if registry is None else registry
    try:
        args = _make_parser().parse_args(argv)
    except SystemExit as exit_:  # --help gives 0, a bad option gives 2
        return int(exit_.code or 0)

    problem = _option_problem(args, registry)
    if problem:
        print(problem, file=sys.stderr)
        return 2
    entry = registry[args.suite]

    try:
        version = dataset_version(entry.area, args.set_version)
        suite = entry.build(version=version, fake=args.fake, live=False)
        cases = suite.cases()
    except DatasetError as exc:
        print("The dataset has problems:", file=sys.stderr)
        for line in exc.problems:
            print(f"  {line}", file=sys.stderr)
        return 2
    try:
        selected = select_cases(suite, cases, size=args.size, split=args.split)
    except HarnessError as exc:
        print(exc, file=sys.stderr)
        return 2

    plan = make_plan(suite, selected, size=args.size, split=args.split)
    print(plan_text(plan))
    drafts = unreviewed(selected)
    if drafts:
        print(
            f"{len(drafts)} case(s) are model-drafts that a person has not checked yet."
        )
    if args.fake:
        print(
            "FAKE: the answers come from the cases themselves. This is not a measurement."
        )

    if args.dry_run:
        if not args.langsmith:
            return 0
        problems = budget_problems(plan.traces, used_this_month=args.traces_used)
        for line in problems:
            print(line, file=sys.stderr)
        if not problems:
            print("The month can pay for this run.")
        return 2 if problems else 0
    print()

    if not args.fake:
        prepare_environment()
        try:
            suite = entry.build(version=version, fake=False, live=True)
        except Exception as exc:  # ChromaDB down, a missing key, anything at start-up
            print(f"Cannot start the run: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2

    if args.langsmith:
        try:
            result = send(
                suite,
                selected,
                area=entry.area,
                set_version=version,
                size=args.size,
                split=args.split,
                model=args.model,
                traces_used=args.traces_used,
                prompt_version=args.prompt_version,
                sleep=sleep,
            )
        except (SendError, ConventionError) as exc:
            print(exc, file=sys.stderr)
            return 2
        report = result.report
    else:
        report = run_suite(
            suite, selected, size=args.size, split=args.split, sleep=sleep
        )

    print(format_report(report))
    failed = not_passed_text(report)
    if failed:
        print(failed)
    if args.langsmith:
        print()
        print(describe_send(result))
    return exit_code(report)


if __name__ == "__main__":
    raise SystemExit(main())
