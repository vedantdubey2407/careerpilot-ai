# Development Status

Last updated: 2026-12-04 · Current phase: **Phase 2 complete → next: Phase 3 (frontend foundation)**

This file is the source of truth for what is actually implemented and verified. Nothing is listed
as done unless it was run.

## Phase status

| Phase | Scope | Status |
|---|---|---|
| 1 | Repo inspection, structure, architecture plan, DB design | ✅ Done (repo was empty) |
| 2 | FastAPI, Postgres+pgvector, Redis, SQLAlchemy, Alembic, auth, Compose, health | ✅ Done — see verification |
| 3 | Next.js frontend foundation, auth screens, layout, dashboard shell, API client | ⏳ Next |
| 4 | Resume intelligence (upload, extraction, LLM parsing, analysis, versions) | ⬜ |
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

## Next steps (Phase 3)

1. Scaffold Next.js (App Router, TS strict, Tailwind, shadcn/ui, TanStack Query, RHF + Zod).
2. API client with access token in memory + silent refresh via httpOnly cookie.
3. Landing, register, login, onboarding (writes `PATCH /profile` + `/profile/preferences`).
4. App shell (sidebar, theme toggle), dashboard with real empty states.
5. Add `frontend` service to Compose and a frontend CI job (typecheck, lint, build).

## How to run what exists

```bash
docker compose up --build          # db, redis, migrate, backend
# or, without Docker:
cd backend && pip install -r requirements-dev.txt
export DATABASE_URL=postgresql+asyncpg://careerpilot:careerpilot@localhost:5432/careerpilot
alembic upgrade head && uvicorn app.main:app --reload
pytest -q                           # needs careerpilot_test DB + Redis
```
