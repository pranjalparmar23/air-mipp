# API Reference

Reference for the AIR-MIPP backend (FastAPI). It lists every HTTP endpoint,
who may call it, what it accepts and what it returns.

> **Keep this file current.** Any change that adds, removes or alters an endpoint
> (path, method, role, request body, response shape, status code or error message)
> must update this file **in the same commit**. See [Updating this file](#updating-this-file).

Last reviewed: 2026-12-27 (Phase 9, task 15, step 3)

---

## Contents

1. [Basics](#1-basics)
2. [Authentication](#2-authentication)
3. [Errors and limits](#3-errors-and-limits)
4. [System endpoints](#4-system-endpoints)
5. [Auth endpoints](#5-auth-endpoints)
6. [Candidate endpoints](#6-candidate-endpoints)
7. [Recruiter endpoints](#7-recruiter-endpoints)
8. [Admin endpoints](#8-admin-endpoints)
9. [Health endpoints](#9-health-endpoints)
10. [Endpoint index](#10-endpoint-index)
11. [Changelog](#11-changelog)
12. [Updating this file](#updating-this-file)

---

## 1. Basics

| Item | Value |
|---|---|
| App | AI Recruitment and Multi-Agent Interview Preparation Platform, version `1.0.0` |
| Local base URL | `http://localhost:8000` |
| Interactive docs (Swagger) | `/api/docs` |
| ReDoc | `/api/redoc` |
| OpenAPI JSON | `/openapi.json` |
| Content type | JSON, except the login form, file uploads and voice recordings (the raw audio is the request body) |
| IDs | UUID strings |

The interactive docs are generated from the code and are always the source of truth for
exact schemas. This file explains behaviour the schema cannot show: roles, ownership,
error messages and limits.

**Route prefixes**

| Prefix | Area | Who can call it |
|---|---|---|
| `/api/auth` | Registration, login, tokens | Anyone (public) |
| `/api/candidate` | Resumes, JDs, scoring, learning plan, mock interviews | Any logged-in user |
| `/api/recruiter` | JD upload, candidate ranking, questions, recommendation | Role `recruiter` |
| `/api/admin` | User management and analytics (stubs), knowledge coverage | Role `admin` |
| `/api/health` | Service health | Public |

**Middleware (applies to every request)**

- **CORS:** allowed origins come from `ALLOWED_ORIGINS` (default
  `http://localhost:5173,http://localhost:3000`). Credentials are allowed. The browser
  may read the `X-Voice-Cache` and `Retry-After` response headers.
- **Rate limit:** 100 requests per 60 seconds per client IP, counted in memory per
  process. Over the limit returns `429 {"detail": "Rate limit exceeded"}`.
- **Request logging:** method, path, status and duration are written to the
  `air_mipp` logger. Request bodies are not logged.

---

## 2. Authentication

Protected endpoints need a JWT in the header:

```
Authorization: Bearer <access_token>
```

**Flow**

1. `POST /api/auth/register` creates a user with a role.
2. `POST /api/auth/login` returns an `access_token` and a `refresh_token`.
3. Send the access token on every protected call.
4. When it expires, call `POST /api/auth/refresh` with the refresh token.

**Tokens**

| Item | Value |
|---|---|
| Algorithm | HS256 (`ALGORITHM` env) |
| Claims | `sub` (user id), `exp` |
| Access token lifetime | `ACCESS_TOKEN_EXPIRE_MINUTES`, default 30 |
| Refresh token lifetime | `REFRESH_TOKEN_EXPIRE_DAYS`, default 7 |
| Password hashing | bcrypt |

**Roles:** `candidate`, `recruiter`, `admin`.

- A missing, invalid or expired token returns `401 {"detail": "Invalid or expired token"}`
  with a `WWW-Authenticate: Bearer` header.
- A valid token with the wrong role returns `403 {"detail": "Requires role: <role>"}`.
- Candidate endpoints only check that you are logged in. They scope every query to your
  own user id.

**Known limitation:** logout is stateless. Tokens are not revoked and stay valid until
they expire. Token revocation and secret handling are planned for the security phase
(Phase 11).

---

## 3. Errors and limits

**Error format.** Errors use FastAPI's standard shape:

```json
{ "detail": "Resume not found" }
```

The voice endpoints (`…/transcribe`, `…/speak` and `…/voice/consent`) are the exception: their
errors have an object as `detail` (`{"code", "message", "retry_after"?}`), described with each
endpoint. A missing token on them is still the standard `401` with a plain-string `detail`.

Request validation failures return `422` with `detail` as a list of field errors:

```json
{ "detail": [{ "loc": ["body", "email"], "msg": "value is not a valid email address", "type": "value_error" }] }
```

**Status codes used**

| Code | Meaning here |
|---|---|
| 200 / 201 | Success / created |
| 400 | Bad input (empty file, wrong file type on candidate upload, empty text, nothing to score yet, a message that is not a question to read aloud) |
| 401 | Missing or invalid token, or bad login |
| 403 | Wrong role, or the candidate has not agreed to voice recording (`…/transcribe`, `consent_required`) |
| 404 | Not found, **or not yours** (see below) |
| 409 | Conflict (email already registered, interview already complete, or the voice consent text changed after the app showed it) |
| 413 | Upload too large, a voice recording too large or too long, or a question too long to read aloud |
| 415 | Unsupported file type (recruiter JD upload), or an unsupported voice recording format |
| 422 | Validation error, a file with too little readable text, or a recording with no speech in it |
| 429 | Rate limit exceeded, or a voice limit reached (see `…/transcribe` and `…/speak`) |
| 502 | A spoken question came back silent (`…/speak`) |
| 503 | Voice is switched off, not set up or unavailable (`…/transcribe`, `…/speak`) |

**Ownership returns 404, not 403.** If a resource exists but belongs to someone else, the
API answers `404`, so one user cannot tell whether another user's id exists. An invalid
(non-UUID) id also returns `404`.

**Limits**

| Limit | Value | Where |
|---|---|---|
| Resume upload size | 5 MB (PDF only) | `POST /api/candidate/resume/upload` |
| JD upload size | 5 MB (PDF, `.txt`, `.md`) | `POST /api/recruiter/jd/upload` |
| Minimum text in an uploaded JD | 50 characters | `POST /api/recruiter/jd/upload` |
| Interview length | 6 questions unless the interview type or `max_questions` says otherwise (3 to 10 for most types; see the table under `…/interview/start`) | Mock interview |
| Voice recording length | 120 seconds (`VOICE_MAX_RECORDING_SECONDS`) | `POST /api/candidate/interview/{session_id}/transcribe` |
| Voice recording size | 10 MiB (`VOICE_MAX_AUDIO_BYTES`) | `…/transcribe` |
| Voice use per user | 30 recordings and 900 audio seconds a day (defaults; set in `backend/.env.example`) | `…/transcribe` |
| Spoken questions | 600 characters per user a day, 1,800 for the whole organisation (defaults); one question of at most 600 characters | `…/speak` |
| Candidate pool scanned when ranking | newest 500 candidates | `rank-candidates` |
| Rate limit | 100 requests / 60 s / IP | All routes |

---

## 4. System endpoints

### `GET /`

Public. Returns a pointer to the docs.

```json
{ "message": "AI Recruitment and Multi-Agent Interview Preparation Platform", "docs": "/api/docs" }
```

### `GET /health`

Public. Liveness check for the app itself. Does not touch the database or any
external service. For MCP status see [`GET /api/health/mcp`](#get-apihealthmcp).

```json
{ "status": "healthy", "version": "1.0.0" }
```

---

## 5. Auth endpoints

Prefix `/api/auth`. All public.

### `POST /api/auth/register`

Create a user. Status `201`.

Body (JSON):

| Field | Type | Rules |
|---|---|---|
| `email` | string | Valid email |
| `password` | string | At least 8 characters |
| `role` | string | `candidate`, `recruiter` or `admin`. Default `candidate` |

Response:

```json
{ "message": "User created", "id": "6f1c0c8e-..." }
```

Errors: `409 Email already registered`, `422` validation.

> Note: the endpoint accepts `admin` as a role from a public request. Restricting this is
> a Phase 11 item.

### `POST /api/auth/login`

Log in. The body is **form-encoded** (`application/x-www-form-urlencoded`), not JSON, to
match the OAuth2 password flow. Put the **email in the `username` field**.

| Field | Value |
|---|---|
| `username` | The user's email |
| `password` | The password |

Response:

```json
{
  "access_token": "<jwt>",
  "refresh_token": "<jwt>",
  "token_type": "bearer",
  "role": "candidate"
}
```

Errors: `401 Invalid credentials`.

### `POST /api/auth/refresh`

Exchange a refresh token for a new token pair.

Body (JSON): `{ "refresh_token": "<jwt>" }`

Response: the same shape as login, but `role` is not included.

Errors: `401 Invalid refresh token` or `401 Invalid or expired refresh token`.

### `POST /api/auth/logout`

Body (JSON): `{ "token": "<jwt>" }`

Response: `{ "message": "Logged out" }`

Stateless: the server does not revoke the token. The client must discard it.

---

## 6. Candidate endpoints

Prefix `/api/candidate`. Requires a valid token (any role). Everything is scoped to the
caller. Other users' resources return `404`.

### Resumes

#### `POST /api/candidate/resume/upload`

Upload and parse a resume. Status `201`. Body: `multipart/form-data`, a PDF file.

Response (`ResumeUploadResponse`):

| Field | Type | Notes |
|---|---|---|
| `resume_id` | string | |
| `parsed_data` | object | Structured resume (name, skills, experience, education, ...) |
| `file_path` | string | Stored file location on the server |
| `parse_error` | string or null | Set when the AI parse failed and a fallback was stored |

Errors:

| Code | Message |
|---|---|
| 400 | `Only PDF files are accepted` |
| 400 | `Uploaded file is empty` |
| 400 | `Could not extract text from PDF. Is it a scanned image? ...` |
| 400 | `Could not read PDF: ...` |
| 413 | `File exceeds N MB limit` (5 MB) |

#### `POST /api/candidate/profile`

Save a profile typed by a candidate who has no resume yet (a fresher, or someone changing
careers). Status `201`. No file is uploaded and no model is called. The profile is stored
like a resume, with no file, and is marked `source: "declared"`. Its `resume_id` works
with the ATS, skill-gap and learning-plan endpoints below, which read it the same way.

Body (`ProfileCreateRequest`, JSON):

| Field | Type | Default | Notes |
|---|---|---|---|
| `skills` | string[] | required | 1 to 40 skills, each up to 60 characters |
| `name` | string or null | `null` | Up to 100 characters |
| `experience_years` | number | `0` | 0 to 60, years of work that count towards the role. Must be a number: `true` and `"2"` are a `422`. |
| `education` | object[] | `[]` | Up to 5 entries of `institution`, `degree` and `field` (each optional, up to 100 characters) |
| `certifications` | string[] | `[]` | Up to 20 names, each up to 100 characters |

The server cleans the text before it keeps it: control characters and line breaks become
spaces, runs of white space become one space, empty items are dropped, and a skill or
certificate that repeats an earlier one (in any case) is dropped. Nothing is added,
renamed or guessed.

Response (`ProfileCreateResponse`):

| Field | Type | Notes |
|---|---|---|
| `resume_id` | string | |
| `parsed_data` | object | The cleaned profile, with the keys of a parsed resume (`name`, `skills`, `experience_years`, `education`, `certifications`, and empty `experience` and `projects`) and `source: "declared"` |
| `source` | string | Always `declared` |

Errors:

| Code | Message |
|---|---|
| 401 | Missing or invalid token |
| 422 | A field is missing or out of range (FastAPI's validation format) |
| 422 | `Add at least one skill.` (in the same format, with `loc` of `["body", "skills"]`), when no skill is left after cleaning, for example when every skill is blank |

A declared profile is not part of the recruiter's candidate pool (see
`rank-candidates`), because it has no file behind it and its skills are not checked.

#### `GET /api/candidate/resumes`

List your resumes and declared profiles. Returns `ResumeSummary[]`:

```json
[
  { "resume_id": "...", "name": "Jane Doe", "source": "resume", "ats_score": 78, "created_at": "2026-11-09T10:00:00Z" },
  { "resume_id": "...", "name": "Profile without a resume", "source": "declared", "ats_score": null, "created_at": "2026-12-25T10:00:00Z" }
]
```

`source` is `resume` for an uploaded resume and `declared` for a profile from
`POST /api/candidate/profile`. A declared profile with no name is listed as
`Profile without a resume`.

#### `GET /api/candidate/resume/{resume_id}`

One resume or declared profile. Returns `ResumeDetail`: `resume_id`, `parsed_data`,
`file_path`, `source`, `ats_score`, `created_at`. `file_path` is `null` for a declared
profile, and `source` is `resume` or `declared`. Error: `404 Resume not found`.

### Job descriptions (candidate side)

#### `POST /api/candidate/jd`

Save a job description you want to apply for. Status `201`.

Body (JSON):

| Field | Rules |
|---|---|
| `title` | 1 to 200 characters |
| `raw_text` | At least 20 characters |

Response (`JDUploadResponse`): `jd_id`, `parsed_data`, `parse_error`.

Errors: `400 JD text cannot be empty`, `422` validation.

#### `GET /api/candidate/jds`

List your saved JDs. Returns `JDSummary[]`: `jd_id`, `title`, `created_at`.

### Analysis (resume vs JD)

All three take the same query parameters and need a resume (or a declared profile from
`POST /api/candidate/profile`) and a JD that both belong to you. A declared profile is
read through its skills list, so the skill gap and the learning plan treat it exactly as
they treat a resume.

| Parameter | Type |
|---|---|
| `resume_id` | string (UUID) |
| `jd_id` | string (UUID) |

#### `GET /api/candidate/ats-score`

Response (`ATSScoreResponse`):

| Field | Type | Notes |
|---|---|---|
| `resume_id`, `jd_id` | string | |
| `basis` | string | `resume`, or `declared` when the id is a profile the candidate typed |
| `ats_score` | number, 0 to 100 | |
| `missing_keywords` | string[] | |
| `matching_keywords` | string[] | |
| `formatting_issues` | string[] | Always empty when `basis` is `declared` |
| `recommendations` | string[] | |
| `summary` | string | |

A declared profile has no layout and no job titles, so it is not scored on formatting
(10 points of the rubric) or on title alignment (15 points). The other three parts are
added up and scaled to 100, and the summary says the score rests on the skills the
candidate typed. A resume is scored on the whole rubric, as before.

#### `GET /api/candidate/skill-gap`

Response (`SkillGapResponse`): `resume_id`, `jd_id`, `missing_skills`,
`matching_skills`, `gap_percentage` (0 to 100).

The resume's `certifications` count as skills here, so a nurse's "RN licence" or an
accountant's "CPA" on the resume meets a JD that asks for it. The same goes for
`GET /api/candidate/learning-plan`, which starts from this gap.

#### `GET /api/candidate/learning-plan`

Takes `resume_id` and `jd_id`, and two optional parameters that shape the plan:

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `hours_per_week` | integer, 2 to 40 | none | The most hours the candidate can give a week. No week of the plan goes over it. A number outside 2 to 40, or one that is not a whole number, is a `422`. Left out: the plan uses a normal pace (8 to 12 hours, never over 20). |
| `free_only` | boolean (`true` or `false`; the server also reads `1`, `0`, `yes`, `no`, `on` and `off`) | `true` | Keeps the plan to free resources. `false` allows paid kinds in the entries that have no link. A value that is not a flag is a `422`. |

The plan is written for the role family of the JD's title (see `role_family` below).

Response (`LearningPlanResponse`):

```json
{
  "resume_id": "...",
  "jd_id": "...",
  "target_role": "Data Analyst",
  "role_family": "data",
  "total_weeks": 4,
  "total_hours": 24,
  "hours_per_week": 6,
  "free_only": true,
  "weeks": [
    {
      "week": 1,
      "topic": "SQL joins",
      "kind": "skill",
      "goal": "Write three queries that join four tables and explain each result.",
      "tasks": ["..."],
      "resources": [{ "title": "...", "url": "https://...", "type": "article" }],
      "estimated_hours": 6
    }
  ],
  "summary": "...",
  "sources": [
    {
      "title": "SQL joins",
      "url": "https://example.com/sql-joins",
      "licence": "link-only",
      "attribution": "SQL joins (example.com)"
    }
  ],
  "notice": null
}
```

`sources` lists the reviewed pages the plan links to, each with its credit line. `notice` is set (and `sources` is empty) when the plan links to no reviewed page, and says that the plan comes from general knowledge. A resource with no `url` is a general suggestion.

Each week has a `kind` that says what sort of learning it is, and a `goal` (a sentence, or `null`). `kind` is one of `skill`, `tool`, `soft_skill`, `certification` and `domain_knowledge`; a week that does not say, or says something else, is `skill`. A resource `type` is one of `roadmap`, `tutorial`, `book`, `documentation`, `video`, `course`, `article`, `practice`, `exam-guide` and `community`, or `resource` when it is none of these. The plan is written for any field, not only technical roles. Earlier versions of this endpoint dropped `goal` from the answer; it is now returned.

`role_family` is the registry id of the family the JD's title matches (for example `healthcare` for "Staff Nurse"), or `general` when the title matches none or matches two equally well; the plan then has no role hint. `total_weeks` is the number of weeks returned (0 when the plan could not be made). `total_hours` adds up the hours of all weeks, after any cut to the budget; a week with no hours adds nothing. `hours_per_week` repeats the budget (a number outside 2 to 40 never gets this far), or is `null` when none was given. `free_only` repeats the setting the plan was made with. The `summary` is written by the model and may name a total that differs from `total_hours` when a week was cut to the budget: show `total_hours`.

With `free_only` on, a page from a source that is not known to be free is never offered to the model or linked. A resource with no `url` is held to the rule only by the prompt, so it names a free kind, not a product. A certification week prepares with free material; the exam fee may be mentioned without an amount and is not counted.

### Mock interview

A session has 6 questions unless the start request chooses an interview type or a number of
questions (see `…/interview/start`). The flow is: optionally read the choices
(`…/interview/options`, and `…/interview/suggest` for a typed role), start, then respond
repeatedly, then fetch feedback. A candidate who prefers to speak can send a recording to `…/transcribe`
first, edit the text it returns, and send that text through `…/respond`, together with the
`clip_id` of the recording (`voice_clips`). The feedback then also shows how the spoken answers
were delivered.

#### `GET /api/candidate/interview/options`

The choices of the start request, for a set-up screen: the role families, the levels, the
interview types and the languages, each with its name and the advice that goes with it, and
the set-up of a request that chooses nothing. Needs sign-in, takes no parameters, and reads
only the registries (no database, no Redis, no model), so it is cheap to call. The answer
does not change while the server runs.

Response (`InterviewOptionsResponse`, shortened: each list has more items, and `example_roles`, `focus` and the recommendations are longer):

```json
{
  "families": [
    {
      "id": "healthcare",
      "label": "Healthcare",
      "track": "non_technical",
      "description": "Caring for patients and supporting clinical and health services.",
      "example_roles": ["Staff Nurse", "Physician", "Pharmacist"]
    }
  ],
  "levels": [
    { "id": "intern", "label": "Intern or trainee", "years_min": 0, "years_max": 0 },
    { "id": "executive", "label": "Director or executive", "years_min": 10, "years_max": null }
  ],
  "interview_types": [
    {
      "id": "panel",
      "label": "Panel interview",
      "description": "Several interviewers question you together, each from their own angle.",
      "delivery": "panel",
      "focus": ["consistent answers to different interviewers", "addressing the person who asked", "composure"],
      "minutes": 45,
      "questions": { "minimum": 4, "default": 6, "maximum": 10 },
      "recommended_families": ["software-engineering", "data", "healthcare"],
      "recommended_levels": ["mid", "senior", "lead", "executive"]
    }
  ],
  "languages": [{ "id": "en", "label": "English" }],
  "defaults": {
    "role_family": "general",
    "role_family_label": "General",
    "level": "mid",
    "level_label": "Mid level",
    "interview_type": "general",
    "interview_type_label": "Mixed mock interview",
    "max_questions": 6,
    "minutes": 30,
    "language": "en",
    "voice": false
  }
}
```

| Part | Notes |
|---|---|
| `families` | The 12 role families that can be chosen, in the order to show them. `id` is what to send as `role_family`. `track` is `technical` or `non_technical`. `example_roles` are typical job titles. The family `general` is not listed: it means "no family" |
| `levels` | The six levels, lowest first. `id` is what to send as `level`. `years_max` is `null` for "and above" |
| `interview_types` | The 8 types that can be chosen (not `group-discussion`, `presentation` or `aptitude`, which cannot run yet, and not the mixed type `general`). `id` is what to send as `interview_type`. `delivery` is `conversation` or `panel` (several named interviewers). `focus` says what the interview looks at. `minutes` is about how long it takes. `questions` is the range for `max_questions`: send a whole number from `minimum` to `maximum`, or nothing for `default` |
| `recommended_families`, `recommended_levels` | Which families and levels the type suits. **Advice only**: any type can be chosen with any family and level |
| `languages` | The languages that can be chosen (`language`). Only English for now |
| `defaults` | The set-up of a request that chooses nothing (same shape as `config` in the start response). Its family `general` and type `general` are not in the lists above: to take them, leave the field out of the request |

What is listed is exactly what `POST …/interview/start` accepts: every `id` above can be sent,
and a choice that is not listed (apart from the free-text names that `start` also understands)
is not offered. When a family, level or type is added to the registries it appears here with
no change to the API.

Errors: 401 without sign-in. Any method but GET is 405.

#### `GET /api/candidate/interview/suggest`

The role family and level that a typed role most likely means, so a screen can pre-fill them
while the person types a job title. **Advice only**: the person can change both. Needs
sign-in, reads only the registries, and costs nothing.

Query: `role` (optional text, at most 100 characters; longer is a 422 whose `loc` is
`["query", "role"]`). Blank or left out gives no suggestion.

Response (`InterviewSuggestionResponse`):

```json
{
  "role_family": { "id": "sales", "label": "Sales and business development" },
  "level": { "id": "senior", "label": "Senior" }
}
```

Each part is `null` when the text does not say. `"Teacher"` gives a family and no level;
`"intern"` gives a level and no family. `"Business Analyst"` gives neither, on purpose: it
fits finance, data or product depending on the job, so the person chooses. The ids are those
of `…/interview/options`, and can be sent to `…/interview/start`.

Known limits: the words are matched the way the registry matches them, in English, and plurals
are not matched ("nurses"). The level words "staff" and "executive" are read as levels, so
`"Staff Nurse"` suggests `lead` and `"Sales Executive"` suggests `executive`. A screen should
show the suggestion as one to confirm, not as a fact. Every call counts toward the rate limit
(100 requests a minute for each address, shared with the rest of the API), so a screen should
wait until the person stops typing and not ask again for the same text.

Errors: 401 without sign-in; 422 for a `role` over 100 characters. Any method but GET is 405.

#### `POST /api/candidate/interview/start`

Body (JSON). Only `role` is required, and a request with only `company` and `role` starts the
same interview as before (a mixed interview of 6 questions at mid level). Every other field is
optional.

| Field | Required | Notes |
|---|---|---|
| `role` | yes | 1 to 100 characters, not blank |
| `company` | no | 1 to 100 characters, not blank if sent. Left out (or `null`), the interviewer speaks of "the company". An empty or blank text is refused with 422 |
| `role_family` | no | `software-engineering`, `data`, `product`, `design`, `marketing`, `sales`, `finance`, `hr`, `operations`, `support`, `healthcare` or `education`; or `general` (no family, the default). A name such as `"Staff Nurse"` is also understood. At most 100 characters |
| `level` | no | `intern`, `entry`, `mid` (the default), `senior`, `lead` or `executive`; or a name such as `"fresher"` or `"Sr"`. At most 50 characters |
| `interview_type` | no | `technical`, `behavioral`, `situational`, `case`, `panel`, `phone-screen`, `campus-hr` or `board`; or a name such as `"HR round"`. Left out, the interview is the mixed one the app has always run (`general`). The types `group-discussion`, `presentation` and `aptitude` exist but cannot run yet: they are refused. At most 50 characters |
| `max_questions` | no | A whole number (not `"6"`, `6.0` or `true`) inside the range of the interview type, below. Left out, the type's default is used |
| `language` | no | `"en"`. `"en-GB"` and `"en_US"` also mean English. Any other language is refused until it is available |
| `voice` | no | `true` or `false` (default `false`). It records whether the candidate plans to speak their answers. It does not switch voice on: that stays with the voice consent and `GET …/voice/config` |

A recommendation never blocks: any interview type works with any role family and level.
`GET …/interview/options` lists these choices, with their names and the advice, for a screen.

| `interview_type` | Name | Questions: least | default | most | About (minutes) |
|---|---|---|---|---|---|
| `technical` | Technical interview | 3 | 6 | 10 | 30 |
| `behavioral` | Behavioural / HR interview | 3 | 6 | 10 | 30 |
| `situational` | Situational interview | 3 | 6 | 8 | 25 |
| `case` | Case interview | 2 | 4 | 6 | 35 |
| `panel` | Panel interview | 4 | 6 | 10 | 45 |
| `phone-screen` | Phone screen | 3 | 4 | 6 | 15 |
| `campus-hr` | Campus / fresher HR interview | 4 | 6 | 8 | 20 |
| `board` | Board-style interview | 4 | 6 | 8 | 40 |
| `general` (left out) | Mixed mock interview | 6 | 6 | 6 | 30 |

Response (`InterviewStartResponse`):

```json
{
  "session_id": "...",
  "question": "Tell me about ...",
  "question_number": 1,
  "max_questions": 6,
  "sources": [
    {
      "title": "Behavioral interview guide",
      "url": "https://example.com/behavioral",
      "licence": "CC BY-NC-SA 4.0",
      "attribution": "Behavioral interview guide (example.com)"
    }
  ],
  "notice": null,
  "config": {
    "role_family": "general",
    "role_family_label": "General",
    "level": "mid",
    "level_label": "Mid level",
    "interview_type": "general",
    "interview_type_label": "Mixed mock interview",
    "max_questions": 6,
    "minutes": 30,
    "language": "en",
    "voice": false
  }
}
```

`sources` lists the reviewed pages the opening question could have drawn on. `notice` is set (and `sources` is empty) when no reviewed material was used, and says that the question comes from general knowledge. Both are saved with the session.

`config` is how the interview was set up: your choices, with names understood and the rest filled in (`role_family`, `level` and `interview_type` are always ids, with their labels beside them). `max_questions` here is the same number as at the top. The set-up is saved with the session and returned again by `GET …/interview/{session_id}`. The interviewer and the evaluator both use it. The interview type, the level and the role family decide what is asked and how (a board interview is not asked like a phone screen, and a request for a director is not asked like one for a trainee), and `max_questions` decides how long it runs. The language and the voice are saved and shown but do not yet change the interview. For a panel or a board interview the `question` text begins with the name of the member who is speaking and a colon, for example `Hiring manager: Why this role?`; the members take turns in a fixed order, in the start response and in every `/respond` response. Other interview types have one interviewer and no label.

Errors:

| Code | When |
|---|---|
| 422 | A value cannot be used. `detail` is a list with one entry, in the same shape as FastAPI's own validation errors: `{"type": "value_error", "loc": ["body", "<field>"], "msg": "<what to send instead>"}`. For example an unknown `interview_type` (the message lists the types that can be chosen), a type that cannot run yet, a `max_questions` outside the type's range, a `language` that is not available, or a blank `company`. A value of the wrong kind (for example `"max_questions": "6"` or `"voice": "yes"`) or one that is too long gets FastAPI's usual error, with its own `type` and `msg`. Only the first bad choice is reported. Nothing is started or saved |

#### `GET /api/candidate/interview/{session_id}`

Full session state (`InterviewSessionResponse`): `session_id`, `company`, `role`,
`messages` (each `{role: "interviewer" | "candidate", content}`), `question_number`,
`max_questions`, `session_complete`, `feedback_ready`, and the `sources`, `notice` and
`config` saved when the interview started (same shape as in the start response).
`company` is `""` when none was given. A session started before the sources were saved
returns `"sources": []` and `"notice": null`. A session started before the set-up was
saved returns the default interview as its `config` (mixed, mid level, 6 questions), and
runs 6 questions as it always did. `max_questions` and `session_complete` follow the
set-up the interview was started with.

Error: `404 Interview session not found.` (also for another user's session or an
invalid id).

#### `POST /api/candidate/interview/{session_id}/respond`

Body (JSON): `{ "response": "<answer>", "voice_clips": ["<clip_id>"] }`.

| Field | Required | Notes |
|---|---|---|
| `response` | yes | The answer, 1 to 4000 characters |
| `voice_clips` | no | The `clip_id`s that `…/transcribe` returned for the recordings this answer was spoken in: at most 10, each at most 64 characters. Leave it out for a typed answer. The server looks up the delivery numbers (pace, filler words, long pauses) that these ids name, adds them together and saves them for this answer. An id that is unknown, expired, already used or from another interview is ignored: it never stops the answer from being sent |

Response (`InterviewRespondResponse`): `question` (the next question), `session_complete`,
`question_number`, `max_questions` (the size chosen when the interview started). It carries no
delivery numbers. The interview is complete after `max_questions` answers; one more answer is
a 409.

Errors:

| Code | Message |
|---|---|
| 400 | `Response must not be empty.` |
| 404 | `Interview session not found.` |
| 409 | `This interview is already complete — view your feedback.` |
| 422 | The body is not valid, for example more than 10 `voice_clips`, or an id of more than 64 characters |

The delivery numbers are kept only after the answer is saved, so a request that fails can be
sent again with the same `voice_clips`. Keeping them is an extra: if it fails, the answer is
still saved and the interview goes on.

#### `POST /api/candidate/interview/{session_id}/transcribe`

Turns one spoken answer into text (Phase 8). The text is only returned: it is **not** saved
and not sent to the interviewer. The candidate edits it and sends it through `…/respond`.
The audio is never stored.

Request: the recording itself as the **raw request body** (not multipart).

| Header | Required | Notes |
|---|---|---|
| `Authorization` | yes | `Bearer <access token>` |
| `Content-Type` | yes | The recording's type: `audio/webm` (a codec suffix such as `;codecs=opus` is fine), `audio/ogg`, `audio/mp4`, `audio/mpeg`, `audio/wav` or `audio/flac` |
| `X-Audio-Duration` | no | Length in seconds as the browser measured it. Used to reserve the right amount of the voice limit. A value that is not a positive number is ignored |

Response `200` (`TranscribeResponse`):

```json
{
  "text": "I would start by checking the logs and the recent deploys.",
  "audio_seconds": 8.08,
  "remaining": { "requests": 9, "seconds": 890 },
  "clip_id": "9f2c4a7e1b6d4e0a8c35d2f1b7a60e94"
}
```

| Field | Type | Notes |
|---|---|---|
| `text` | string | What was said. Never empty |
| `audio_seconds` | number or null | Length of the recording as measured by the speech service |
| `remaining` | object or null | What this user can still use now: the lowest of their own and the organisation's room (`requests`, `seconds`). `null` when the counters cannot be read; the text is still valid |
| `clip_id` | string or null | A name for the delivery numbers the server kept for this recording (pace, filler words, long pauses): 32 lower-case hex characters. It holds no numbers. The app sends it back with the answer through `…/respond`, in `voice_clips`. `null` when nothing was kept: Groq sent no word times, or the numbers could not be stored. The text is still valid. Older clients can ignore the field |

Errors. Every one has `detail = {"code", "message"}`, plus `retry_after` (whole seconds) and a
`Retry-After` header when the wait is known. `message` is short, safe to show, and points the
candidate to typing.

| Code | `detail.code` | When |
|---|---|---|
| 400 | `audio_rejected` | Empty body, or audio that could not be read |
| 403 | `consent_required` | The candidate has not agreed to record their voice for the text in force now (see `…/voice/consent`). Nothing is read, sent or counted |
| 404 | `not_found` | Unknown or invalid id, **or not your interview** |
| 409 | `interview_complete` | The interview is already complete |
| 413 | `audio_rejected` | Body larger than `VOICE_MAX_AUDIO_BYTES` (checked from `Content-Length` before reading, or while it streams in) |
| 413 | `too_long` | `X-Audio-Duration` is more than 2 seconds over the longest allowed answer (120 s) |
| 415 | `audio_rejected` | Recording format not supported |
| 422 | `no_speech` | Silence, noise or a made-up filler answer. The recording still counts against the limit, because Groq processed it |
| 429 | `user_daily` | This user has used today's allowance |
| 429 | `org_daily`, `org_hourly`, `org_minute` | The organisation's allowance is used for that window |
| 429 | `rate_limited` | Groq is busy; `retry_after` is Groq's wait (60 s when it gave none) |
| 429 | `cooldown` | Groq was busy a moment ago; calls wait without reaching it |
| 503 | `disabled` | `VOICE_ENABLED=false`, or `VOICE_MAX_RECORDING_SECONDS=0` |
| 503 | `unavailable` | Speech service down or timed out, or the limit counters could not be reached (the call is refused, not allowed unchecked) |
| 503 | `not_configured` | No Groq key, or Groq rejected it |

Notes:

- Ownership, "still open" and the candidate's consent are checked before the audio is read, in
  that order, so another user's interview, a finished one and a candidate who has not agreed use
  no quota and send nothing to Groq. If the consent cannot be read (a database error), the call
  fails with a server error and is not allowed through unchecked.
- Refused calls (400, 404, 409, 413 and the limit errors) never reach Groq. A call that fails
  at Groq for any reason other than "no speech" does not use the user's allowance.
- Delivery numbers (Phase 8, task 10): the server measures pace, filler words and long pauses
  from the word times Groq returns, and keeps **only those numbers** for 2 hours
  (`VOICE_DELIVERY_TTL_SECONDS`), under the interview and the `clip_id`. No audio, text or
  word-by-word times are kept. A `clip_id` works once, and only for the interview it came
  from. The numbers never change a score. If they cannot be worked out or stored, the call
  still succeeds with `clip_id: null`.
- Example (replace `$TOKEN` and `$SESSION_ID`):

```
curl -X POST "http://localhost:8000/api/candidate/interview/$SESSION_ID/transcribe" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: audio/wav" -H "X-Audio-Duration: 8" \
  --data-binary @answer.wav
```

#### `POST /api/candidate/interview/{session_id}/speak`

Reads one of the interviewer's questions aloud with Groq Orpheus (Phase 8). It works only
when the server has `VOICE_TTS_PROVIDER=orpheus`; otherwise the app reads questions with the
browser's own voice and does not call it (the endpoint then answers `503 tts_off`). The audio
is not stored in the database: a made clip is kept in a short-lived cache (3 days by default)
and handed to anyone who asks for the same question, which costs no quota. The text always
comes from the caller's own interview, never from the request.

Request: JSON, and the body is optional.

| Field | Type | Notes |
|---|---|---|
| `message_index` | integer 0 to 99, or `null` | Position of the question in the `messages` list that `GET …/{session_id}` returns. It must be an interviewer message. Left out (or no body at all), the latest interviewer question is read. A string, a boolean or a decimal is a `422` |

Response `200`: the question as a WAV file (`Content-Type: audio/wav`, 24 kHz, mono, 16-bit).

| Header | Value |
|---|---|
| `X-Voice-Cache` | `hit`: no new Groq call was made for this request (the clip was in the cache, or another request had just started making it). `miss`: the clip was just made |
| `Cache-Control` | `private, no-store`. The app keeps its own copy of a clip in memory |

Errors. Every one has `detail = {"code", "message"}`, plus `retry_after` (whole seconds) and a
`Retry-After` header when the wait is known. `message` is short, safe to show, and points the
candidate to reading the question on the screen. (A body that fails validation is the
standard FastAPI `422` with a list in `detail`.)

| Code | `detail.code` | When |
|---|---|---|
| 400 | `not_a_question` | `message_index` is the candidate's own message |
| 400 | `text_rejected` | The question has nothing to read aloud (for example only symbols), or Groq refused the text |
| 404 | `not_found` | Unknown or invalid id, **or not your interview** |
| 404 | `question_not_found` | No such message, or the interview has no interviewer question yet |
| 409 | `interview_complete` | The interview is already complete |
| 413 | `text_rejected` | The question is longer than 600 characters once cleaned |
| 429 | `user_daily` | This user has used today's allowance of spoken characters |
| 429 | `org_daily`, `org_minute` | The organisation's allowance is used for that window |
| 429 | `rate_limited` | Groq is busy; `retry_after` is Groq's wait (60 s when it gave none) |
| 429 | `cooldown` | Groq was busy a moment ago; calls wait without reaching it |
| 502 | `silent_audio` | Orpheus answered, but the clip had almost no sound. It is not returned or cached, and Groq still counted its characters |
| 503 | `tts_off` | `VOICE_TTS_PROVIDER` is not `orpheus` |
| 503 | `disabled` | `VOICE_ENABLED=false` |
| 503 | `unavailable` | Orpheus down or timed out, an unreadable reply, or the limit counters could not be reached |
| 503 | `not_configured` | No Groq key, Groq rejected it, or the Orpheus terms are not accepted in the Groq console |

Notes:

- A cache hit is served even when the user's allowance is used up, or during a cool-down,
  because it makes no Groq call.
- A question of more than 200 characters is sent to Groq in several requests (Orpheus accepts
  200 characters at most per request) and joined into one clip. Each request counts against
  the organisation's request limits.
- Ownership and "still open" are checked before anything else, so another user's interview
  and a finished one use no quota.
- Example (replace `$TOKEN` and `$SESSION_ID`):

```
curl -X POST "http://localhost:8000/api/candidate/interview/$SESSION_ID/speak" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"message_index": 0}' -o question.wav -D -
```

#### `GET /api/candidate/interview/{session_id}/feedback`

Response (`InterviewFeedbackResponse`): `scores` (object), `overall_score`,
`strengths`, `improvements`, `summary`, `parse_error`, `delivery`, `rubric`.

Feedback is generated once and cached on the session. Later calls return the same
result.

**How it is scored.** An interview that was started with a set-up (every interview started
since Phase 9, task 5) is scored by the rubric of its interview type (`config.interview_type`),
at its level, in its role family. The keys of `scores` are the dimensions of that rubric, in
this order, each from 0 to 10:

| Interview type | `scores` keys (weight) |
|---|---|
| `general` (the mixed mock interview) | `communication`, `technical_knowledge`, `problem_solving`, `confidence` (0.25 each) |
| `technical` | `field_knowledge` (0.30), `problem_solving` (0.25), `application` (0.25), `explanation` (0.20) |
| `behavioral` | `structure` (0.20), `ownership` (0.25), `conflict_pressure` (0.20), `self_awareness` (0.20), `motivation_fit` (0.15) |
| `situational` | `judgement` (0.25), `prioritising` (0.20), `procedure` (0.20), `communication_under_pressure` (0.15), `ethics` (0.20) |
| `case` | `structuring` (0.25), `analysis` (0.25), `prioritising` (0.15), `recommendation` (0.20), `communication` (0.15) |
| `panel` | `consistency` (0.25), `addressing_each_person` (0.20), `follow_ups` (0.30), `composure` (0.25) |
| `phone-screen` | `introduction` (0.20), `motivation` (0.20), `requirements` (0.25), `logistics` (0.15), `concision` (0.20) |
| `campus-hr` | `self_introduction` (0.20), `strengths_gaps` (0.20), `studies_projects` (0.25), `company_motivation` (0.15), `communication` (0.20) |
| `board` | `field_and_rules` (0.25), `judgement_ethics` (0.25), `composure` (0.15), `record` (0.15), `staying_on_question` (0.20) |

Do not hard-code these keys in a client: read them from `rubric.dimensions`, which also gives
the labels. `overall_score` is the weighted mean of the scores, worked out by the server with
the weights above. The model gives only the dimension scores and the text, and it is never
shown the weights. A dimension the model could not score (no evidence in the transcript)
takes the weighted mean of the others.

`rubric` says how the interview was scored:

```json
{
  "id": "technical",
  "version": 1,
  "ref": "technical-v1",
  "dimensions": [
    { "key": "field_knowledge", "label": "Knowledge of the field", "short": "Knowledge", "weight": 0.3 },
    { "key": "problem_solving", "label": "Problem solving", "short": "Problem solving", "weight": 0.25 }
  ]
}
```

| Field | Notes |
|---|---|
| `id`, `version`, `ref` | The rubric file and its version, and the two joined (`technical-v1`). Saved with the feedback: a later change to a rubric never changes feedback already given |
| `dimensions` | One item for each key of `scores`, in the same order: `key`, a `label` to show, a `short` name of at most 16 characters for the axes of a chart, and the `weight` of the dimension in `overall_score` (the weights add up to 1) |

`rubric` is `null` for feedback saved before rubrics, and for an interview saved before set-ups
existed. Those were scored on the four fixed dimensions `communication`, `technical_knowledge`,
`problem_solving` and `confidence`, with equal weight, so a client without `rubric` can show
those four.

`delivery` is `null` when no answer was spoken (or the numbers could not be kept). Otherwise:

```json
{
  "answers_spoken": 2,
  "answers_total": 6,
  "overall": {
    "words": 150, "speaking_seconds": 62.4, "pace_wpm": 144,
    "fillers": { "um": 3, "you know": 1 }, "filler_count": 4, "filler_per_100": 2.7,
    "long_pauses": 2, "longest_pause_seconds": 2.8
  },
  "per_answer": [
    { "answer": 1, "words": 100, "speaking_seconds": 40.1, "pace_wpm": 150,
      "fillers": { "um": 3 }, "filler_count": 3, "filler_per_100": 3.0,
      "long_pauses": 1, "longest_pause_seconds": 2.8 }
  ]
}
```

| Field | Notes |
|---|---|
| `answers_spoken`, `answers_total` | How many of the candidate's answers were spoken, and how many were given |
| `overall` | The spoken answers added together. Pace is worked out again from the totals, so a long answer counts for more than a short one |
| `per_answer` | One item for each spoken answer, in order. `answer` is its number in the interview (1 is the first) |
| `words`, `speaking_seconds` | Words said, and the time from the first word to the last |
| `pace_wpm` | Words a minute. `null` for fewer than 10 words or under 5 seconds, or when the times are not believable (above 400) |
| `fillers`, `filler_count`, `filler_per_100` | Filler words by name (um, uh, er, ah, hmm, basically, literally, you know, I mean), their total, and the total for every 100 words. English only. Whisper often leaves "um" and "uh" out, so these are a lower bound |
| `long_pauses`, `longest_pause_seconds` | Gaps of at least 1.5 seconds between two words, and the longest gap (`null` with fewer than two words) |

The delivery numbers are for the candidate to read. They **never change a score**, and the
evaluator never sees them: it is only told which answers were spoken, so that words the speech
recognition got wrong are not scored as the candidate's mistakes. The numbers are approximate:
they come from word times that Whisper estimates.

Errors: `400 Answer at least one question before requesting feedback.`,
`404 Interview session not found.`

### Voice settings

#### `GET /api/candidate/voice/config`

The voice settings that the app must follow, read once when the interview screen opens
(Phase 8). Needs sign-in. It holds no key and no limit number. Everything in it is the same for
every signed-in user except `consent`, which is the caller's own agreement to voice recording.
It uses no Redis and no Groq, so it works even when the voice allowance is used up.

Response `200` (`VoiceConfigResponse`):

| Field | Type | Notes |
|---|---|---|
| `enabled` | boolean | `false` when the server has `VOICE_ENABLED=false`: the app hides the voice controls, and typing still works |
| `tts_provider` | `"browser"` or `"orpheus"` | Who reads the interviewer's questions: `browser` is the browser's own voice (the app does not call `…/speak`), `orpheus` is the clip from `…/speak`. An unknown `VOICE_TTS_PROVIDER` is reported as `browser` |
| `max_recording_seconds` | integer | The longest recording `…/transcribe` accepts (`VOICE_MAX_RECORDING_SECONDS`, 120 by default). `0` means that speech to text is switched off, so the app should not offer the microphone |
| `consent` | object | Where this candidate's agreement to record their voice stands (below). Without it `…/transcribe` answers `403 consent_required`, so the app asks before it shows the microphone. Older clients can ignore the field |

`consent` (`VoiceConsentStatus`, also the body of the two consent calls below):

| Field | Type | Notes |
|---|---|---|
| `given` | boolean | `true` only for an agreement to the text in force now |
| `version` | string | The version of the consent text in force now (`VOICE_CONSENT_VERSION`). `POST …/voice/consent` must send the version the candidate was shown |
| `accepted_at` | string or null | When it was given (UTC, ISO 8601, ending in `Z`). `null` when not given |
| `outdated` | boolean | `true` when the candidate agreed to an older text, so the app asks again and can say that the text has changed |

Errors: `401` without a valid token. Other methods answer `405`.

Example (replace `$TOKEN`):

```
curl -s http://localhost:8000/api/candidate/voice/config -H "Authorization: Bearer $TOKEN"
# {"enabled":true,"tts_provider":"browser","max_recording_seconds":120,
#  "consent":{"given":false,"version":"2026-12-v1","accepted_at":null,"outdated":false}}
```

#### `POST /api/candidate/voice/consent`

Agree to record your voice for spoken answers (Phase 8, task 12). What the candidate agrees to:
the recording goes to our server and from there to Groq, which turns it into text; the
recording is not stored; the text becomes the answer like a typed one; the delivery numbers
(pace, filler words, pauses) are kept with the interview as numbers only.

Body (JSON): `{ "version": "<the version the app showed>" }`: 1 to 64 characters; take it from
`consent.version` of `GET …/voice/config`.

Response `200` (`VoiceConsentStatus`, above). Agreeing again for the same version keeps the first
`accepted_at`.

Errors (the voice error body `{"code", "message"}`):

| Code | `detail.code` | When |
|---|---|---|
| 404 | `not_found` | The signed-in user no longer exists |
| 409 | `consent_version_changed` | The version is not the one in force: the text changed after the app showed it. Nothing is saved; the app reads the config again and shows the new text |
| 422 | (standard) | `version` is missing, empty, longer than 64 characters or not text |

#### `DELETE /api/candidate/voice/consent`

Withdraw the agreement. New recordings are refused at once (`403 consent_required`). Answers and
delivery numbers that were already saved stay with their interview, as typed answers do. Safe
to repeat: withdrawing when nothing was agreed is also `200`.

Response `200` (`VoiceConsentStatus`, with `given: false`). Errors: `404 not_found`.

Reading questions aloud (`…/speak`) and typing answers need no consent: nothing of the
candidate's voice is involved.

---

## 7. Recruiter endpoints

Prefix `/api/recruiter`. Requires role `recruiter`. A recruiter only sees their own JDs.
Another recruiter's JD returns `404 JD not found`.

#### `POST /api/recruiter/jd/upload`

Upload a JD file. Status `201`. Body: `multipart/form-data`. Accepts PDF, `.txt` or `.md`
(the 415 message mentions only PDF and `.txt`).

Response (`JDUploadResponse`): `jd_id`, `parsed_data`, `parse_error`. The title is taken
from the analysed text.

Errors:

| Code | Message |
|---|---|
| 400 | `The uploaded file is empty` |
| 413 | `File is too large (limit N MB)` (5 MB) |
| 415 | `Unsupported file type. Upload a PDF or a .txt file.` |
| 422 | `Could not find enough text in this file. If it is a scanned PDF, upload a text-based copy instead.` (fewer than 50 characters) |
| 422 | `Could not read this PDF. It may be corrupted or password protected.` |

#### `GET /api/recruiter/jds`

List your JDs. Returns `JDSummary[]`: `jd_id`, `title`, `created_at`.

#### `POST /api/recruiter/jd/{jd_id}/rank-candidates`

Score and rank the candidate pool against a JD. The pool is the latest parsed resume of
each candidate user (newest 500). Users with no parsed resume are skipped. A declared
profile (`source: "declared"`, from `POST /api/candidate/profile`) is not a resume here: it
is left out, and a candidate who also uploaded a resume is ranked on that resume.

Body (JSON, optional): `{ "top_n": 10 }`, where `top_n` is 1 to 100.

Response (`CandidateRankingResponse`):

```json
{
  "jd_id": "...",
  "jd_title": "Backend Engineer",
  "role_family": "software-engineering",
  "weights": { "skills": 0.5, "experience": 0.2, "semantic": 0.3 },
  "total_candidates": 42,
  "ranked_candidates": [
    {
      "rank": 1,
      "candidate_id": "...",
      "resume_id": "...",
      "name": "Jane Doe",
      "match_score": 84.5,
      "skill_match": 90.0,
      "experience_match": 80.0,
      "semantic_match": 85.0,
      "semantic_available": true,
      "matching_skills": ["python"],
      "missing_skills": ["kubernetes"],
      "matching_preferred": ["docker"],
      "summary": "...",
      "interview_score": 7.5
    }
  ]
}
```

`role_family` is the registry id of the family the JD's title matches (for example
`healthcare` for "Staff Nurse"), or `general` when the title matches none or matches two
equally well. `weights` says how much each signal counted in `match_score`: the skills, the
years of experience and the meaning of the resume against the JD, adding up to 1. The
technical families (`software-engineering`, `data`) and `general` use 0.50 / 0.20 / 0.30; the
other families use 0.45 / 0.30 / 0.25. These starting values are a judgement, not yet
checked against real hiring decisions. If the vector search is unavailable
(`semantic_available` is `false`), that signal is left out and the other two share its
weight in proportion, so the weights shown are the configured ones, not the ones used for
that candidate. A resume's `certifications` count as skills when they are matched with the
JD's required and preferred skills. Both new fields are `null` only if an older server sent
neither.

`skill_match`, `experience_match` and `semantic_match` are 0 to 100, like `match_score`.
`interview_score` (0 to 10) is the candidate's latest usable mock-interview score and is
`null` when they have none. `semantic_available` is `false` when the vector search was
unavailable and the score fell back to skills and experience only.

Errors: `404 JD not found`, `422 This JD could not be analysed. Please upload it again.`

#### `GET /api/recruiter/jd/{jd_id}/questions/{candidate_id}`

Interview questions tailored to one candidate and this JD. The questions are written for
the role family of the JD's title, the same family `rank-candidates` reports.

Response (`RecruiterQuestionsResponse`): `jd_id`, `candidate_id`, `questions`
(each `{question, category, difficulty, rationale}`), `parse_error`.

Errors: `404 JD not found`, `404 Candidate not found`,
`422 This JD could not be analysed. Please upload it again.`

#### `GET /api/recruiter/jd/{jd_id}/recommendation/{candidate_id}`

A hiring recommendation for one candidate against this JD.

Response (`HiringRecommendationResponse`):

| Field | Type |
|---|---|
| `jd_id`, `candidate_id` | string |
| `recommendation` | `HIRE`, `CONSIDER` or `REJECT` |
| `confidence` | number, 0 to 100 |
| `combined_score` | number |
| `match_score` | number |
| `interview_score` | number or null |
| `flags` | string[] |
| `reasoning` | string |
| `strengths` | string[] |
| `risks` | string[] |
| `reasoning_source` | `llm` or `template` |
| `decision_support_notice` | string, always the same English text (see below) |

`reasoning_source` is `template` when the model was unavailable and a rule-based
explanation was used. The role family of the JD's title shapes only the wording of the
explanation; the verdict, `confidence` and the scores come from the numbers alone and are
the same for every family. The recommendation is decision support for a human, not an
automated decision.

`decision_support_notice` says so in the response itself: *"This is decision support, not a
decision. It is built from a resume match score and a mock interview score, and either can be
wrong. A person must review the candidate and make the final call. Do not use it alone to
reject anyone."* It is in every response, whether the explanation came from the model or the
template, and a client that shows a verdict should show this with it. It is English only; the
app's own screen shows the same message in the user's language. Nothing in the backend acts on
a verdict: it is not stored, and no endpoint hires, rejects or shortlists a candidate.

Errors: `404 JD not found`, `404 Candidate not found`,
`422 This JD could not be analysed. Please upload it again.`

---

## 8. Admin endpoints

Prefix `/api/admin`. Requires role `admin`.

> **Three of these endpoints are placeholders.** `users`, `analytics` and the delete return
> fixed values and do not read or change any data. Do not build features on them until they
> are implemented. `knowledge/coverage` is real.

| Method and path | Current behaviour |
|---|---|
| `GET /api/admin/users` | Returns `{"users": []}` (stub) |
| `GET /api/admin/analytics` | Returns `{"analytics": {}}` (stub) |
| `GET /api/admin/knowledge/coverage` | The content coverage matrix (below) |
| `DELETE /api/admin/users/{user_id}` | Returns `{"message": "User <id> deleted"}`. **Nothing is deleted.** (stub) |

### `GET /api/admin/knowledge/coverage`

How many sourced documents the knowledge layer holds for each role family and each
interview type the app can run. It shows where content is missing, so the next ingestion
goes where it is needed. It is the same data as `python -m app.rag.coverage_report`.

It only reads. It asks ChromaDB for the metadata of the stored chunks (no text, no vectors),
one query per role family plus `general`, and it is not cached, so call it when a screen
opens, not in a loop.

Query:

| Field | Type | Default | Notes |
|---|---|---|---|
| `minimum` | integer | `3` | 1 to 100. How many documents a cell needs to count as covered. Anything else is a `422` with `loc` `["query", "minimum"]` |

Response (`KnowledgeCoverageResponse`):

| Field | Type |
|---|---|
| `summary` | object: `minimum`, `total_cells`, `recommended_cells`, `ok`, `thin`, `gap`, `not_needed`, `counted_docs`, `expired_docs`, `ignored_rows` (all numbers) |
| `families` | string[], the role families in registry order (rows) |
| `types` | string[], the interview types the app can run (columns) |
| `cells` | one object per family and type (rows first): `family`, `type`, `content_types` (string[]), `recommended` (boolean), `docs`, `fallback_docs` (numbers), `status`, `shares_with` (string[]) |
| `gaps` | what to ingest, most urgent first: `family`, `types` (string[]), `content_types` (string[]), `docs`, `fallback_docs` (numbers), `status` (`gap` or `thin`) |

How it is counted:

- **A cell is a role family and an interview type.** Its `docs` is the number of distinct
  documents (not chunks) whose `domain` is the family and whose `content_type` is one of the
  type's content types. The knowledge layer has no interview-type tag, so a type finds its
  material through its content types.
- **`status`** is `ok` at `minimum` documents or more, `thin` with some but fewer, `gap`
  with none, and `not_needed` for a type that takes no content.
- **`recommended`** says the type is usually asked for that family. Only those cells count
  in `summary` and appear in `gaps`; the other cells are still counted, because every type
  works for every family.
- **`shares_with`** lists the other types that use exactly the same content types. Their
  cells always have the same count, and `gaps` lists them together in one entry (`types`),
  because ingesting for one fills the other.
- **`fallback_docs`** is the same count in the `general` domain. Retrieval falls back to
  those documents when a family has none, so they help, but they never change `docs` or
  `status`.
- **Left out:** chunks of an older schema version (retrieval cannot find them), documents
  past their expiry (`expired_docs`), and chunks with no source or an unreadable field
  (`ignored_rows`). `counted_docs` is the number of distinct documents that were counted.

Errors: `401` or `403` as in [Authentication](#2-authentication).
`422` for a bad `minimum`.
`503 The knowledge collection does not exist yet. Run the ingest command first.`
`503 The knowledge store could not be read.` (ChromaDB is down or answered with an error;
the reason is in the server log, not in the response).

---

## 9. Health endpoints

### `GET /api/health/mcp`

Public. Status of the MCP gateway and its configured servers. Always returns HTTP `200`;
read the `status` field instead. The result is cached for 10 seconds. It never includes
URLs, keys or tool results.

Response:

```json
{
  "status": "ok",
  "servers": {
    "fetch": { "status": "ok", "latency_ms": 120, "...": "per-server counts" }
  }
}
```

`status` values:

| Value | Meaning |
|---|---|
| `ok` | All enabled servers are healthy |
| `degraded` | At least one enabled server is failing |
| `no_servers_enabled` | The registry has no enabled servers |
| `misconfigured` | The registry file could not be loaded or is invalid |

See `docs/architecture/mcp.md` for the gateway design.

---

## 10. Endpoint index

| Method | Path | Auth | Section |
|---|---|---|---|
| GET | `/` | Public | [4](#4-system-endpoints) |
| GET | `/health` | Public | [4](#4-system-endpoints) |
| POST | `/api/auth/register` | Public | [5](#5-auth-endpoints) |
| POST | `/api/auth/login` | Public | [5](#5-auth-endpoints) |
| POST | `/api/auth/refresh` | Public | [5](#5-auth-endpoints) |
| POST | `/api/auth/logout` | Public | [5](#5-auth-endpoints) |
| POST | `/api/candidate/resume/upload` | Logged in | [6](#6-candidate-endpoints) |
| POST | `/api/candidate/profile` | Logged in | [6](#6-candidate-endpoints) |
| GET | `/api/candidate/resumes` | Logged in | [6](#6-candidate-endpoints) |
| GET | `/api/candidate/resume/{resume_id}` | Logged in | [6](#6-candidate-endpoints) |
| POST | `/api/candidate/jd` | Logged in | [6](#6-candidate-endpoints) |
| GET | `/api/candidate/jds` | Logged in | [6](#6-candidate-endpoints) |
| GET | `/api/candidate/ats-score` | Logged in | [6](#6-candidate-endpoints) |
| GET | `/api/candidate/skill-gap` | Logged in | [6](#6-candidate-endpoints) |
| GET | `/api/candidate/learning-plan` | Logged in | [6](#6-candidate-endpoints) |
| POST | `/api/candidate/interview/start` | Logged in | [6](#6-candidate-endpoints) |
| GET | `/api/candidate/interview/options` | Logged in | [6](#6-candidate-endpoints) |
| GET | `/api/candidate/interview/suggest` | Logged in | [6](#6-candidate-endpoints) |
| GET | `/api/candidate/interview/{session_id}` | Logged in | [6](#6-candidate-endpoints) |
| POST | `/api/candidate/interview/{session_id}/respond` | Logged in | [6](#6-candidate-endpoints) |
| POST | `/api/candidate/interview/{session_id}/transcribe` | Logged in | [6](#6-candidate-endpoints) |
| POST | `/api/candidate/interview/{session_id}/speak` | Logged in | [6](#6-candidate-endpoints) |
| GET | `/api/candidate/voice/config` | Logged in | [6](#6-candidate-endpoints) |
| POST | `/api/candidate/voice/consent` | Logged in | [6](#6-candidate-endpoints) |
| DELETE | `/api/candidate/voice/consent` | Logged in | [6](#6-candidate-endpoints) |
| GET | `/api/candidate/interview/{session_id}/feedback` | Logged in | [6](#6-candidate-endpoints) |
| POST | `/api/recruiter/jd/upload` | `recruiter` | [7](#7-recruiter-endpoints) |
| GET | `/api/recruiter/jds` | `recruiter` | [7](#7-recruiter-endpoints) |
| POST | `/api/recruiter/jd/{jd_id}/rank-candidates` | `recruiter` | [7](#7-recruiter-endpoints) |
| GET | `/api/recruiter/jd/{jd_id}/questions/{candidate_id}` | `recruiter` | [7](#7-recruiter-endpoints) |
| GET | `/api/recruiter/jd/{jd_id}/recommendation/{candidate_id}` | `recruiter` | [7](#7-recruiter-endpoints) |
| GET | `/api/admin/users` | `admin` (stub) | [8](#8-admin-endpoints) |
| GET | `/api/admin/analytics` | `admin` (stub) | [8](#8-admin-endpoints) |
| GET | `/api/admin/knowledge/coverage` | `admin` | [8](#8-admin-endpoints) |
| DELETE | `/api/admin/users/{user_id}` | `admin` (stub) | [8](#8-admin-endpoints) |
| GET | `/api/health/mcp` | Public | [9](#9-health-endpoints) |

Total: 36 endpoints (3 of them admin stubs).

---

## 11. Changelog

Newest first. Add one line per API change.

| Date | Phase | Change |
|---|---|---|
| 2026-12-27 | 9 | Content coverage (task 15, step 3). New `GET /api/admin/knowledge/coverage` (role `admin`, read only; the number of sourced documents per role family and interview type, the status of each cell against a `minimum` query of 1 to 100 that defaults to 3, and the gaps to fill; total now 36). Errors: `422` for a bad `minimum`, and two `503` messages when the knowledge collection is missing or ChromaDB cannot be read. Section 8 is renamed "Admin endpoints" because it is no longer all stubs. No database change. |
| 2026-12-27 | 9 | Decision-support notice (task 14, step 5). `GET /api/recruiter/jd/{jd_id}/recommendation/{candidate_id}` returns a new `decision_support_notice`: a fixed English sentence saying that the verdict is decision support and that a person makes the final call. The verdict, `confidence` and the scores are unchanged. Backwards compatible: older clients can ignore the new field. No new endpoint (total stays 35), no database change. |
| 2026-12-25 | 9 | Recruiter side for non-technical JDs (task 11, step 4). `POST /api/recruiter/jd/{jd_id}/rank-candidates` returns two new fields: `role_family` (the family of the JD's title, `general` when none fits) and `weights` (`skills`, `experience`, `semantic`: how much each signal counted in `match_score`). The weights are 0.50 / 0.20 / 0.30 for the technical families and `general`, and 0.45 / 0.30 / 0.25 for the others (a starting judgement, not yet checked against real decisions). A resume's `certifications` now count as skills in `match_score`, `skill_match` and the matching and missing skill lists, and in `GET /api/candidate/skill-gap` and `GET /api/candidate/learning-plan`, so scores and gaps of resumes that list licences or certificates can change. The recruiter questions and the wording of the recommendation explanation now use the JD's role family; the recommendation verdict is unchanged. The example scores of `rank-candidates` were on a 0 to 1 scale by mistake; they are 0 to 100. Backwards compatible: older clients can ignore the new fields. No new endpoint (total stays 35), no database change. |
| 2026-12-25 | 9 | Profile without a resume (task 10, step 2). `GET /api/candidate/ats-score` returns a new `basis` (`resume` or `declared`). For a declared profile the score leaves out formatting and title alignment (scaled to 100 from the other three parts) and `formatting_issues` is always empty. The skill-gap and learning-plan answers do not change. Backwards compatible: older clients can ignore `basis`. No new endpoint, no database change. |
| 2026-12-25 | 9 | Profile without a resume (task 10, step 1). New `POST /api/candidate/profile` (a fresher or career changer types their skills, years of work, education and certificates; stored like a resume with no file and `source: "declared"`; total now 35). `GET /api/candidate/resumes` rows and `GET /api/candidate/resume/{resume_id}` return a new `source` (`resume` or `declared`), and `file_path` of the detail is `null` for a declared profile. `rank-candidates` and the recruiter's candidate lookups leave declared profiles out. Backwards compatible: older clients can ignore `source`, but must expect a `null` `file_path`. No database change. |
| 2026-12-24 | 9 | Set-up lists (task 8). New `GET /api/candidate/interview/options` (the role families, levels, interview types and languages that `…/interview/start` accepts, with their names, sizes and advice, and the default set-up) and `GET /api/candidate/interview/suggest?role=` (the family and level a typed role most likely means; each `null` when the text does not say). Both need sign-in and read only the registries; total now 34. No change to any existing endpoint. |
| 2026-12-24 | 9 | InterviewAgent v2 (task 7). No new endpoint, field or error. The interview type, level and role family saved in `config` now steer the questions of `POST /api/candidate/interview/start` and `POST …/interview/{session_id}/respond`. For `panel` and `board` interviews the `question` text begins with the speaking member's name and a colon (for example `Hiring manager: …`). Sessions saved before Phase 9 task 5 (no `config`) are asked as before. |
| 2026-12-23 | 9 | Rubric scoring (task 6). `GET /api/candidate/interview/{session_id}/feedback` returns a new `rubric` object (rubric `id`, `version`, `ref`, and the `dimensions` with `key`, `label`, `short` and `weight`; `null` for older feedback). The keys of `scores` now depend on the interview type (see the table under that endpoint): the `general` type keeps the four old keys, so a client that reads them still works for it, but a client must not assume the four keys for the other types. `overall_score` is the weighted mean, computed by the server. No request changes. |
| 2026-12-22 | 9 | Interview set-up (task 5). `POST /api/candidate/interview/start` accepts optional `role_family`, `level`, `interview_type`, `max_questions`, `language` and `voice`; `company` is now optional; a bad choice is a 422 with the field in `loc`. The start and `GET …/interview/{session_id}` responses return a new `config` object. The number of questions now follows the interview type (6 for a request that chooses nothing, as before). No new endpoint. Needs `alembic upgrade head` (revision `b84f1c6d3a29`, adds `interview_sessions.config`) |
| 2026-12-17 | 8 | Voice consent (task 12). New `POST` and `DELETE /api/candidate/voice/consent` (agree to, or withdraw, voice recording; total now 32). `GET …/voice/config` returns a new `consent` object. `POST …/transcribe` answers a new `403 consent_required` until the candidate has agreed, before reading or sending anything. The 403 and 409 rows of the status table and the voice error format now cover the consent calls. Older clients keep working, except that `…/transcribe` is refused until the candidate has agreed. |
| 2026-12-15 | 8 | `POST /api/candidate/interview/{session_id}/respond` accepts an optional `voice_clips` list (up to 10 `clip_id`s from `…/transcribe`), and `GET /api/candidate/interview/{session_id}/feedback` returns a new `delivery` object (pace, filler words, long pauses of the spoken answers; `null` when nothing was spoken). Both are backwards compatible: a body without `voice_clips` works as before, and older clients can ignore `delivery`. New 422 case on `…/respond` for a bad `voice_clips`. |
| 2026-12-15 | 8 | `POST /api/candidate/interview/{session_id}/transcribe` now also returns `clip_id` (string or null), a name for the delivery numbers (pace, filler words, long pauses) the server kept for the recording. Backwards compatible: the other fields are unchanged and older clients can ignore it. |
| 2026-11-30 | 8 | Added `GET /api/candidate/voice/config` (whether voice is on, which voice reads questions, the longest recording; total now 30). Needs sign-in, holds nothing secret, uses no Redis or Groq. |
| 2026-11-27 | 8 | Added `POST /api/candidate/interview/{session_id}/speak` (an interviewer question as a WAV file, Orpheus, cached; total now 29). Returns audio, not JSON; errors use the same `{code, message, retry_after?}` object. New 502 status; the browser may read `X-Voice-Cache` and `Retry-After`. |
| 2026-11-27 | 8 | Added `POST /api/candidate/interview/{session_id}/transcribe` (voice answer to text; the index total is corrected to 28). Its errors use an object `detail` with a `code`. New 503 status and voice limits documented. |
| 2026-11-09 | 6 | Added this reference. Documents all existing endpoints. |
| Phase 6 | 6 | Added `GET /api/health/mcp` (MCP gateway health). |
| Phase 5 | 5 | Added recruiter endpoints: JD upload, JD list, rank candidates, interview questions, hiring recommendation. |
| Phase 4 | 4 | Added mock interview endpoints (start, session, respond, feedback). |
| Phase 3 | 3 | Added candidate analysis endpoints (ATS score, skill gap, learning plan) and candidate JD endpoints. |
| Phase 2 | 2 | Added resume upload, list and detail. |
| Phase 1 | 1 | Added auth endpoints, admin stubs, `/` and `/health`. |

The phase for older rows is approximate. Check `git log` if you need exact dates.

---

## Updating this file

Do this whenever an endpoint changes:

1. **New endpoint:** add a section under the right prefix with method, path, role, request
   fields and limits, response fields, and every error message the code can raise. Add a
   row to the [Endpoint index](#10-endpoint-index) and update the total.
2. **Changed endpoint:** edit its section and add a changelog row describing what changed
   (especially anything that breaks existing clients).
3. **Removed endpoint:** delete its section and index row, and add a changelog row.
4. **Always:** update "Last reviewed" at the top and the changelog.
5. **Check against the code:** compare with the route file, the schema in
   `backend/app/database/schemas.py` and the service that raises the errors. Copy error
   messages exactly. If you are not sure of a value, check the code or `/api/docs`
   instead of guessing.
6. **Same commit:** the doc change goes in the same commit as the code change, so a
   reviewer sees both together.

Do not put real tokens, passwords, API keys or real user data in the examples.