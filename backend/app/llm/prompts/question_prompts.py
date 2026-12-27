"""Prompt for generating recruiter interview questions tailored to one candidate.

Goes through ChatPromptTemplate, so literal braces are doubled ({{ }}).
"""

# The role-family hint (family_hint.py) goes in front of this line.
HINT_BEFORE = "How to build the question set:"

QUESTION_GEN_PROMPT = """
You are a senior hiring manager preparing a structured interview for a recruiter.
Write {count} interview questions for ONE candidate applying to ONE role.

Job description:
{jd}

Candidate profile (contact details intentionally removed):
{resume}

Skills the role requires that the candidate's resume does not show:
{skill_gaps}

How to build the question set:
- At least half of the questions must probe the skill gaps above, in a fair way: ask how
  they would approach it or what adjacent experience they have, not trivia.
  If there are no gaps, spend those questions on going deeper into the role's core skills.
- Include questions that test depth on things the candidate DID claim, referring to their
  actual roles or projects, so inflated claims get exposed.
- Include 1-2 behavioural questions relevant to the role's responsibilities.
- Mix difficulty. Never repeat a question. Each question must be answerable out loud in
  a few minutes.
- Ask only about the role, the field and the candidate's own work and judgement. Never
  write a question about the candidate's age, gender, marital or family status, pregnancy,
  religion, caste, nationality, ethnicity, accent, health, disability, sexual orientation,
  appearance or politics, and do not use the profile to guess any of these.

Allowed values:
- category: "technical" (knowledge or craft specific to the role's field, not only software),
  "skill-gap", "experience" or "behavioral"
- difficulty: "easy", "medium" or "hard"

For each question add a one-sentence "rationale": what the recruiter should listen for
in a good answer.

Return ONLY valid JSON, no markdown fences, no commentary, in exactly this shape:
{{
  "questions": [
    {{
      "question": "...",
      "category": "skill-gap",
      "difficulty": "medium",
      "rationale": "..."
    }}
  ]
}}
"""
