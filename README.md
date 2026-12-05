# CareerPilot AI — Agentic Career Intelligence Platform

CareerPilot AI reads a candidate's resume, pulls real job postings from legitimate providers,
scores fit with explainable, deterministic ranking plus semantic search, finds skill gaps, builds
learning roadmaps, runs mock interviews, and tracks applications. LangGraph agents coordinate the
work, and the candidate's memory persists across sessions.

> **Status:** under active development. See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md)
> for what is implemented and verified right now. Features not listed there as done are not done.

## Problem

Students and early-career engineers spend hours on job boards and get little useful signal back.
They can't easily tell how well they fit a role, which skills are actually missing, or what to
learn next. Most "AI career" tools are thin chat wrappers that invent jobs and inflate scores.
CareerPilot uses only real data and shows how each score was calculated.

## Architecture

```mermaid
flowchart LR
  UI[Next.js app] -->|REST + SSE| API[FastAPI]
  API --> SVC[Services]
  API --> AG[LangGraph orchestrator]
  AG --> TOOLS[Agent tools] --> SVC
  SVC --> PG[(PostgreSQL + pgvector)]
  SVC --> R[(Redis)]
  SVC --> OBJ[(Object storage)]
  SVC --> LLM[LLM provider<br/>OpenRouter / OpenAI-compatible]
  SVC --> JOBS[Job providers<br/>Adzuna · Remotive · Arbeitnow · Greenhouse · Lever]
```

A modular monolith with background workers. API routes, business services, agent workflows and
repositories live in separate modules (see `docs/ARCHITECTURE.md`).

## Tech stack

**Frontend:** Next.js (App Router), React, TypeScript strict, Tailwind, shadcn/ui, Recharts, TanStack Query, React Hook Form, Zod
**Backend:** Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic
**AI:** LangGraph, LangChain integrations, configurable LLM provider, Sentence Transformers, RAG on pgvector
**Data:** PostgreSQL 16 + pgvector (HNSW), Redis, S3-compatible object storage
**Infra:** Docker, Docker Compose, GitHub Actions, Pytest, Playwright

## Quick start

```bash
cp .env.example .env   # set JWT_SECRET_KEY and SECRET_KEY at minimum
docker compose up --build
# App:  http://localhost:3000
# API:  http://localhost:8000/docs
# Ready check (reports which integrations are configured): http://localhost:8000/ready
```

Without Docker, see "How to run" in DEVELOPMENT_STATUS.md.

## Configuration

Everything goes through environment variables; see [.env.example](.env.example). No model name,
provider or key is hardcoded. For the assistant, set `LLM_PROVIDER=openrouter`, `OPENROUTER_API_KEY` and
`LLM_MODEL` (a model that supports tool calling), or any OpenAI-compatible endpoint via `LLM_BASE_URL`. If an integration isn't configured, the app says so. It never fakes
results: `/ready` reports configuration status for each integration.

## What works today

- Account, onboarding, preferences, dashboard
- **Resume intelligence:** PDF/DOCX upload (with OCR for scanned PDFs), rule-based and optional LLM
  extraction with every AI value checked against your text, skills linked to the project or role that
  shows them, an explained quality score, guarded AI rewrites, role-tailored versions, PDF/DOCX export.
- **Job discovery:** connectors for Remotive, Arbeitnow, Greenhouse, Lever and Adzuna (each provider's
  terms honoured), idempotent ingestion with de-duplication and expiry, and natural-language search
  combining keyword and semantic retrieval with an explanation per result. Provider APIs and the
  embedding model have been checked live, and a live ingest of 4,404 postings has been run.
- **Matches:** jobs ranked by a deterministic, configurable five-part score (skills, experience,
  semantic fit, location, preferences). Every score opens into its full calculation down to each skill,
  and saved / applied / dismissed feedback changes later rankings. Evaluated with NDCG@k on labelled
  personas (docs/EVALUATION.md).
- **Assistant:** a LangGraph orchestrator routes each question to only the specialists it needs (resume,
  job discovery, matching, skill gaps, career coach, interviews, applications), each with real tools over
  your data. Answers stream live with each step shown, cite your resume and saved postings as [S1]…, and
  say when something isn't there. Saving a job asks for approval first. Needs an LLM key (OpenRouter or
  any OpenAI-compatible endpoint).
- **Memory:** with your consent, stated preferences ("remote backend roles or Bangalore") are remembered
  with the words they came from, used in matches, and can be edited or deleted on the Memory page.

See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) for the full, verified list.

## Security highlights (implemented)

- Argon2id password hashing; short-lived JWT access tokens
- Opaque rotating refresh tokens stored as hashes, with reuse detection that revokes the whole token family
- httpOnly refresh cookie; Redis-backed rate limits (stricter on auth)
- Per-user ownership checks; cross-user isolation covered by tests
- Structured JSON logs with redaction of secrets, emails and phone numbers
- Refuses to boot in production with default secrets
- Uploads are validated by content (not extension), with zip-bomb, macro and encrypted-PDF checks; files sit in private storage under server-generated keys
- Resume text is passed to LLMs as delimited untrusted data; LLM output is schema-validated and grounded

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/AI_ARCHITECTURE.md](docs/AI_ARCHITECTURE.md): LLM abstraction, grounding, resume pipeline, rubric
- [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md)
- [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md)
- Evaluation and deployment docs are added as those phases land.

## Screenshots

| Landing | Dashboard |
|---|---|
| ![Landing page](docs/screenshots/landing.png) | ![Dashboard](docs/screenshots/dashboard-light.png) |
| Onboarding | Dashboard (dark) |
| ![Onboarding](docs/screenshots/onboarding.png) | ![Dashboard dark](docs/screenshots/dashboard-dark.png) |
| Resume review | Tailored version (captured with a local stub LLM) |
| ![Resume review](docs/screenshots/resume-review.png) | ![Tailored version](docs/screenshots/resume-tailored-version.png) |
| Job search (sample data) | Job detail (sample data) |
| ![Job search](docs/screenshots/job-search.png) | ![Job detail](docs/screenshots/job-detail.png) |

## Known limitations

See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) → "Known deviations" and "External integrations".
