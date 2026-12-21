"""Non-technical fixtures run through the five agents with a scripted model
(Phase 9, task 3, step 4).

No real model is called. For each invented case the model is replaced by a function that
(1) records the exact prompt text it was given and (2) answers with a fixed, realistic
reply. The agents themselves are the real ones, so these tests check:

  - what the model would SEE for a nurse, teacher, accountant, salesperson and a backend
    engineer (the family hint, the certifications, the JD duties, no personal details);
  - that the code around the model copes with realistic non-technical output.

They cannot say whether the real model answers well. That is the golden-set work (Task 16).
All people, employers and texts below are invented.
"""

import json
from dataclasses import dataclass, field
from types import SimpleNamespace

import pytest
from langchain_core.runnables import RunnableLambda

from app.agents.candidate.ats_agent import ATSAgent
from app.agents.candidate.resume_parser import ResumeParserAgent
from app.agents.candidate.skill_gap_agent import SkillGapAgent
from app.agents.recruiter.jd_analyzer import JDAnalyzerAgent
from app.agents.recruiter.question_agent import QuestionGenerationAgent
from app.registry import get_family, resolve_family
from tests.unit.agents._fakes import FakeMsg

HINT = "## Role context"


@dataclass
class Case:
    id: str
    title: str
    family: str  # the registry family the title must resolve to
    resume: dict  # what the parser model replies
    jd_reply: dict  # what the JD model replies
    missing: list[str]  # what the skill-gap model reports as missing
    resume_text: str = ""
    jd_text: str = ""
    duties: list[str] = field(default_factory=list)


def resume(name, email, skills, certs, role, company, highlight, years, degree):
    return {
        "name": name,
        "email": email,
        "phone": "+00 555 0100",
        "location": "Riverton",
        "linkedin": None,
        "github": None,
        "summary": None,
        "skills": skills,
        "experience_years": years,
        "experience": [
            {
                "role": role,
                "company": company,
                "start_date": "2019-01",
                "end_date": "present",
                "highlights": [highlight],
            }
        ],
        "education": [{"degree": degree, "institution": "Northfield College"}],
        "projects": [],
        "certifications": certs,
    }


def jd(title, skills, duties, quals, level=None):
    return {
        "title": title,
        "company": "Harbour Group",
        "location": "Riverton",
        "role_level": level,
        "employment_type": "Full Time",
        "experience_years_min": "2+ years",
        "skills_required": skills,
        "skills_preferred": [],
        "responsibilities": duties,
        "qualifications": quals,
    }


CASES = [
    Case(
        id="nurse-no-listed-skills",
        title="Staff Nurse",
        family="healthcare",
        resume=resume(
            "Meera Joshi",
            "meera.joshi@example.test",
            ["Patient assessment", "Medication administration", "Wound care"],
            ["Registered Nurse (RN) licence", "Basic Life Support (BLS)"],
            "Staff Nurse",
            "Lakeview Clinic",
            "Triaged walk-in patients at the outpatient clinic",
            6,
            "BSc Nursing",
        ),
        jd_reply=jd(
            "Staff Nurse",
            [],
            ["Administer prescribed medication on the day ward", "Keep ward records"],
            ["Current RN licence", "Valid BLS certificate"],
        ),
        missing=[],
        resume_text="Meera Joshi, Staff Nurse. Marker line: ward-rounds-resume.",
        jd_text="Staff Nurse, Harbour Group. Marker line: ward-vacancy-text.",
        duties=[
            "Administer prescribed medication on the day ward",
            "Keep ward records",
            "Current RN licence",
            "Valid BLS certificate",
        ],
    ),
    Case(
        id="nurse-with-listed-skills",
        title="Staff Nurse",
        family="healthcare",
        resume=resume(
            "Meera Joshi",
            "meera.joshi@example.test",
            ["Patient assessment", "Medication administration", "Wound care"],
            ["Registered Nurse (RN) licence"],
            "Staff Nurse",
            "Lakeview Clinic",
            "Triaged walk-in patients at the outpatient clinic",
            6,
            "BSc Nursing",
        ),
        jd_reply=jd(
            "Staff Nurse",
            ["Patient assessment", "Medication administration", "IV cannulation"],
            ["Administer prescribed medication on the day ward"],
            ["Current RN licence"],
        ),
        missing=["IV cannulation"],
        resume_text="Meera Joshi, Staff Nurse. Marker line: ward-rounds-resume.",
        jd_text="Staff Nurse, Harbour Group. Marker line: ward-vacancy-text.",
        duties=[
            "Administer prescribed medication on the day ward",
            "Current RN licence",
        ],
    ),
    Case(
        id="teacher",
        title="Primary School Teacher",
        family="education",
        resume=resume(
            "Arun Pillai",
            "arun.pillai@example.test",
            ["Classroom management", "Differentiated instruction"],
            ["Postgraduate Certificate in Education"],
            "Class Teacher",
            "Elm Street Primary",
            "Led a reading programme for a year group of 60 pupils",
            5,
            "BEd Primary Education",
        ),
        jd_reply=jd(
            "Primary School Teacher",
            ["Classroom management", "Lesson planning", "Teaching certificate"],
            ["Plan and deliver lessons for a class of thirty"],
            ["Recognised teaching qualification"],
        ),
        missing=["Lesson planning", "Teaching certificate"],
        resume_text="Arun Pillai, Class Teacher. Marker line: classroom-resume.",
        jd_text="Primary School Teacher. Marker line: school-vacancy-text.",
        duties=["Plan and deliver lessons for a class of thirty"],
    ),
    Case(
        id="accountant",
        title="Accounts Payable Accountant",
        family="finance",
        resume=resume(
            "Farah Siddiqui",
            "farah.siddiqui@example.test",
            ["MS Excel", "Bank reconciliation", "Month-end close"],
            [],
            "Accounts Assistant",
            "Granite Supplies",
            "Cut month-end close from eight days to five",
            4,
            "BCom",
        ),
        jd_reply=jd(
            "Accounts Payable Accountant",
            ["Microsoft Excel", "Bank reconciliation", "CPA"],
            ["Process supplier invoices and payment runs"],
            ["Accounting degree"],
        ),
        missing=["CPA"],
        resume_text="Farah Siddiqui, Accounts Assistant. Marker line: ledger-resume.",
        jd_text="Accounts Payable Accountant. Marker line: finance-vacancy-text.",
        duties=["Process supplier invoices and payment runs"],
    ),
    Case(
        id="sales",
        title="Sales Executive",
        family="sales",
        resume=resume(
            "Tomas Berg",
            "tomas.berg@example.test",
            ["Negotiation", "Lead generation", "Account management"],
            [],
            "Sales Associate",
            "Fjord Retail",
            "Grew a regional account base by a third in two years",
            3,
            "BA Business",
        ),
        jd_reply=jd(
            "Sales Executive",
            ["Negotiation", "CRM", "Lead generation"],
            ["Own a quarterly revenue target for the north region"],
            ["Track record in B2B sales"],
        ),
        missing=["CRM"],
        resume_text="Tomas Berg, Sales Associate. Marker line: quota-resume.",
        jd_text="Sales Executive. Marker line: sales-vacancy-text.",
        duties=["Own a quarterly revenue target for the north region"],
    ),
    Case(
        id="backend-engineer",
        title="Backend Engineer",
        family="software-engineering",
        resume=resume(
            "Priya Nair",
            "priya.nair@example.test",
            ["Python", "FastAPI", "PostgreSQL"],
            ["AWS Certified Developer"],
            "Backend Engineer",
            "Quillbyte",
            "Cut p95 latency of the checkout service by 40 percent",
            4,
            "BTech Computer Science",
        ),
        jd_reply=jd(
            "Backend Engineer",
            ["Python", "Kubernetes", "PostgreSQL"],
            ["Operate the order-routing service"],
            ["BTech or equivalent"],
            level="senior",
        ),
        missing=["Kubernetes"],
        resume_text="Priya Nair, Backend Engineer. Marker line: services-resume.",
        jd_text="Backend Engineer. Marker line: platform-vacancy-text.",
        duties=["Operate the order-routing service"],
    ),
]
CASE_IDS = [c.id for c in CASES]
BY_ID = {c.id: c for c in CASES}

ATS_REPLY = {
    "ats_score": 82,
    "matching_keywords": ["x"],
    "missing_keywords": [],
    "formatting_issues": [],
    "recommendations": ["Add measurable results"],
    "summary": "Good fit.",
}
GAP_REPLY = {
    "matching_skills": [],
    "missing_skills": [],  # filled per case
    "gap_percentage": 99,  # the agent must ignore this and count
    "priority_missing": [],
    "notes": "ok",
}
QUESTIONS_REPLY = {
    "questions": [
        {
            "question": "Walk me through how you prioritise competing tasks.",
            "category": "behavioral",
            "difficulty": "medium",
            "rationale": "Shows how the person decides under pressure.",
        }
    ]
}


def script(agent, reply: dict, seen: list[str]) -> None:
    """Make `agent` answer with `reply` and record every prompt text it is given."""

    def fake(prompt_value):
        seen.append(prompt_value.to_string())
        return FakeMsg(json.dumps(reply))

    agent.llm = RunnableLambda(fake)
    agent.chain = agent.prompt | agent.llm


async def run_pipeline(case: Case, family: str | None) -> SimpleNamespace:
    """Parse the resume and JD, then score, compare skills and generate questions."""
    seen = {k: [] for k in ("resume", "jd", "ats", "gap", "question")}

    parser, jd_agent = ResumeParserAgent(), JDAnalyzerAgent()
    ats, gap, questions = ATSAgent(), SkillGapAgent(), QuestionGenerationAgent()
    script(parser, case.resume, seen["resume"])
    script(jd_agent, case.jd_reply, seen["jd"])
    script(ats, ATS_REPLY, seen["ats"])
    script(gap, {**GAP_REPLY, "missing_skills": case.missing}, seen["gap"])
    script(questions, QUESTIONS_REPLY, seen["question"])

    parsed = await parser.parse(case.resume_text, role_family=family)
    parsed_jd = await jd_agent.analyze(case.jd_text, role_family=family)
    ats_result = await ats.analyze(parsed, parsed_jd, role_family=family)
    # The graph passes the resume's skill list and the JD's required skills.
    gap_result = await gap.analyze(
        parsed["skills"], parsed_jd["skills_required"], role_family=family
    )
    question_result = await questions.generate(
        parsed_jd, parsed, gap_result["missing_skills"], role_family=family
    )
    return SimpleNamespace(
        seen=seen,
        parsed=parsed,
        jd=parsed_jd,
        ats=ats_result,
        gap=gap_result,
        questions=question_result,
        agents={
            "resume": parser,
            "jd": jd_agent,
            "ats": ats,
            "gap": gap,
            "question": questions,
        },
    )


# ── the fixtures are what they claim to be ───────────────────────────────


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_each_title_resolves_to_its_family(case):
    family = resolve_family(case.title)
    assert family is not None and family.id == case.family


def test_the_set_covers_both_tracks():
    tracks = {get_family(c.family).track for c in CASES}
    assert tracks == {"technical", "non_technical"}


# ── what the model is shown ───────────────────────────────────────────────


@pytest.mark.parametrize("case_id", CASE_IDS)
@pytest.mark.asyncio
async def test_without_a_family_no_prompt_carries_a_hint(case_id):
    run = await run_pipeline(BY_ID[case_id], None)
    for kind, prompts in run.seen.items():
        for text in prompts:
            assert HINT not in text, kind


@pytest.mark.parametrize("case_id", CASE_IDS)
@pytest.mark.asyncio
async def test_with_a_family_every_prompt_names_it_before_the_inputs(case_id):
    case = BY_ID[case_id]
    run = await run_pipeline(case, case.family)
    label = get_family(case.family).label
    agent_for = {
        "resume": "resume",
        "jd": "jd",
        "ats": "ats",
        "gap": "gap",
        "question": "question",
    }
    for kind, prompts in run.seen.items():
        if kind == "gap" and not case.jd_reply["skills_required"]:
            assert prompts == []  # no model call when the JD lists no skills (D5)
            continue
        assert len(prompts) == 1, kind
        text = prompts[0]
        assert HINT in text and label in text, kind
        anchor = run.agents[agent_for[kind]]._HINT_BEFORE.strip()
        assert text.index(HINT) < text.index(anchor), kind


@pytest.mark.parametrize("case_id", CASE_IDS)
@pytest.mark.asyncio
async def test_the_resume_and_jd_text_reach_their_prompts(case_id):
    case = BY_ID[case_id]
    run = await run_pipeline(case, case.family)
    assert case.resume_text in run.seen["resume"][0]
    assert case.jd_text in run.seen["jd"][0]


@pytest.mark.parametrize("case_id", CASE_IDS)
@pytest.mark.asyncio
async def test_the_ats_sees_the_certifications(case_id):
    case = BY_ID[case_id]
    run = await run_pipeline(case, case.family)
    for cert in case.resume["certifications"]:
        assert cert in run.seen["ats"][0]


@pytest.mark.parametrize("case_id", CASE_IDS)
@pytest.mark.asyncio
async def test_the_ats_sees_duties_only_when_the_jd_lists_no_skills(case_id):
    case = BY_ID[case_id]
    run = await run_pipeline(case, case.family)
    text = run.seen["ats"][0]
    has_skills = bool(case.jd_reply["skills_required"])
    for item in case.duties:
        assert (item in text) is (not has_skills), item


@pytest.mark.parametrize("case_id", CASE_IDS)
@pytest.mark.asyncio
async def test_the_question_prompt_has_no_personal_details(case_id):
    case = BY_ID[case_id]
    run = await run_pipeline(case, case.family)
    text = run.seen["question"][0]
    for private in (case.resume["name"], case.resume["email"], case.resume["phone"]):
        assert private not in text
    assert case.title in text


# ── what the code does with realistic non-technical replies ──────────────


@pytest.mark.parametrize("case_id", CASE_IDS)
@pytest.mark.asyncio
async def test_the_jd_reply_is_cleaned_the_same_way_for_every_field(case_id):
    case = BY_ID[case_id]
    run = await run_pipeline(case, case.family)
    assert run.jd["skills_required"] == case.jd_reply["skills_required"]
    assert run.jd["responsibilities"] == case.jd_reply["responsibilities"]
    assert run.jd["employment_type"] == "full-time"
    assert run.jd["experience_years_min"] == 2
    assert run.jd["role_level"] == case.jd_reply["role_level"]


@pytest.mark.parametrize("case_id", CASE_IDS)
@pytest.mark.asyncio
async def test_the_gap_is_counted_by_code_not_taken_from_the_model(case_id):
    case = BY_ID[case_id]
    run = await run_pipeline(case, case.family)
    wanted = case.jd_reply["skills_required"]
    if not wanted:
        # Decision D5: an empty required list still gives a 0% gap and no model call.
        assert run.gap["gap_percentage"] == 0.0
        assert run.gap["notes"] == "No required skills specified in the JD."
        assert run.seen["gap"] == []
        return
    assert run.gap["gap_percentage"] == round(len(case.missing) / len(wanted) * 100, 1)
    assert json.dumps(wanted) in run.seen["gap"][0]
    assert json.dumps(case.resume["skills"]) in run.seen["gap"][0]


@pytest.mark.parametrize("case_id", CASE_IDS)
@pytest.mark.asyncio
async def test_the_ats_score_and_questions_come_back_in_shape(case_id):
    case = BY_ID[case_id]
    run = await run_pipeline(case, case.family)
    assert run.ats["ats_score"] == 82
    assert "_parse_error" not in run.ats
    assert [q["category"] for q in run.questions["questions"]] == ["behavioral"]


@pytest.mark.asyncio
async def test_a_technical_user_gets_the_technical_track_line_only_when_a_family_is_given():
    case = BY_ID["backend-engineer"]
    without = await run_pipeline(case, None)
    with_family = await run_pipeline(case, case.family)
    assert "Do not expect a software stack" not in with_family.seen["ats"][0]
    assert "tools, languages, platforms and methods" in with_family.seen["ats"][0]
    assert HINT not in without.seen["ats"][0]
