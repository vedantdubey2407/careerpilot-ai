# Development Status

Last updated: 2026-12-04. Current phase: **Phase 3 complete. Next: Phase 4 (resume intelligence).**

This file is the source of truth for what is actually implemented and verified. Nothing is listed
as done unless it was run.

## Phase status

| Phase | Scope | Status |
|---|---|---|
| 1 | Repo inspection, structure, architecture plan, DB design | ✅ Done (repo was empty) |
| 2 | FastAPI, Postgres+pgvector, Redis, SQLAlchemy, Alembic, auth, Compose, health | ✅ Done — see verification |
| 3 | Next.js frontend foundation, auth screens, layout, dashboard shell, API client | ✅ Done (see verification) |
| 4 | Resume intelligence (upload, extraction, LLM parsing, analysis, versions) | ⏳ Next |
| 5 | Job providers, ingestion, normalization, embeddings, hybrid search | ⬜ |
| 6 | Recommendation engine, explanations, feedback | ⬜ |
| 7 | LangGraph agents, orchestrator, RAG, memory, streaming | ⬜ |
| 8 | Skill gaps, roadmaps, market insights | ⬜ |
| 9 | Interviews, application tracker, document generation | ⬜ |
| 10 | Analytics, observability, advanced features | ⬜ |
| 11 | QA: Playwright E2E, full CI | ⬜ |
| 12 | Deployment docs, evaluation reports | ⬜ |

## Phase 2 — verified

Run locally against PostgreSQL 16.15 + pgvector and Redis (no mocks):

- `alembic upgrade head` → `downgrade base` → `upgrade head` all succeed; `alembic check` reports no drift.
- All 28 tables created, including HNSW cosine indexes on `job_embeddings` and `document_chunks`,
  and a generated, GIN-indexed `tsvector` on `jobs` for keyword search.
- `pytest`: **20 passed** — registration, login, Argon2id hashing, refresh rotation, refresh-token
  reuse detection (family revocation), cookie refresh, logout, rate limiting, profile CRUD,
  preference validation, cross-user isolation, `/health`, `/ready` (DB, pgvector, Redis),
  error envelope, log redaction, production secret guard.
- `ruff check`, `ruff format --check`, `mypy app` all clean.
- `docker compose config` validates.

**Not verified:** Docker image build / `docker compose up` (no Docker daemon in the build
environment). The CI workflow runs the backend suite against `pgvector/pgvector:pg16`.

## Known deviations from the master spec (intentional, documented)

- **`agent_checkpoints` table**: not created by our migrations. LangGraph's
  `langgraph-checkpoint-postgres` saver owns and migrates its own checkpoint tables
  (`checkpoints`, `checkpoint_writes`, `checkpoint_blobs`). Alembic is configured to ignore
  `checkpoint*` tables. Added in Phase 7.
- **Extra tables**: `refresh_tokens` (server-side rotating refresh tokens) and `document_chunks`
  (RAG chunk store) were added beyond the spec's minimum list.
- **Vector dimension** is fixed at 384 in migration `0001` (default model
  `all-MiniLM-L6-v2`). Switching to a model with a different dimension requires a new migration
  plus a re-embedding job (planned in Phase 5).

## External integrations — honest status

| Integration | Status |
|---|---|
| LLM provider | Not configured. Abstraction lands in Phase 4; `/ready` reports `llm.configured=false`. |
| Embeddings | Config only. Implementation in Phase 5. |
| Job providers | Config only. Each provider's terms/rate limits to be verified before implementation in Phase 5. |
| Object storage | Config only. Local + S3-compatible adapters in Phase 4. |

## Phase 3 — verified

- Next.js 15 (App Router), TypeScript strict, Tailwind v4, shadcn/ui components (Radix), TanStack Query,
  React Hook Form + Zod, sonner toasts, next-themes (light and dark), lucide icons.
- Pages that work end to end: landing, register, login, three-step onboarding, dashboard, settings.
  The ten module pages not built yet (resume, jobs, matches, assistant, skill gaps, roadmap, interviews,
  applications, analytics, memory) show a clear "not available yet, ships in phase N" state with no sample data.
- Auth: the access token is kept in memory only. Silent refresh uses the httpOnly cookie, with a single
  in-flight refresh shared across requests. Calls go through a same-origin `/api/v1` proxy route that reads
  `BACKEND_INTERNAL_URL` at runtime.
- The dashboard shows only real data: profile, preferences, skills on record (empty for now), the live
  scoring weights and integration status from the new `GET /api/v1/system/status`.
- Checks run: `tsc --noEmit`, `eslint`, `prettier --check`, and a `next build` with standalone output, all clean.
- **Playwright: 7 passed** against the real backend and the production standalone build: register,
  onboarding, dashboard, onboarding validation, session kept across reload, sign-out, the redirect back
  after login, wrong-password error, client-side validation, settings persistence, the planned-page label,
  and the mobile nav drawer.
- Backend: **22 pytest passed**. New in this phase: `/system/status`, and the strict auth rate limit now
  applies only to login and register. Refresh used to share that limit, which would have rate-limited
  normal page reloads.
- Screenshots are in `docs/screenshots/`. They were reviewed and fixed for layout (score card, logo
  contrast in the sidebar, mobile header).

**Not verified:** `docker compose up` and the image builds (no Docker daemon in the build environment).
Both GitHub Actions workflows ran on GitHub for commit `cb2f097` and passed: `backend-ci` (lint, types,
migration round-trip, pytest) and `frontend-ci` (typecheck, lint, format, build, and Playwright against
a live backend with Postgres and Redis).

## Known gaps carried forward

- An anonymous page load makes one refresh call that returns 401 (expected, but it shows in the browser console).
- Account deletion endpoint and UI: planned with the memory and privacy work (Phase 7).
- Resume editor and job details pages arrive with their modules (Phases 4 and 5).

## Next steps (Phase 4: resume intelligence)

1. Object storage abstraction (local and S3-compatible), secure upload with type, magic-byte and size checks.
2. PDF/DOCX text extraction (pypdf / python-docx), with scanned-PDF detection and optional OCR fallback.
3. LLM provider abstraction (OpenRouter / OpenAI-compatible, env-configured model, retries, timeouts,
   fallback model) and Pydantic-validated structured extraction with confidence and missing-field reporting.
4. Deterministic analysis: completeness, ATS readability, weak bullets, repetition, missing sections,
   keyword coverage, and a transparent category-level score.
5. Resume versions, candidate profile correction UI, and the background worker for parsing.

## How to run what exists

```bash
docker compose up --build          # db, redis, migrate, backend, frontend (http://localhost:3000)
# or, without Docker:
cd backend && pip install -r requirements-dev.txt
export DATABASE_URL=postgresql+asyncpg://careerpilot:careerpilot@localhost:5432/careerpilot
alembic upgrade head && uvicorn app.main:app --reload
pytest -q                           # needs careerpilot_test DB + Redis

cd frontend && npm ci
BACKEND_INTERNAL_URL=http://localhost:8000 npm run dev      # http://localhost:3000
npm run build && npx playwright test                         # E2E; needs the backend running
```
