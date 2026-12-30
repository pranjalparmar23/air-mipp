# AI Recruitment and Multi-Agent Interview Preparation Platform

An AI platform that helps people get hired and helps companies hire.

- **Candidates** upload a resume (or type their skills if they have none), see how well it fits a job, get a learning plan, and practise with an AI interviewer. It works for technical and non-technical roles.
- **Recruiters** upload a job description, see candidates ranked by fit, and get interview questions and a hiring recommendation.

**New here?** Read the guide for [freshers and students](docs/guides/fresher.md), [career changers](docs/guides/career-changer.md), [experienced professionals](docs/guides/experienced.md) or [recruiters](docs/guides/recruiter.md).

---

## What you can do

### As a candidate

- **Upload your resume** (PDF) and have it read automatically, or **type your skills** if you have no resume yet
- **Get an ATS score** showing how well your resume or skills match a job description
- **See your skill gaps** compared with a job
- **Get a weekly learning plan** to close those gaps, sized to the hours you have and with free resources only if you wish
- **Practise a mock interview** for any role. Choose the field, your level, the type of interview (technical, behavioural, situational, case, panel, phone screen, campus HR or board-style) and how many questions. Then get scored feedback on your answers
- **Answer by voice** if you like: hear the questions read aloud and speak your answers (English only)

### As a recruiter

- **Upload a job description** (PDF or text)
- **Rank candidates** by how well they match the job
- **Get interview questions** tailored to each candidate
- **Get a hiring recommendation**: HIRE, CONSIDER or REJECT, with the reasons

The scores and recommendations help a person decide. They don't make the decision.

### As an admin

- **See knowledge coverage**: how much reference material the AI has for each role family and interview type

The screens can be shown in English or Hindi (the Hindi text is a draft). Interviews are in English.

---

## Built with

- **Backend:** Python, FastAPI
- **AI:** Groq (free API key) and LangGraph
- **Data:** PostgreSQL, Redis, ChromaDB
- **Frontend:** React, TypeScript, Tailwind
- **Runs with:** Docker Compose

---

## Run it

You need Docker, Python 3.12, Node.js 20, and a free API key from [console.groq.com](https://console.groq.com).

### 1. Get the code

```bash
git clone https://github.com/pranjalparmar23/air-mipp.git
cd air-mipp
```

### 2. Set up your settings (`.env`)

The app reads its settings from a file called `backend/.env`. The repo includes a template, `backend/.env.example`, with safe defaults. Follow these steps:

1. **Copy the template:**
   ```bash
   cp backend/.env.example backend/.env
   ```
2. **Open `backend/.env`** in any text editor.
3. **Set `SECRET_KEY`.** This signs login tokens. Generate a random value:
   ```bash
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
   Paste the output after `SECRET_KEY=`.
4. **Set `GROQ_API_KEY`.** Create a free key in the [Groq console](https://console.groq.com) and paste it after `GROQ_API_KEY=`.
5. **Leave everything else as it is.** The database, Redis, ChromaDB and file settings already match the Docker setup.
6. **Save the file.**

`backend/.env` stays on your machine. Never commit it or share it.

Settings you can skip for now:

| Setting | When you need it |
|---|---|
| `LANGCHAIN_TRACING_V2`, `LANGCHAIN_API_KEY`, `LANGCHAIN_PROJECT` | Only if you want to track AI calls in LangSmith. It is off by default. See [Tracing](docs/architecture/tracing.md) |
| `MCP_REGISTRY_PATH`, `MCP_DEMO_URL` | Only when working with the MCP tool servers |
| `ALLOWED_ORIGINS` | Only if your frontend runs on a different address than http://localhost:5173 |

### 3. Start the backend and databases

```bash
docker compose -f docker/docker-compose.yml up --build
```

Once it's running:
- The API is at http://localhost:8000
- The interactive API docs are at http://localhost:8000/api/docs

Then run this once to set up the search database:

```bash
docker compose -f docker/docker-compose.yml exec backend python scripts/init_chroma.py
```

Then fill the knowledge base the AI reads (interview guides and learning links). The collections are empty until you do. This needs internet access, and the link lists check each page as they load:

```bash
docker compose -f docker/docker-compose.yml exec backend python -m app.ingest.run --source roadmap-sh
docker compose -f docker/docker-compose.yml exec backend python -m app.ingest.run --source official-docs
docker compose -f docker/docker-compose.yml exec backend python -m app.ingest.run --source freecodecamp
```

The interview guides (`--source tech-interview-handbook --enable-server github`) also need a read-only GitHub token in `backend/.env` as `GITHUB_PERSONAL_ACCESS_TOKEN`. Run it from a development machine. See `docs/architecture/knowledge-layer.md` for the details.

### 4. Start the frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

---

## Run the tests

The tests need a separate test database. Create it once:

```bash
docker exec -it air-mipp-postgres psql -U postgres -c "CREATE DATABASE air_mipp_test;"
```

Then, from the `backend` folder:

```bash
black --check .
ruff check .
pytest tests/unit
```

GitHub runs these checks automatically on every pull request.

---

## The API

The API is at http://localhost:8000 and its interactive docs are at http://localhost:8000/api/docs. Every route is limited to 100 requests a minute for each address. The [API reference](docs/api/api-reference.md) explains each endpoint in full: what you send, what comes back and which errors it can give.

Most routes need a signed-in user: log in, then send the token you get. Each group below says who can use it.

### System (public)

| Method | Path | What it does |
|---|---|---|
| GET | `/` | Points to the API docs |
| GET | `/health` | Checks that the app is running |
| GET | `/api/health/mcp` | Shows the state of the outside tool servers (MCP) |

### Accounts (public)

| Method | Path | What it does |
|---|---|---|
| POST | `/api/auth/register` | Creates an account |
| POST | `/api/auth/login` | Logs in with an email and a password |
| POST | `/api/auth/refresh` | Gets a new access token |
| POST | `/api/auth/logout` | Logs out |

### Candidate: resumes, profiles and jobs (any signed-in user)

| Method | Path | What it does |
|---|---|---|
| POST | `/api/candidate/resume/upload` | Uploads a PDF resume and reads it |
| POST | `/api/candidate/profile` | Saves a skills profile typed by someone with no resume |
| GET | `/api/candidate/resumes` | Lists your resumes and profiles |
| GET | `/api/candidate/resume/{resume_id}` | Gets one resume or profile |
| POST | `/api/candidate/jd` | Saves a job description to compare against |
| GET | `/api/candidate/jds` | Lists your saved job descriptions |

### Candidate: analysis (any signed-in user)

| Method | Path | What it does |
|---|---|---|
| GET | `/api/candidate/ats-score` | Scores how well a resume or profile fits a job |
| GET | `/api/candidate/skill-gap` | Shows the skills you have and the ones you need |
| GET | `/api/candidate/learning-plan` | Builds a weekly learning plan |

### Candidate: mock interviews (any signed-in user)

| Method | Path | What it does |
|---|---|---|
| GET | `/api/candidate/interview/options` | Gives the fields, levels and interview types for the set-up screen |
| GET | `/api/candidate/interview/suggest` | Suggests a field and a level for a role you typed |
| POST | `/api/candidate/interview/start` | Starts a mock interview |
| GET | `/api/candidate/interview/{session_id}` | Gets an interview so far |
| POST | `/api/candidate/interview/{session_id}/respond` | Sends your answer and gets the next question |
| GET | `/api/candidate/interview/{session_id}/feedback` | Gets the scored feedback |

### Candidate: voice (any signed-in user)

| Method | Path | What it does |
|---|---|---|
| GET | `/api/candidate/voice/config` | Gives the voice settings the app must follow |
| POST | `/api/candidate/voice/consent` | Records your agreement to voice recording |
| DELETE | `/api/candidate/voice/consent` | Withdraws that agreement |
| POST | `/api/candidate/interview/{session_id}/transcribe` | Turns a spoken answer into text |
| POST | `/api/candidate/interview/{session_id}/speak` | Reads an interview question aloud |

### Recruiter (recruiter accounts only)

| Method | Path | What it does |
|---|---|---|
| POST | `/api/recruiter/jd/upload` | Uploads a job description (PDF, `.txt` or `.md`) |
| GET | `/api/recruiter/jds` | Lists your job descriptions |
| POST | `/api/recruiter/jd/{jd_id}/rank-candidates` | Ranks the candidates against a job |
| GET | `/api/recruiter/jd/{jd_id}/questions/{candidate_id}` | Writes interview questions for one candidate |
| GET | `/api/recruiter/jd/{jd_id}/recommendation/{candidate_id}` | Gives a HIRE, CONSIDER or REJECT recommendation with reasons |

### Admin (admin accounts only)

| Method | Path | What it does |
|---|---|---|
| GET | `/api/admin/users` | Placeholder: returns an empty list |
| GET | `/api/admin/analytics` | Placeholder: returns an empty result |
| GET | `/api/admin/knowledge/coverage` | Shows how much reference material exists for each field and interview type |
| DELETE | `/api/admin/users/{user_id}` | Placeholder: deletes nothing |

Total: 36 endpoints (3 of them admin stubs).

---

## Folder tree

```
air-mipp/
├── .claude/skills/          Helper skills used while developing
├── .github/workflows/       ci.yml: the automatic checks on every pull request
│
├── backend/
│   ├── app/
│   │   ├── main.py          Starts the app, sets up middleware and routes
│   │   ├── api/             The endpoints: auth, candidate, recruiter, admin, health
│   │   ├── services/        The business logic behind each endpoint
│   │   ├── agents/          The AI agents
│   │   │   ├── candidate/   Resume parsing, ATS score, skill gap, learning plan, interviewer
│   │   │   ├── recruiter/   JD analysis, matching, ranking, questions, recommendation
│   │   │   └── shared/      Chat memory, interview scoring, search helper
│   │   ├── graphs/          LangGraph workflows for the candidate and recruiter flows
│   │   ├── llm/             The Groq connection, the prompt templates, the interviewer guides and the scoring rubrics
│   │   ├── registry/        The lists of role families, seniority levels and interview types
│   │   ├── skills/          The skills list and how skill names are matched
│   │   ├── rag/             Embeddings and search over the ChromaDB collections
│   │   ├── ingest/          Loads reference material into the knowledge base
│   │   ├── safety/          Checks that protect people, such as the decision-support notice
│   │   ├── mcp/             Safe gateway to outside tool servers
│   │   ├── observability/   LangSmith tracing rules
│   │   ├── middleware/      Login check, rate limit, request logging
│   │   ├── database/        Database tables, data shapes, Postgres and Redis connections
│   │   └── utils/           Small shared helpers
│   ├── alembic/             Database migrations
│   ├── scripts/             Setup scripts (create the ChromaDB collections, export a snapshot)
│   ├── evals/               Golden evaluation sets and the commands that run them
│   ├── tests/               unit/ and integration/ tests
│   ├── .env.example         Settings template (copy to .env)
│   └── requirements.txt     Python packages
│
├── frontend/                The React app, with its dev server and styling setup
│   └── src/
│       ├── auth/            Login and registration pages
│       ├── candidate/       Candidate pages: dashboard, resume upload, analysis, mock interview and feedback
│       ├── recruiter/       Recruiter pages: dashboard, candidate rankings, candidate detail
│       ├── admin/           The knowledge coverage page
│       ├── voice/           Voice consent and the record button
│       ├── i18n/            Screen text in English and Hindi, and the language menu
│       ├── shared/          Shared parts, such as the login guard and error handling
│       └── services/        The client that talks to the backend API
│
├── data/
│   ├── eval/                Results of the quality checks (not kept in git)
│   ├── snapshots/           Saved copies of the knowledge base (not kept in git)
│   ├── taxonomy/            Source lists for the skills list
│   └── uploads/             Uploaded resumes (stored locally)
│
├── docker/
│   ├── Dockerfile           How the backend image is built
│   ├── docker-compose.yml   Starts Postgres, Redis, ChromaDB and the backend
│   └── mcp-demo/            A small demo tool server for testing
│
├── docs/
│   ├── api/                 api-reference.md
│   ├── architecture/        How the main parts are designed (one page each)
│   ├── guides/              User guides for freshers, career changers, experienced people and recruiters
│   ├── mcp/                 vetting-checklist.md, vetting-log.md
│   ├── security/            skills-safety-checklist.md
│   └── attribution.md       Credits and licences for outside material
│
├── LICENSE                  MIT license
└── README.md                This file
```

---

## Learn more

| Read this | To learn about |
|---|---|
| [Guide for freshers](docs/guides/fresher.md) | Using the app with no resume and no work experience |
| [Guide for career changers](docs/guides/career-changer.md) | Moving into a new field |
| [Guide for experienced professionals](docs/guides/experienced.md) | Senior interviews, such as panel and board |
| [Guide for recruiters](docs/guides/recruiter.md) | Ranking candidates and reading a recommendation |
| [API reference](docs/api/api-reference.md) | Every endpoint and what it does |
| [Interviews for every role](docs/architecture/universal-interviews.md) | How the app handles all fields, levels and interview types |
| [Voice interviews](docs/architecture/voice.md) | How the interview gets a voice |
| [Knowledge layer](docs/architecture/knowledge-layer.md) | How the AI's reference material is stored and found |
| [MCP gateway](docs/architecture/mcp.md) | How the app connects to outside tools safely |
| [Tracing](docs/architecture/tracing.md) | How AI calls are tracked with LangSmith |
| [Evaluation](docs/architecture/evaluation.md) | How the AI is tested, and how the test sets are kept safe |
| [Skills](docs/architecture/skills.md) | The helper skills used while developing |
| [Attribution](docs/attribution.md) | Credits and licences for outside material |

All documents are in the [`docs`](docs) folder.

---

## Roadmap

| Phase | What | Status |
|---|---|---|
| 1 | Foundation and infrastructure | Done |
| 2 | RAG pipeline and vector store | Done |
| 3 | Candidate flow: core agents | Done |
| 4 | Interview coach module | Done |
| 5 | Recruiter flow | Done |
| 6 | Skills and MCP foundation | Done |
| 7 | Better knowledge for the AI, using outside sources | Done |
| 8 | Voice interviews | Done |
| 9 | Interviews and learning for all kinds of roles | In progress |
| 10 | Testing the quality of AI answers | Planned |
| 11 | Security hardening | Planned |
| 12 | Monitoring and alerts | Planned |
| 13 | Interface polish | Planned |
| 14 | Putting it online | Planned |

---

## License

Released under the [MIT License](LICENSE).