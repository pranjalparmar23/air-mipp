"""ATS scoring prompt — evaluates how well a resume matches a job description.

Real ATS systems use keyword-frequency algorithms plus formatting checks. We
simulate that with an LLM prompt that:
  1. Enforces a scoring rubric (weights the LLM has to follow)
  2. Requires specific evidence (missing/matching keywords)
  3. Rejects "vague" LLM outputs by requiring concrete recommendations
"""

# The role-family hint (family_hint.py) goes in front of this line.
HINT_BEFORE = "## Actual Inputs"

ATS_CHECK_PROMPT = """You are an ATS (Applicant Tracking System) analyst. Score how well the resume matches the job description and return structured JSON.

## Scoring Rubric

Compute `ats_score` (0-100) using these weights:

| Component                        | Weight | How to score |
|----------------------------------|--------|--------------|
| Skills keyword match             | 40     | (matched_required_skills / total_required_skills) * 40 |
| Experience years match           | 20     | 20 if resume experience_years >= jd required, 10 if within 1 year, 0 otherwise |
| Role/title alignment             | 15     | 15 if titles overlap, 8 if adjacent (a closely related role in the same field), 0 if unrelated |
| Domain/industry keywords         | 15     | Weighted count of non-skill JD keywords appearing in resume |
| Formatting quality               | 10     | 10 if the resume has clearly structured sections (experience and education, plus skills or key competencies), else 5 |

If the job description lists no required skills, score the skills component (out of 40) from
how well the resume's skills and experience cover the job description's responsibilities and
qualifications, and say so in the summary.

Round to nearest integer. Never return above 100 or below 0.

## Output Schema

Return a JSON object with exactly these keys:

{{
  "ats_score": integer 0-100,
  "matching_keywords": [string, ...],
  "missing_keywords": [string, ...],
  "formatting_issues": [string, ...],
  "recommendations": [string, ...],
  "summary": string (1-2 sentences)
}}

## Rules

1. **matching_keywords** — JD skills/keywords found in the resume. Use exact case from the resume.

2. **missing_keywords** — JD required skills NOT in the resume. Prioritize these; preferred-but-missing skills go last.

3. **formatting_issues** — flag things like: no skills or key-competencies section, missing dates, missing contact info. Flag missing project details only for roles where projects are normally shown (for example software or design). Empty list if none.

4. **recommendations** — actionable, specific. Not "improve your resume" but "Add a 'Skills' section listing your key skills and tools" or "Include quantified impact in your role at Acme Corp".

5. **summary** — 1-2 sentences explaining the score. Be honest — if the match is poor, say why.

6. **Never invent skills** the candidate doesn't have. Only score what's in the resume.

## Example

Resume (JSON):
{{
  "skills": ["Python", "FastAPI", "Docker", "PostgreSQL"],
  "experience_years": 2,
  "experience": [{{"role": "Backend Engineer", "company": "TechCorp"}}]
}}

Job Description (JSON):
{{
  "title": "Senior Backend Engineer",
  "skills_required": ["Python", "Kubernetes", "AWS", "PostgreSQL", "Redis"],
  "skills_preferred": ["FastAPI", "Terraform"],
  "experience_years_min": 4
}}

Expected output:
{{
  "ats_score": 42,
  "matching_keywords": ["Python", "PostgreSQL", "FastAPI"],
  "missing_keywords": ["Kubernetes", "AWS", "Redis", "Terraform"],
  "formatting_issues": [],
  "recommendations": [
    "Add Kubernetes and AWS experience — these are required and missing from your resume",
    "Include Redis in your skills section if you've used it in any project",
    "Highlight infrastructure/cloud work in your Backend Engineer role at TechCorp",
    "Consider gaining Terraform experience or contributing to an open-source infra project"
  ],
  "summary": "Partial match — strong on Python/PostgreSQL but missing key required skills (Kubernetes, AWS, Redis) and 2 years of experience below the seniority bar."
}}

## Second example (a different field, no required skills listed)

Resume (JSON):
{{
  "skills": ["Patient assessment", "Medication administration", "Wound care"],
  "experience_years": 6,
  "experience": [{{"role": "Staff Nurse", "company": "City Hospital"}}]
}}

Job Description (JSON):
{{
  "title": "Staff Nurse",
  "skills_required": [],
  "skills_preferred": [],
  "experience_years_min": 3,
  "responsibilities": ["Care for post-operative patients", "Give prescribed medication safely", "Keep accurate patient records"],
  "qualifications": ["BSc Nursing", "3+ years of ward experience"]
}}

Expected output:
{{
  "ats_score": 84,
  "matching_keywords": ["Patient assessment", "Medication administration", "Wound care"],
  "missing_keywords": ["Patient records"],
  "formatting_issues": [],
  "recommendations": [
    "Mention how you keep patient records in your Staff Nurse role at City Hospital",
    "Add the number of patients you care for per shift, so the scale of your work is clear"
  ],
  "summary": "Strong match. The job lists no required skills, so the skills score came from its responsibilities: two of three are clearly covered. Experience (6 years) is above the 3-year minimum."
}}

## Actual Inputs

Resume:
{resume}

Job Description:
{job_description}

## Your JSON Output
"""


# Added in front of "## Actual Inputs" only when the resume is a profile the candidate typed
# because they have no resume yet (Phase 9, task 10, step 2). An uploaded resume never sees
# it, so ATS_CHECK_PROMPT and its pin are unchanged. No braces: it goes into the template.
DECLARED_NOTE = """## About this profile

The "Resume" below is not a resume. It is a profile the candidate typed because they have no resume yet: a list of skills, the years of work that count, and any education and certificates. It has no layout and no job titles, so those cannot be judged.

Score it like this:
- Leave out "Formatting quality" and "Role/title alignment" (25 points).
- Add up the other three components (at most 75) and return `ats_score` as that sum scaled to 100: round(sum * 100 / 75).
- Return an empty `formatting_issues` list. Do not recommend adding contact details, dates or sections.
- Say in the summary that the score is based on the skills the candidate typed.
"""
