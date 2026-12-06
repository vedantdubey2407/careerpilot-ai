# CareerPilot AI: an agentic career intelligence platform

CareerPilot reads a candidate's resume, pulls real job postings from public job APIs, and ranks them with a
score you can open up and check line by line. It shows which skills are missing for a target role, builds a
learning roadmap, runs mock interviews, drafts cover letters, and tracks applications. A LangGraph assistant
coordinates specialist agents over all of this. It cites its sources and remembers what you tell it (if you
allow it).

**Status:** all 12 planned phases are implemented. See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) for what was
verified and how, including the definition-of-done checklist. Every limitation found during development is
listed there and in [Known limitations](#known-limitations).

## The problem

Students and early-career engineers spend hours on job boards and get little useful signal back. They can't
easily tell how well they fit a role, which skills are actually missing, or what to learn next. Many "AI career"
tools are thin chat wrappers that invent job listings and inflate scores. CareerPilot uses only real data:
- every posting comes from a named provider and links to the original;
- every score is a deterministic calculation you can inspect;
- every market figure states its sample size;
- AI output is checked against your resume before you see it.

## Key features

| Area | What it does |
|---|---|
| Resume intelligence | PDF/DOCX upload (OCR for scanned PDFs). Extraction uses rules, plus an optional LLM whose values are all checked against your text. Skills are linked to the project or role that shows them. Includes an explained quality score, guarded rewrites, role-tailored versions, and PDF/DOCX export |
| Job discovery | Greenhouse, Lever, Remotive and Arbeitnow connectors (verified live), plus Adzuna (implemented, not yet run with a key). Ingestion is idempotent, with cross-provider de-duplication and expiry. Search combines keyword and vector retrieval (fused with RRF) and explains each result |
| Matches | A five-part score: skills, experience, semantic fit, location, preferences. Weights are configurable. Every score opens into its full calculation. Saved/applied/dismissed feedback changes later rankings |
| Skill gaps and roadmaps | Compares your profile with what postings for a role ask for, with the sample size shown. Builds an editable week-by-week roadmap |
| Assistant | A LangGraph orchestrator routes each question to the specialists it needs, each with real tools over your data. Answers stream with the steps shown and cite sources as [S1]. Actions such as saving a job need your approval |
| Memory | Opt-in. Stated preferences are kept with the words they came from, used in matches, and editable or deletable |
| Interviews | Questions grounded in your resume and target role. Answers are scored against a rubric with reasons. Improved answers are checked to add nothing you didn't say |
| Documents | Cover letters, follow-ups and outreach drafts, fact-checked against your resume and the posting. Exports to PDF/DOCX |
| Applications | A tracker with status history and reminders, kept in sync with match feedback |
| Analytics | Your real activity, plus AI usage (calls, latency, tokens, failures) per feature |

## Screenshots

Captured from the running app (`frontend/screenshots/capture.spec.ts`). These captures used the labelled sample postings
and the test-only scripted model, because the capture machine had no network access to job APIs or a real model.
With real providers configured, the same screens show live postings and model output.

| Matches: every score opens into its calculation | Assistant: steps, result cards, citations |
|---|---|
| ![Matches](docs/screenshots/matches.png) | ![Assistant](docs/screenshots/assistant.png) |
| Skill gaps for a target role | Roadmap built from the gaps |
| ![Skill gaps](docs/screenshots/skill-gaps.png) | ![Roadmap](docs/screenshots/roadmap.png) |
| Mock interview with rubric scoring | Application tracker |
| ![Interview](docs/screenshots/interview.png) | ![Applications](docs/screenshots/applications.png) |
| Resume review | Analytics |
| ![Resume review](docs/screenshots/resume-review.png) | ![Analytics](docs/screenshots/analytics.png) |
| Dashboard | Dashboard (dark) |
| ![Dashboard](docs/screenshots/dashboard-light.png) | ![Dashboard dark](docs/screenshots/dashboard-dark.png) |

## Architecture

```mermaid
flowchart LR
  UI[Next.js app] -->|/api/v1 proxy, REST + SSE| API[FastAPI]
  API --> SVC[Services]
  API --> AG[LangGraph orchestrator]
  AG --> SPEC[Specialist agents] --> TOOLS[Typed tools] --> SVC
  SVC --> PG[(PostgreSQL + pgvector)]
  SVC --> R[(Redis)]
  SVC --> OBJ[(Files: disk or S3)]
  SVC --> LLM[LLM provider<br/>OpenRouter / OpenAI-compatible]
  W[arq worker] --> SVC
  W --> JOBS[Job providers]
```

It's a modular monolith with a background worker:
- API routes, services, repositories and agents live in separate layers.
- Agents reach data only through typed tools that call the same services as the API, so the assistant can
  never see or change anything the user couldn't.

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/AI_ARCHITECTURE.md](docs/AI_ARCHITECTURE.md).

## System workflow

```mermaid
flowchart TD
  A[Register and onboard:<br/>target roles, locations, work modes] --> B[Upload resume]
  B --> C[Extract text, OCR if scanned] --> D[Parse: rules + optional LLM, every value checked against the text]
  D --> E[Profile you can correct] --> F[Profile embedding]
  J[Worker: ingest postings every few hours] --> K[Normalise, de-duplicate, embed]
  F & K --> M[Matches: candidate pool by vector + keyword, deterministic five-part score]
  M --> G[Skill gaps vs postings for the role] --> RM[Roadmap]
  M --> T[Tracker and documents]
  E --> I[Mock interviews]
  M & G & T & I --> AS[Assistant: orchestrator routes to specialists, which use tools over all of the above]
```

## Technology stack

- **Frontend:** Next.js 15 (App Router, standalone), React 19, TypeScript (strict), Tailwind, Radix/shadcn
  primitives, TanStack Query, React Hook Form + Zod. Charts are a small accessible SVG kit (`components/analytics`).
- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, arq (Redis queue).
- **AI:** LangGraph (Postgres checkpointer), OpenRouter or any OpenAI-compatible endpoint, fastembed
  (all-MiniLM-L6-v2, ONNX, local), RAG on pgvector.
- **Data:** PostgreSQL 16 + pgvector (HNSW), Redis 7, local disk or S3-compatible storage.
- **Quality:** pytest (coverage gate 80%), ruff, mypy, Playwright (E2E, mobile, axe accessibility), pip-audit,
  npm audit, GitHub Actions (backend, frontend, Docker).

## Installation and local setup

Requirements: Docker Desktop (or Docker Engine with Compose v2) and Git.

```bash
git clone https://github.com/vedantdubey2407/careerpilot-ai.git
cd careerpilot-ai
cp .env.example .env          # on Windows cmd: copy .env.example .env
docker compose up --build
```

- App: http://localhost:3000
- API docs (Swagger): http://localhost:8000/docs
- Readiness and integration status: http://localhost:8000/ready

Compose starts:
- Postgres with pgvector, and Redis;
- a one-off migration container (`alembic upgrade head`);
- the backend, the worker and the frontend.

The first match refresh downloads the embedding model (~90 MB) into a volume.

Load postings (after setting at least one provider in `.env`):

```bash
docker compose exec backend python -m app.cli ingest
```

Running without Docker (Python 3.12, Node 22, local Postgres with pgvector, Redis): see "How to run" in
[DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md).

## Environment configuration

Everything is configured through environment variables. [.env.example](.env.example) lists every setting
with comments. No model, provider or key is hardcoded. The minimum for a useful local setup:

| Setting | Why |
|---|---|
| `SECRET_KEY`, `JWT_SECRET_KEY` | Signing keys (any long random string) |
| `LLM_PROVIDER`, `OPENROUTER_API_KEY` (or `LLM_API_KEY` + `LLM_BASE_URL`), `LLM_MODEL` | Assistant, interview scoring, documents, AI resume parsing. Use a model with tool calling |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` and/or `GREENHOUSE_BOARDS`, `LEVER_COMPANIES`, `REMOTIVE_ENABLED`, `ARBEITNOW_ENABLED` | Real postings |
| `DEMO_JOBS_ENABLED=true` | Optional: 14 invented postings, labelled "Sample" everywhere, for trying the app with no provider keys. Refused in production |

Without an AI key the app still works: parsing uses rules and roadmaps use templates. The features that need
a model say so instead of failing silently. `/ready` and the Settings page show what's configured. Every external
service and its limits: [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md).

## Database setup

Migrations create everything, including the `vector` extension and HNSW indexes:
- With Docker, the `migrate` service runs them on every start.
- Manually: `cd backend && alembic upgrade head`.

Tables, relationships, indexes and the user-isolation rules: [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md).

## API documentation

- Interactive OpenAPI docs at `/docs`.
- Endpoint reference with examples, error format, rate limits and streaming events:
  [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md).

All routes are under `/api/v1` and require a bearer token, except auth and health. Every resource is
scoped to its owner; a test walks every route to check this.

## AI architecture

[docs/AI_ARCHITECTURE.md](docs/AI_ARCHITECTURE.md) covers:
- **LLM client:** provider-agnostic, with JSON schema validation and repair, retries, a fallback model, and usage
  logging.
- **Resume pipeline:** extraction, then rule and LLM parsing, then grounding checks.
- **Retrieval:** hybrid search with reciprocal-rank fusion.
- **Scoring:** the deterministic match formula and its weights.
- **Assistant:** the LangGraph orchestrator, specialists, tools, approvals and the citation contract.
- **Memory:** extraction, consent, provenance and supersession.
- **Fact checks:** integrity checks for rewrites, interview answers and documents.

## Evaluation methodology

[docs/EVALUATION.md](docs/EVALUATION.md) has every evaluation with its dataset, metric, method and results.

| Evaluation | Data | Result (real embedding model unless noted) |
|---|---|---|
| Job search retrieval | 13 graded queries, 14 postings | NDCG@5: hybrid 0.942, semantic 0.953, keyword 0.807; hybrid recall@5 0.981 |
| Match ranking | 6 graded personas | NDCG@5 0.981; beats every single signal; tuned weights lose on held-out personas |
| Agent routing | 24 labelled requests | Model router (free Nemotron): recall 1.000, exact set 0.917 |
| RAG answers | 12 answerable + 3 unanswerable questions | hit@4 1.000; citation validity 1.000; 0 unsupported numbers |
| Resume parsing | 8 synthetic resumes, rules only | All fields 1.0 except skills F1 0.981 (in-sample, after fixes) |
| Performance | 4,856 real postings, owner's machine | API reads 5.6 to 29.4 ms median; match refresh 0.4 s warm, 3.4 s cold |

These numbers come from small, mostly synthetic datasets. They show the pipeline behaves as designed. They
are not a claim of accuracy on arbitrary real resumes. Real-model evaluations are run separately with your own
key (commands in EVALUATION.md).

## Deployment

[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) covers:
- **One server:** `docker-compose.prod.yml` with automatic HTTPS (Caddy) and a private network for everything else.
- **Managed services:** Vercel, Render/Railway/Fly, Neon/Supabase, Upstash, S3/R2.

It also has the environment checklist, backups, monitoring, scaling and upgrades. In production the backend refuses to start with weak
secrets, `*` CORS or sample data enabled.

## Known limitations

- **Job coverage** is whatever the connected APIs publish. LinkedIn and Naukri have no public API and are not
  scraped, so many Indian postings are missing. Adzuna returns only description snippets, so some skills
  can't be detected. Market statistics describe the collected postings, never the whole market.
- **Free models:** OpenRouter's free models allow about 50 requests a day. One assistant answer uses several
  calls, so the quota runs out quickly; you then get a fallback answer built from tool results. Smaller
  models route and call tools less reliably.
- **Fact checks are lexical.** They catch new numbers, skills, names and promises, but not every
  paraphrased misstatement. Generated documents are drafts to review.
- **Embeddings:** a small English model; weaker on long or non-English text.
- **Evaluation datasets are small and synthetic.** Real-model evaluation depends on your quota.
- **Scores are guidance, not predictions.** CareerPilot never claims a hiring probability or readiness
  percentage. It never applies to jobs or contacts anyone on your behalf.
- Single-language UI (English); no email delivery for reminders (they show in the app).

## Future enhancements

- Email or push delivery for application reminders
- More providers where terms allow (for example, more ATS boards; partner APIs for Indian job sites)
- A cross-encoder re-ranker evaluated against the current score, and a larger labelled ranking set
- Larger or multilingual embedding models, switchable with a re-embed migration
- Calendar export for roadmap milestones and interview practice
- Team or placement-cell views with consent-based sharing

## Project documents

| Document | Contents |
|---|---|
| [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) | What's done and verified, phase by phase; definition of done |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Layers, request flow, auth, background work, frontend |
| [docs/AI_ARCHITECTURE.md](docs/AI_ARCHITECTURE.md) | LLM layer, parsing, retrieval, scoring, agents, memory |
| [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) | Tables, indexes, isolation |
| [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) | Endpoints, errors, limits, streaming |
| [docs/EVALUATION.md](docs/EVALUATION.md) | Methods, datasets, results |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Production setups and operations |
| [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md) | External services and their limits |
