# Architecture

## Principles

- **Modular monolith.** One FastAPI service plus background workers. No microservices until a real scaling need appears.
- **Strict layering.** `api/` (HTTP only) → `services/` (business logic) → `repositories/` (DB access) → `models/`.
  Agents in `agents/` and `workflows/` call **services through tools**. They never touch the DB or HTTP directly.
- **Deterministic where possible.** Scoring, ranking, dedupe and skill matching are plain algorithms.
  LLMs handle extraction, rewriting, question generation and explanation, and every structured
  LLM output is validated against a Pydantic model.
- **Honest integrations.** Each external provider sits behind an interface. If one isn't configured,
  it reports that it isn't. It never returns made-up data.

## Backend layout

```
backend/app/
  main.py            app factory, middleware, routers
  config.py          pydantic-settings; all providers/models/secrets from env
  api/<domain>/      FastAPI routers (thin)
  services/          business logic (auth, resume, ranking, rag, memory ...)
  repositories/      SQLAlchemy queries, always scoped by user_id
  models/            ORM models (one module per domain)
  schemas/           Pydantic request/response models
  agents/ workflows/ LangGraph graphs, nodes, tools
  integrations/      llm/, jobs/, storage/ provider adapters
  middleware/        request context, rate limiting
  core/              security, errors, redis
  utils/             logging (with redaction)
```

## Request flow

```mermaid
sequenceDiagram
  participant C as Client
  participant M as Middleware (request-id, CORS, rate limit)
  participant R as Router
  participant D as Deps (auth -> CurrentUser, DB session)
  participant S as Service
  participant P as Repository
  C->>M: HTTP request
  M->>R: dispatch
  R->>D: resolve user from Bearer JWT
  R->>S: call with user
  S->>P: user-scoped queries
  P-->>S: rows
  S-->>R: domain result
  R-->>C: Pydantic response / {"error": {...}} envelope
```

## Authentication

```mermaid
flowchart TD
  L[POST /auth/login] --> A[access JWT 15m] & RT[refresh token, opaque, 14d]
  RT -->|SHA-256 hash stored| DB[(refresh_tokens, family_id)]
  RF[POST /auth/refresh] -->|valid, unrevoked| ROT[revoke old, issue new in same family]
  RF -->|already revoked| THEFT[revoke entire family -> 401 refresh_reuse]
```

## System context

```mermaid
flowchart TB
  subgraph Public
    B[Browser]
  end
  subgraph Private network
    F[Next.js frontend<br/>pages + /api/v1 proxy]
    A[FastAPI backend]
    W[arq worker]
    PG[(PostgreSQL + pgvector<br/>data, vectors, LangGraph checkpoints)]
    R[(Redis<br/>queue, rate limits, locks)]
    S[(Files<br/>volume or S3)]
  end
  B -->|HTTPS| F --> A
  A --> PG & R & S
  W --> PG & R & S
  A -.-> LLM[AI provider]
  W -.-> JP[Job providers]
  A -.-> EM[Embedding model<br/>local ONNX]
  W -.-> EM
```

The browser only ever talks to the frontend. The refresh cookie is first-party and the backend has no public
port (see [DEPLOYMENT.md](DEPLOYMENT.md)).

## Background work

```mermaid
sequenceDiagram
  participant U as User
  participant A as API
  participant Q as Redis (arq)
  participant W as Worker
  participant DB as Postgres
  U->>A: POST /resume/upload (file)
  A->>DB: resume row, status=uploaded
  A->>Q: enqueue process_resume
  A-->>U: 201 + resume id
  W->>Q: take job
  W->>DB: processing → extract, parse, check, embed → parsed (or failed, with a reason)
  U->>A: GET resume status (polls)
  Note over W: cron: ingest_jobs every INGEST_SCHEDULE_HOURS<br/>fetch → normalise → dedupe → embed → expire
```

`TASK_MODE=inline` runs the same functions in-process for tests and single-process development. Jobs are
idempotent, so a retried job can't duplicate data.

## Assistant request

```mermaid
sequenceDiagram
  participant U as User
  participant A as /career/chat (SSE)
  participant O as Orchestrator (LangGraph)
  participant S as Specialist agent
  participant T as Tools → services
  U->>A: message
  A->>O: run thread (Redis lock: one answer per conversation at a time)
  O->>O: route: which specialists are needed
  loop each specialist
    O->>S: task + context
    S->>T: tool calls (user-scoped)
    T-->>S: results + source ids
    A-->>U: step events
  end
  O->>O: compose answer, check citations against sources
  A-->>U: answer, cards, sources
  Note over O,T: write actions (save job) pause for approval and resume on the user's answer
```

## Observability

- **Request logs:** JSON lines with request id, route, status and latency. Secrets, emails and phone numbers
  are redacted.
- **`llm_calls`:** one row per provider request, holding metadata only (feature, model, outcome, latency, tokens).
  Feeds the AI usage page and `python -m app.cli usage`.
- **`agent_traces`:** each assistant step, with its tool, duration and outcome.
- **`recommendation_runs`:** each match refresh (postings scored and kept, average and top score). The refresh
  response also returns timings per stage (`timings_ms`).
- **`ingestion_runs`:** each provider fetch, with counts and errors.

## Memory vs checkpointing

- **LangGraph checkpoints** (Postgres saver, its own tables) hold short-term workflow and thread state.
- **`agent_memories`** holds durable, user-editable facts with provenance, confidence, validity
  windows and supersession. These are kept separate on purpose.
- **Redis** holds caches and ephemeral session state, always keyed by user.

## Frontend

```
frontend/
  app/(auth)/        login, register (redirect away if already signed in)
  app/(app)/         authenticated shell: sidebar layout + route guard (also enforces onboarding)
  app/onboarding/    three-step setup
  app/api/v1/[...path]/route.ts   same-origin proxy to FastAPI (runtime BACKEND_INTERNAL_URL)
  components/ui/     shadcn/ui primitives (Radix)
  lib/api/client.ts  fetch wrapper: in-memory access token, single-flight refresh, typed ApiError
  lib/auth.tsx       session restore on load, login/register/logout
  hooks/             TanStack Query hooks per resource
  lib/nav.ts         navigation (label, icon, description per page)
  components/analytics/  accessible SVG chart kit (tooltips, "Show as table")
  screenshots/       Playwright script that captures docs/screenshots (not run in CI)
```

Design tokens: ink `#14213D`, paper `#F6F8FB`, route blue `#2F5BEA`, signal amber `#F2A900` (reserved for
scores and progress), moss/rust for matched/missing. Type: Barlow Condensed (display, numbers) and
IBM Plex Sans (body), self-hosted via Fontsource, so builds need no network font fetch.
