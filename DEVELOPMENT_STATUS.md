# Development Status

Last updated: 2026-12-04. Current phase: **Phase 4 complete. Next: Phase 5 (job discovery and semantic search).**

This file is the source of truth for what is actually implemented and verified. Nothing is listed
as done unless it was run.

## Phase status

| Phase | Scope | Status |
|---|---|---|
| 1 | Repo inspection, structure, architecture plan, DB design | ✅ Done (repo was empty) |
| 2 | FastAPI, Postgres+pgvector, Redis, SQLAlchemy, Alembic, auth, Compose, health | ✅ Done — see verification |
| 3 | Next.js frontend foundation, auth screens, layout, dashboard shell, API client | ✅ Done (see verification) |
| 4 | Resume intelligence (upload, extraction, LLM parsing, analysis, versions) | ✅ Done (see verification) |
| 5 | Job providers, ingestion, normalization, embeddings, hybrid search | ⏳ Next |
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

## Phase 4 — verified

What was built (details in `docs/AI_ARCHITECTURE.md`, endpoints in `docs/API_DOCUMENTATION.md`):
- **Upload and storage:** content-sniffed PDF/DOCX validation (magic bytes, size, page cap, encrypted PDFs,
  macro documents, zip-bomb guard). Local and S3-compatible storage behind one interface; keys are server-generated.
- **Extraction:** pypdf / python-docx, with scanned-PDF detection and a working OCR fallback (pypdfium2 + tesseract).
- **Parsing:** a rule parser, plus a provider-agnostic LLM extractor (OpenRouter / any OpenAI-compatible API)
  with schema validation, one repair attempt, retries and a fallback model. Every LLM value is grounded
  against the source text; anything not found is dropped and shown to the user. Results come with
  per-field confidence and a list of missing fields.
- **Skills:** a curated 188-skill taxonomy with evidence per skill (which project or role shows it).
  Proficiency is never guessed.
- **Analysis:** a deterministic, explained rubric with seven categories, weak-bullet detection with reasons,
  and role keyword coverage worded as "not mentioned".
- **Rewrites:** bullet and summary rewrites, plus tailored role versions, behind an integrity guard (no
  new numbers, skills, names or placeholders). Blocked rewrites are retried once, then reported.
- **Versions and export:** versioned results, a before/after change list for tailored versions, PDF and
  DOCX export (bundled DejaVu font for Unicode names).
- **Profile:** candidate profile and skills synced from the main resume. User corrections persist across re-processing.
- **Background work:** arq worker (`TASK_MODE=queue`, used by Compose) or inline processing; the UI polls.
- **Frontend:** Resume page (upload, versions, review, extracted details, corrections, export, delete,
  tailor). The dashboard's resume step and skills are now live.

Verification:
- **Backend pytest: 69 passed.** Covers validation and attack files, extraction accuracy against a fictional
  fixture (field-level checks, skill recall ≥ 95% and no unexpected skills, on both PDF and DOCX), the OCR
  path with real tesseract, taxonomy false positives, LLM repair/fallback/no-retry-on-401, prompt
  delimiting, grounding drops hallucinations, deterministic analysis, integrity guard cases, the API flow,
  cross-user 404s on all 8 resume endpoints, export round-trip, corrections surviving re-processing,
  storage deletion, and queue mode enqueuing and processing via the worker function.
  The LLM is faked with `httpx.MockTransport` in tests only.
- **Playwright: 11 passed** (4 new): PDF upload → explained review → extracted details → dashboard and
  skills updated; DOCX upload and .txt rejection; corrections persist; PDF export download and delete.
- `ruff`, `ruff format`, `mypy`, `tsc`, `eslint`, `prettier` and `next build` are all clean.
- **AI-on UI checked manually** against a throwaway local OpenAI-compatible stub (not committed): an
  honest rewrite with a follow-up question, a blocked rewrite ("Adds numbers that aren't in the
  original: 12000, 15"), a tailored version with a before/after list, and an LLM-suggested "Kubernetes"
  dropped as ungrounded. Screenshot: `docs/screenshots/resume-tailored-version.png` (stub output).
- Fixes found during verification: `C/C++` lost the C++ match; the grade regex read "2026 CGPA" as
  "26 CGPA"; a register→onboarding redirect race; the education line had a leading comma; stale
  confidence labels on generated versions.

**CI:** both workflows passed on GitHub for `ea75a09` (backend tests including OCR, and the frontend build plus Playwright against a live backend). Two problems were fixed on the way: an over-broad `.gitignore` rule (`storage/`) had excluded the `app/integrations/storage` source package from the repo, and a test was flaky because of a time-dependent PDF fixture.

**Not verified:** extraction quality with a real hosted LLM (no API key here). Set `LLM_PROVIDER`,
`LLM_API_KEY` and `LLM_MODEL`, then use "Read again" on a resume to compare. Docker image builds are still
unverified locally (no daemon); CI covers the code paths.

## Known gaps carried forward

- Profile corrections cover contact details, summary and skills. Structured editing of individual
  education, experience and project entries is available via `PATCH /profile/candidate`, but there's no
  UI form for it yet.
- `total_experience_months` isn't computed yet (Phase 6 needs it for experience scoring).
- An anonymous page load makes one refresh call that returns 401 (expected, but it shows in the browser console).
- Account deletion endpoint and UI: planned with the memory and privacy work (Phase 7).
- Candidate and resume-section embeddings are created in Phase 5 alongside job embeddings.

## Next steps (Phase 5: job discovery and semantic search)

1. Check each provider's current API, auth, rate limits and terms (Adzuna, Remotive, Arbeitnow, Greenhouse
   and Lever public boards), then build a provider interface with timeouts and error isolation.
2. Normalise postings (work mode, employment type, experience level and years, salary, location), extract
   required and preferred skills with the taxonomy, run cross-provider dedupe, and detect expired postings.
   Ingestion must be idempotent.
3. Embedding service (sentence-transformers, configurable, model and dimension tracked, re-embed job),
   embeddings for jobs, the candidate profile and resume sections.
4. Hybrid search: pgvector HNSW cosine plus Postgres full-text with tunable fusion, metadata filters, and
   natural-language query parsing into structured criteria.
5. Job search and job detail pages, with source links and posting dates; an explicitly labelled demo
   dataset only when `DEMO_JOBS_ENABLED`.

## How to run what exists

```bash
docker compose up --build          # db, redis, migrate, backend, worker, frontend (http://localhost:3000)
# or, without Docker:
cd backend && pip install -r requirements-dev.txt
export DATABASE_URL=postgresql+asyncpg://careerpilot:careerpilot@localhost:5432/careerpilot
alembic upgrade head && uvicorn app.main:app --reload
pytest -q                           # needs careerpilot_test DB + Redis

cd frontend && npm ci
BACKEND_INTERNAL_URL=http://localhost:8000 npm run dev      # http://localhost:3000
npm run build && npx playwright test                         # E2E; needs the backend running
```
