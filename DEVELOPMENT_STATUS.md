# Development Status

Last updated: 2026-12-07. **All 12 phases done.** The [definition of done](#definition-of-done-spec-section-29) audit
below says, item by item, how each part was verified and what is still open.

This file is the source of truth for what is actually implemented and verified. Nothing is listed
as done unless it was run.

## Phase status

| Phase | Scope | Status |
|---|---|---|
| 1 | Repo inspection, structure, architecture plan, DB design | ✅ Done (repo was empty) |
| 2 | FastAPI, Postgres+pgvector, Redis, SQLAlchemy, Alembic, auth, Compose, health | ✅ Done — see verification |
| 3 | Next.js frontend foundation, auth screens, layout, dashboard shell, API client | ✅ Done (see verification) |
| 4 | Resume intelligence (upload, extraction, LLM parsing, analysis, versions) | ✅ Done (see verification) |
| 5 | Job providers, ingestion, normalization, embeddings, hybrid search | ✅ Done (live ingest on the owner's machine; Adzuna not run live, no key) |
| 6 | Recommendation engine, explanations, feedback | ✅ Done (real-embedding eval done; refresh timed on 4,856 live postings) |
| 7 | LangGraph agents, orchestrator, RAG, memory, streaming | ✅ Done (real-model routing and RAG evals done; workflow eval with the real model pending) |
| 8 | Skill gaps, roadmaps, market insights | ✅ Done (checked on live postings by the owner) |
| 9 | Interviews, application tracker, document generation | ✅ Done (verified with a scripted model; real-model check pending) |
| 10 | Analytics, observability, advanced features | ✅ Done (verified offline) |
| 11 | QA: Playwright E2E, full CI | ✅ Done |
| 12 | Deployment, documentation, evaluation report | ✅ Done (production stack validated and built in CI; not deployed to a public server) |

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
| LLM provider | OpenRouter verified live on the owner's machine (free Nemotron 3 Ultra): routing and RAG evaluations, assistant answers with tool calling. Free-tier rate limits hit during testing and reported as such. Optional for everything except the assistant, interview scoring and documents. |
| Embeddings | fastembed MiniLM verified live (2026-12-04/05); lexical fallback for offline use. |
| Job providers | Remotive, Arbeitnow, Greenhouse, Lever verified live; 4,404 postings ingested (2026-12-05), 4,857 active by 2026-12-06. Adzuna tested with mocked responses only (no key). |
| Object storage | Local verified. S3-compatible adapter implemented; only its configuration checks are tested, it hasn't been run against a real bucket. |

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
- An anonymous page load makes one refresh call that returns 401 (expected, but it shows in the browser console).
- Account deletion endpoint and UI: planned with the memory and privacy work (Phase 7).
- Candidate and resume-section embeddings are created in Phase 5 alongside job embeddings.

## Phase 5 — live check results (2026-12-04)

Run by the project owner with `infrastructure/scripts/live_check.py` on a Windows laptop (Python 3.13.5,
httpx 0.28.1). It's read-only; it checks connectivity, field names and boards. It does **not** run the ingest.

| Check | Result |
|---|---|
| Remotive | 200 in 228 ms, 15 jobs, all expected fields present (salary is free text, e.g. `$3.5k–$5k/month`) |
| Arbeitnow | 200 in 395 ms, 300 jobs/page, `links.next` present, fields match; `created_at` is Unix seconds; `job_types` can be German (`Werkstudent`), already mapped to part-time |
| Greenhouse | 8 of 12 candidate boards live with relevant roles: groww (2), rubrik (22), databricks (60), stripe (32), gitlab (79), anthropic (47), airbnb (20), coinbase (109). razorpay, postman, browserstack: 404. figma: 0 relevant. `content` is HTML-escaped (the connector unescapes it); `company_name` and `first_published` present |
| Lever | 4 sites with relevant roles, all on the US host: cred (1), meesho (12), zeta (13), paytm (7). atlan and sprinklr: not found on either host. `salaryRange` appears on some sites (paytm, spotify, leverdemo) |
| Adzuna | Not checked (no key) |
| Embedding model | fastembed `sentence-transformers/all-MiniLM-L6-v2` downloaded (~91 MB) and loaded in 12.6 s, dim 384 (matches the schema). Cosine similarity: related pair 0.483, unrelated pair 0.051. The 0.25 floor sits between them, but one pair isn't a tuning basis |

**Contract drift:** none. All connector field names matched; no code changes needed.
The confirmed boards are now in `.env.example`.

**Windows note:** without Developer Mode, the Hugging Face cache can't create symlinks. The first
download attempt logs `WinError 1314`, then fastembed falls back and succeeds. Docker or WSL avoids this.

### Live ingest (2026-12-05, owner's machine, Docker Compose, fastembed MiniLM)

`python -m app.cli ingest` imported **4,404 active postings** with embeddings: Greenhouse 3,185 (groww 9,
rubrik 230, databricks 847, stripe 750, gitlab 231, anthropic 668, airbnb 191, coinbase 259), Arbeitnow
898, Lever 292 (cred 11, meesho 60, zeta 37, paytm 184), Remotive 15, plus the 14 labelled samples.
121 cross-source duplicates were caught. Remotive's free API returns only a small, 24-hour-delayed
sample (15 jobs across both categories); that's the provider, not the connector. The cooldown correctly
skipped a second Remotive fetch the same day.

**Real-model job search** (same day, sample-only database): semantic NDCG@5 0.953, hybrid 0.942,
recall@5 0.981 (docs/EVALUATION.md).

**First live matches exposed three scorer problems** (top 15 for the owner's profile): on-site jobs in
Berlin, Amsterdam, Belgrade, Toronto, Tokyo and Munich scored 71–80; a product-management internship with
no tracked skills scored 80.5; a lead-level "Applied AI Architect" scored 72.9 for a student. Fixed in
scoring version `match-v2`: eligibility caps for jobs abroad (45) and large seniority gaps (55), and
postings without tracked skills now score 30 on skills instead of dropping out of the formula. Also fixed
"Rubrik Job Board" → "Rubrik" (Greenhouse board names) and a frontend container healthcheck that failed
on IPv6 `localhost`. The persona evaluation is unchanged (sample postings are all in India or remote);
re-check the live top 15 after regenerating.

**Second live run (`match-v2`, samples off):** Bengaluru roles at Rubrik, GitLab and Databricks now
lead, and onsite jobs abroad left the top 15. Remote jobs limited to other countries ("UK - Remote",
"Remote - Brazil", "Remote-USA", "Remote, Canada; Remote, Poland") still scored 64–68: for a
candidate who hadn't chosen remote work, the location check returned before the country check, so the
cap never applied. Fixed: the country check now runs first and flags remote locations that name another
country or region; open ("Worldwide", "Remote") or ambiguous ("Remote-Friendly") locations are not
capped.

**For real use, set `DEMO_JOBS_ENABLED=false`:** the labelled samples are clearly marked, but they
compete with real postings in matches.

## Phase 5 — built and tested offline

- **Connectors** (`app/integrations/jobs/`) for Remotive, Arbeitnow, Greenhouse, Lever and Adzuna,
  plus a labelled sample dataset. They share one interface, with timeouts, retries (429/5xx, honouring
  Retry-After), per-scope cooldowns, request gaps, and each provider's terms encoded (Remotive's
  cooldown, link-back and attribution; Adzuna's snippet and estimate flags). See docs/API_DOCUMENTATION.md,
  "Job sources".
- **Normalisation:** HTML → safe text; work mode, job type, level and years; salary parsing; country;
  required / preferred / mentioned skills.
- **Ingestion:** idempotent upsert, cross-source de-duplication, expiry only from complete fetches or
  staleness (never from failures), provider isolation, a Redis lock, an `ingestion_runs` log, and
  embeddings only for new or changed postings. Runs from the worker cron, the admin API or
  `python -m app.cli ingest`.
- **Embeddings:** fastembed (default) / sentence-transformers / OpenAI-compatible / labelled lexical
  fallback; dimension checks; model id stored per vector; a re-embed command.
- **Search:** deterministic natural-language parsing into editable criteria; hybrid full-text +
  pgvector with weighted RRF, a similarity floor and per-hit explanations; filters; similar postings;
  graceful keyword-only fallback.
- **Evaluation harness** (P@k, R@k, MRR, NDCG@k) plus a labelled query set. The first recorded run used
  the lexical fallback (docs/EVALUATION.md).
- **UI:** Job Search (query → removable criteria chips, filters, explained results, skill overlap,
  source panel) and Job Detail (skills vs your profile, original link, similar postings). The
  dashboard's jobs step is live, and sample data is always labelled.
- Fixed along the way: list-type settings (e.g. `GREENHOUSE_BOARDS=a,b`) crashed on startup because
  pydantic-settings JSON-decoded them; semantic search padded results with unrelated postings
  (similarity floor added); an "Entry level level" chip label.

Verification (this session):
- **Backend pytest: 115 passed** (46 new): provider contracts for all 5 sources (pagination, EU
  fallback, unescaping, keys, snippet and estimate flags), HTTP retry and typed errors, normalisation
  (work mode, job type, experience, salary ×5, skill sections, dedupe), ingestion (idempotency,
  re-embed on change, cooldown, expiry vs failure, provider isolation, cross-source duplicates,
  no-embedding fallback), search API (auth, NL query, explanations, five filter types, overlap,
  detail, sources, admin-only ingest, sample-data gating, browse), query parser, config parsing,
  metrics.
- **Playwright: 14 passed** (3 new, on the labelled sample dataset): NL search → criteria chips →
  remove chips → explained results; filters plus an honest sources panel; job detail with your-skill
  overlap after a resume upload.
- ruff, mypy, tsc, eslint, prettier and next build are all clean.
- **CI:** both GitHub workflows passed for `3dcf322`. The frontend E2E job seeds the labelled sample dataset with the lexical embedder.

## Phase 6 — verified

Built and run against PostgreSQL 16 + pgvector and Redis, with the labelled sample postings and the
lexical embedder (the only offline configuration). Design: docs/AI_ARCHITECTURE.md, "Recommendations".

- **Experience:** `total_experience_months` is now computed from dated roles on resume parse and on
  profile edits (overlaps merged; internships inside a job not double counted; undated roles skipped
  and reported).
- **Scorer** (`app/services/matching/scorer.py`, version `match-v1`): pure functions for the five
  components (skills by importance and evidence, experience with fresher-safe floors, semantic,
  location, preference with feedback), configurable weights validated to sum to 1, unavailable
  components re-weighted rather than scored as zero, and a stored breakdown down to each skill.
- **Service and API:** `POST /recommendations/generate`, `GET /recommendations` (status filters),
  `GET /recommendations/{id}` (full calculation), `POST /recommendations/feedback`,
  `DELETE /recommendations/feedback/{job_id}`. Candidate pool from vector neighbours, shared skills and
  liked jobs; dismissed / not relevant postings suppressed; title+company de-duplication and a
  per-company cap; idempotent upserts. Job cards in search and detail now show your match score and
  feedback. Saving a job from search scores it into your matches.
- **Frontend:** Matches page (tabs: For you, Not reviewed, Saved, Interested, Applied, Dismissed). Each
  card shows the score, a bar built from each component's points, matched and missing skills, feedback
  buttons with undo, and "How this score was calculated" (component table, positives, concerns,
  per-skill credit). Save on search results, full feedback and match score on job detail. Dashboard
  links to Matches.
- **Evaluation:** `python -m app.evaluation.recommendation --tune` on six labelled personas × 14 sample
  postings. Full score NDCG@5 0.944, MRR 1.000, above every single-signal baseline; leave-one-out tuned
  weights did worse on held-out personas (0.935), so the defaults stay. Details and caveats in
  docs/EVALUATION.md. A CI test guards the floor.
- **Tests:** backend **154 passed** (31 scorer/experience unit tests, 7 recommendation API tests
  covering generation, explanation, idempotency, feedback suppression and filters, dismissed-company
  effect, save-from-search, isolation, no-embedding fallback, plus the ranking regression test).
  Playwright **16 passed** (new: matches need a resume; ranked matches explain themselves, save,
  dismiss, detail page). ruff, mypy, tsc, eslint, prettier, `next build` and `alembic check` clean.

**Real-model evaluation (2026-12-05, owner's machine, `bdda828`):** with fastembed MiniLM the full
score reaches NDCG@5 **0.981**, recall@5 1.000 and MRR 1.000, above every single-signal baseline
(semantic only 0.935). Leave-one-out tuned weights score 0.961 on held-out personas, so the defaults
stay. One weak spot: an unrelated entry-level role ranks second for the data-analyst persona. Details
in docs/EVALUATION.md.

**Live postings (2026-12-05):** first run on 4,404 live postings exposed jobs abroad, non-technical
roles and lead roles ranking too high; fixed in `match-v2` (see "Live ingest" above). Still to do:
regenerate on the live data and confirm the new top 15.

## Phase 7 — verified (scripted model)

Built and tested against PostgreSQL 16 + pgvector and Redis. The model's replies are scripted in tests
(`tests/fakes/openai_fake.py`) and in browser tests (`tests/fakes/fake_llm_server.py`, TEST-ONLY); the
graph, tools, checkpointer, retrieval, memory and API are real. Design: docs/AI_ARCHITECTURE.md,
"Agents, RAG and memory".

- **Orchestrator:** LangGraph `StateGraph` (route → run_agent loop → synthesize → remember) with typed
  state, conditional edges, Postgres checkpointing per conversation thread, retry policies on model
  nodes, per-specialist timeouts, failure recovery, and a keyword fallback router.
- **Seven specialists**, each its own `StateGraph` with a `ToolNode` (15 tools over the existing
  services). Only the planned specialists run. `save_job` pauses for approval with `interrupt()` and
  resumes with `Command(resume=...)`.
- **RAG:** the user's resume (by section, contact details excluded) and liked postings, lazily indexed;
  hybrid retrieval (pgvector + Postgres full text, RRF, similarity floor); answers cite [S#] and invalid
  citations are removed.
- **Memory:** consent-gated extraction with allowed keys, verbatim evidence, confidence floor,
  supersession history, user edits that extraction can't silently overwrite, delete one/all. Remembered
  job preferences are used in matching.
- **Streaming API:** `POST /career/chat` (SSE), approvals, conversation list/detail/delete; 503 without an
  AI provider; one run per conversation (Redis lock); agent traces per step.
- **Frontend:** Assistant page (live work log of specialists and tools, streamed markdown answer,
  citation chips that open their source, result cards, approval card, memory notice, next steps,
  conversation list with a mobile picker) and Memory page (consent, provenance, edit, delete, history).
- **Bugs found while building:** a "Bangalore" preference didn't match "Bengaluru" postings (synonyms
  were only looked up by their main name; fixed in the matcher); the first chat on a fresh database
  deadlocked because the checkpointer's `CREATE INDEX CONCURRENTLY` waited on the request's own open
  transaction (fixed: checkpointer set up at startup, request session closed before streaming).
- **Evaluation:** routing (keyword fallback exact-set 0.958, in-sample), RAG retrieval with the lexical
  embedder (hit@4 1.000, MRR 0.854, abstained on 1 of 3 unanswerable), heuristic faithfulness metric.
  Details and caveats in docs/EVALUATION.md.
- **Tests:** backend **221 passed** (new: 21 assistant end-to-end and routing, 7 RAG, 5 memory, 3 eval
  regressions, plus scorer synonym and remote-region cases). Playwright **19 passed** (new: multi-agent
  answer with steps, cards and citations; memory consent to Memory page and forget; approval before
  saving). ruff, mypy, tsc, eslint, prettier, `next build`, `alembic check` clean.

**Real-model routing (2026-12-06, Nemotron 3 Ultra free via OpenRouter):** exact-set 0.917, recall 1.000,
over-routed 0.083 (two requests got one extra, defensible specialist); median 5 s per routing call.

**Real-model RAG and faithfulness (2026-12-06, MiniLM + Nemotron 3 Ultra):** hit@4 0.917, MRR 0.861,
abstained on 2 of 3 unanswerable; citation validity 1.000, no unsupported numbers. Two internship
questions retrieved a saved posting before the resume; fixed with contextual chunk headers (chunker v2,
lexical MRR 0.854 → 0.917; real-model re-run: hit@4 1.000, MRR 0.903, cited-sentence support 0.750). The embedding model is now kept
in a Docker volume (`models`), so rebuilds don't download it again.

**Not verified yet:** real tool-calling behaviour end to end in the Assistant (a live conversation),
latency and cost per answer. Set `LLM_PROVIDER=openrouter`, `OPENROUTER_API_KEY`, `LLM_MODEL` (a
tool-calling model) and run both, then record the results here and in docs/EVALUATION.md.

**Not built in Phase 7:** uploading other career documents for RAG, shared learning/interview knowledge
bases, an LLM judge for faithfulness.

## Phase 8 — verified (offline)

**Built**
- `services/career/market.py`: market insights over the postings collected here (active, non-duplicate,
  demo only when enabled). Role filter = known role name and specific aliases as whole words in the title
  (generic "software engineer" excluded) or, for other roles, every meaningful word of the role; location
  filter handles Bengaluru/Bangalore etc., countries and "remote". Returns counts as "k of n postings",
  required counts, top skill pairs, cities, work modes, sources and date window. Below 20 postings the
  numbers are shown but flagged as anecdotal. Trends compare two 28-day windows (closed postings
  included) and are only reported when each window has 30+ postings; otherwise the reason is returned.
- `services/career/skill_gap.py` (`skillgap-v1`): requirements for a role = curated baseline (core 1.0,
  common 0.6) blended 50/50 with demand when the sample is sufficient, plus market-only skills above 10%
  share; for a job = its required/preferred/mentioned skills (1.0/0.6/0.3). Statuses: strong,
  intermediate, needs improvement (user's own level), not assessed (on profile, level unknown, with why:
  project/role, skills list, added by you), missing (user said they don't have it), **not mentioned**
  (not on the resume; explicitly "doesn't mean you lack it"). Gaps ranked by importance × gap factor
  (needs improvement 0.6), with priority labels, practice exercise and rough hours. Counts only; no
  readiness percentage.
- Self-assessment (`PUT /career/skills/status`): have / strong / intermediate / needs improvement /
  lack / clear. "Lack" is stored in `user_profiles.lacking_skills`, never as a candidate skill, so it
  can't be read as "has it". Clearing undoes only what this control did (a resume skill goes back to
  its resume form).
- `services/career/roadmap.py`: structure is deterministic (top gaps, ordered foundations → languages →
  data → frameworks → ML → tools → deployment, capstone at the end, hours from the catalog, schedule
  from hours/week or deadline with warnings). The AI only rewrites each milestone's wording; every
  milestone is validated (schema, no promises/percentages, project must use its skills, no skills outside
  the roadmap or the profile) and falls back to template text on failure; the reasons are stored in
  `basis.ai_notes`. Resources are curated official docs only (`catalog.py`); unknown skills get a
  named pointer without a URL. Editing, reorder, add/delete, status with completion log
  (`learning_progress`), auto complete/reopen, rescheduling on pace change, and a reassessment that only
  suggests changes.
- Migration 0004; API under `/career` (see docs/API_DOCUMENTATION.md).
- Assistant: `analyze_skill_gaps`, `get_market_insights`, `generate_learning_roadmap` (template wording,
  to stay fast), `get_my_roadmap`; Skill Gap agent and Career Coach updated; keyword routes for
  roadmap/market/milestone questions; cards for the new result types.
- Frontend: live **Skill gaps** page (role/location pickers with posting counts, ranked gaps with
  update menu, "already on your profile", market panel with sample sizes) and **Roadmap** page (create
  form, progress as milestones and hours, schedule, editable/reorderable milestones, reassess, archive,
  delete). Job detail links to "Rank these gaps" / "Plan for this posting".

**Verified**
- Backend: 242 tests pass (17 new in `tests/test_career_intel.py`: exact market counts and filters,
  small-sample flag, trend windows, statuses and self-assessment round trips, job mode, schedule
  warnings, banned wording, curated links, roadmap edit/complete/reorder/isolation, reassess, AI wording
  validation with a faked model, AI failure fallback, assistant tools, routing).
- Playwright: `e2e/career.spec.ts` (skill gaps, roadmap build/edit/reorder/tick-off, assistant-built
  roadmap) against the real backend, demo dataset and the scripted model.
- Routing dataset +4 career-intelligence items; keyword fallback exact-set 0.964 (the rules were extended
  after seeing those items, so this is a regression check, not a held-out score).

**Live check (2026-12-06, owner's machine):** 34 backend-developer postings matched (Greenhouse, Arbeitnow),
enough to weigh demand. Found and fixed: skills outside the curated baseline had their importance halved,
so Kubernetes (14 of 34 postings, second most requested) ranked below AWS (8 of 34) as "low priority";
demand now sets their importance in full. Concept skills (microservices, authentication, caching, …) got
awkward generic exercises; they now have their own. Skills with no curated link no longer read like a
link. The roadmap page now lists why milestones kept the standard wording. AI wording passed the checks
on at least one milestone (it grounded a project in one of the user's own resume projects).

**Not verified yet (rest):** market figures and gap rankings on the live posting set (4,404 postings on the
owner's machine), and real-model roadmap wording. To check: open Skill gaps for your target role, then
build a roadmap with the OpenRouter model set, and record what was rejected in `basis.ai_notes`.

**Limitations:** hour estimates are curated rough figures, not measured; the role baseline covers six
roles; trends need weeks of ingestion history before they appear; "lack" does not remove a skill that
your resume lists from matching (the resume still claims it).

## Phase 9 — verified (scripted model)

**Application tracker** (`services/applications.py`, `/applications`)
- One entry per collected job (unique constraint) and manual entries deduplicated by company + role
  (punctuation/case-insensitive; 409 `duplicate_application` with the existing id).
- Statuses saved → interested → applied → assessment → interview → offer, plus rejected and withdrawn.
  Every change appends to `status_history` (status, time, by you / from matches, optional note);
  `applied_at` is set when a job first becomes applied. Dates, recruiter name/email (validated), notes,
  outcome, follow-up date; `/applications/reminders` lists open entries with a follow-up due within N days.
- Kept in step with match feedback: saving / interested / applied on a match creates the entry or moves it
  forward (never backwards, never out of a closed state); adding a collected job in the tracker records the
  same feedback; undoing feedback removes an entry only the match created and you never touched; removing
  an entry clears its match feedback.
- Kanban page with drag and drop (and a status field for keyboard users), a detail panel, history, and a
  follow-ups strip. The assistant's `save_job` (still approval-gated) now covers every tracker status, and
  `get_application_history` reads the tracker. Nothing contacts employers or applies for you.

**Mock interviews** (`services/interviews/`, `/interviews`)
- Questions from grounded templates: HR and behavioural banks, project questions naming real resume
  projects and their technologies, experience questions naming real roles, technical questions from the
  posting's required skills or the role baseline (curated questions for 25 common skills), and posting
  questions naming its requirements. With an AI provider the questions are rewritten and each is validated
  (category, project/role must be on the resume, technical must test a listed skill, no numbers outside
  the resume or posting); failures keep the template and the reasons are shown.
- One question at a time; re-answering keeps earlier attempts. Evaluation: six criteria scored 1–5, each
  with a reason; technical criteria are not applicable to HR/behavioural answers, which are labelled
  subjective; a rubric missing its core criteria is rejected. The improved answer passes the same
  integrity check as resume rewrites (no new numbers, skills or names) or is withheld with the reasons.
  Without an AI provider: basic checks only (length, STAR parts, whether the skill comes up), unscored.
- Finishing summarises per-criterion averages, strongest/weakest, per-category averages, and the change
  since the previous finished session for the same target. History, deletion, assistant tools
  `generate_mock_interview` and `get_interview_history`.

**Documents** (`services/documents.py`, `/documents`, migration 0005)
- Cover letter, recruiter message, follow-up, interview introduction ("tell me about yourself"),
  professional summary, LinkedIn About, project description. Written only from the resume, the posting
  (description + its listed skills), the tracker entry and the user's own notes.
- Checks on every draft: numbers, skills and capitalised names must appear in those sources; no
  placeholders; no unstated promises (availability, certification, relocation). Skills from the posting
  that the resume lacks are a warning ("make sure it reads as interest"). A failing draft gets one rewrite
  with the problems listed; if it still fails it's saved marked "needs review" with the problems shown.
- Edit (marked as edited; checks then belong to the user), PDF and Word export, copy, delete. Links from
  each tracker entry ("Draft a cover letter", "Draft a follow-up"). Role-specific resumes stay in the
  Resume module (tailored versions with PDF/DOCX export). Assistant tool `draft_document`; keyword routes
  for cover letters, follow-ups and outreach.

**Verified:** backend 255 tests (tracker CRUD/history/dedupe/reminders/feedback sync/isolation; interview
templates, AI question validation, rubric validation, integrity-withheld rewrites, comparison across
sessions; document checks, rewrite-on-failure, needs-review, export bytes, isolation). Playwright 26
(board drag-and-drop and edits, interview answer/retry/finish/history, document draft/edit/export,
approval → tracker). Routing keyword fallback unchanged at 0.964 on the 28-item set.

**Not verified yet:** the real model's interview questions, rubric scores and document drafts. To check:
run a 3-question interview and draft one cover letter with your OpenRouter model, and note anything the
checks rejected (shown on each page).

**Limitations:** the fact checks are lexical (numbers, known skills, capitalised names); they can't tell
whether a sentence misstates something that is in the resume, so drafts still need reading. Interview
scores are an AI judgement against a rubric, not a measurement. No calendar integration or email sending.

## Phase 10 — verified (offline)

**Analytics** (`services/analytics.py`, `GET /analytics?weeks=`, Analytics page)
- Totals: postings collected (active, visible), your matches and strong matches (75+), tracked, applied,
  interviews, offers. "Applied" / "interview" / "offer" count entries that ever reached that stage (from
  `status_history`), so a later rejection doesn't erase an interview.
- Conversion as "k of n" (tracked → applied, applied → interview, interview → offer); no rate is shown
  without a denominator.
- Charts: applications added/applied per week, status distribution, skill demand for your target role
  (postings that ask for each skill, marked on-profile or not, with the sample size and caveat), matches
  by role (average score) and by posting category, match quality across refreshes (new
  `recommendation_runs` table, one row per generation), interview scores per finished session, milestones
  completed per week, and weekly activity. Every chart has a hover tooltip and a table view; colours are
  two validated chart tokens (CVD-separated, contrast-checked for light and dark). Each section has an
  empty state that says what to do.
- Roadmaps now tie back into matching (spec 17C "update recommendations"): completing a milestone offers,
  without doing it automatically, to add its skills to your profile as "still building".

**AI observability**
- New `llm_calls` table: one row per provider request (feature, model, ok/failed, error category, latency,
  tokens). No prompt, completion or resume text. Features: resume reading, resume rewrites, assistant
  routing, memory, roadmap wording, interview questions/scoring, documents, evaluation runs. The user is
  taken from the request (or the resume's owner in the background job). Assistant specialist steps and
  tool calls come from the existing `agent_traces`.
- Error categories: rate limit, timeout, API key rejected, model not found, provider error, request
  rejected, invalid output, bad response.
- `GET /analytics/ai-usage` (your own), `GET /analytics/ai-usage/all` (operators in `ADMIN_EMAILS`), and
  `python -m app.cli usage --days 7` (all users, in the terminal): calls, failures by type, median and
  95th-percentile latency, tokens, and estimated cost when `LLM_COST_INPUT_PER_MTOK` /
  `LLM_COST_OUTPUT_PER_MTOK` are set (no prices are hardcoded; blank means "not configured").
- Retrieval and recommendation quality are measured by the offline evaluations (docs/EVALUATION.md) and,
  for match quality over time, by `recommendation_runs`.

**Already covered by earlier phases** (spec section 17): explainable matches (A, Phase 6), market
intelligence (B, Phase 8), goal-and-deadline planning with reassessment (C, Phase 8), feedback-driven
ranking (D, Phase 6). The optional knowledge graph (F) is not built; skills, roles, projects and resources
are related through the relational taxonomy and catalog.

**Verified:** backend 259 tests (4 new: empty states, funnel/conversion/trend from real rows, AI calls
logged with categories and no content, cost only when configured, operator-only cross-user view, CLI
report). Playwright: `e2e/analytics.spec.ts` (empty states, then real activity: totals, chart with table
view, conversion, match trend, skill demand, AI usage rows).

**Limitations:** latency is per provider request, not end-to-end page time; cost is an estimate from the
prices you configure; trends need weeks of use before they say much.

## Phase 11 — quality assurance (verified)

**What runs on every push (CI)**
- Backend: ruff lint + format, mypy, migrations up → down → up + `alembic check`, 270 tests with coverage
  (83%; the job fails below 80%), `pip-audit` on runtime dependencies.
- Frontend: `npm audit` (fails on high/critical), typecheck, lint, prettier, production build, and 31
  Playwright tests against the real backend, the demo dataset and a scripted test model.
- Docker: both production images build from their Dockerfiles; `docker compose config` validates.

**Security**
- Sign-in on every route: a test walks the whole OpenAPI schema and calls every non-public route without a
  token (all 401). New routes are covered automatically.
- Cross-user isolation: one user creates an application, roadmap, interview, document, resume and
  conversation; another user gets 404 on every read, update, delete and export of them, and empty lists.
- Account deletion (new, spec section 21): `DELETE /auth/me` with your password, and a "Delete account"
  section in Settings. Removes resume files from storage and the assistant's saved conversation state,
  then the user row; every user-owned table cascades. The test checks that no table with a `user_id`
  column still has a row for the user, the file is gone, sign-in fails, and other users are untouched.
- API security headers: `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
  `Permissions-Policy`, and `Cache-Control: no-store` on API responses (personal data). The frontend
  already sent its own.
- Dependencies: no known vulnerabilities in Python packages. Next.js bundled an old PostCSS with advisories
  (build-time only, our own CSS); pinned the fixed PostCSS with an npm override (0 vulnerabilities).
- Already in place from earlier phases and still tested: Argon2 password hashing, refresh-token rotation in
  an httpOnly cookie, rate limits, upload type/size validation, parameterised queries (SQLAlchemy), log
  redaction, untrusted-document blocks for every prompt, approval before consequential actions, memory
  consent and deletion.

**Accessibility:** axe-core (WCAG 2.1 A/AA) on the sign-in pages and all 13 app pages, in light and dark
mode; serious or critical issues fail the test. It found and we fixed: badge text contrast on the green
and red tinted badges (new `moss-ink` / `rust-ink` text tokens), and links inside sentences told apart by
colour only (now underlined). Automated checks don't replace a keyboard and screen-reader pass.

**Evaluations added** (results in docs/EVALUATION.md)
- Resume parsing (`python -m app.evaluation.resume_parsing [--model]`): 8 labelled synthetic resumes.
  It found four parser bugs, all fixed with regression tests: "MBA" matched inside "Mumbai"; one-line
  education entries kept the whole line as the institution; projects written one per line were merged;
  a name followed by a title on the same line wasn't recognised.
- Assistant workflows (`python -m app.evaluation.agents --delay 6`): 10 requests through the real
  orchestrator as a temporary user; completion, routing, tool recall, tool errors, recovery, router
  structured-output validity, latency, tokens. Verified with the scripted model only; it found one
  keyword-router fault (a "should I…" question mentioning "roles" went to job search), fixed.
- API performance (`python -m app.evaluation.performance`): with 4,014 postings, market insights, skill
  gaps and analytics recomputed the same statistics on every request (56 / 85 / 149 ms median). Computed
  statistics are now cached per role and location (not personal; reset when postings change):
  6 / 10 / 20 ms.

**Not verified yet:** the agent and resume evaluations with your real model, and the performance run on
your machine's 4,404 real postings. Commands are in docs/EVALUATION.md.

## Phase 12 — deployment and documentation (verified)

**Production setup**
- `docker-compose.prod.yml`: Caddy (automatic HTTPS) → frontend → backend. Postgres, Redis (password
  required) and the worker are on the private network, with no host ports except 80/443. Migrations run as a
  one-off service before the backend starts. `restart: unless-stopped`, graceful stop periods.
- `.env.production.example`, tracked; `.env.production` stays git-ignored. The backend now **refuses to
  start** in production with secrets under 32 characters, `*` in CORS or sample data enabled. It logs
  warnings for a non-https frontend URL, localhost CORS, local file storage or no AI provider (new test).
- CI (docker-ci) validates both compose files and builds both images.
- **Not verified:** a deployment to a real server with a domain and certificate (this environment has no
  Docker daemon or public host). The steps are in docs/DEPLOYMENT.md.

**Documentation**
- README rewritten to cover every item in spec section 26, with 10 screenshots (7 of them new, captured by
  `frontend/screenshots/capture.spec.ts` using the labelled sample postings and the scripted test model; the
  README says so).
- New: docs/DEPLOYMENT.md (one-server and managed-services setups, checklist, backups, monitoring, scaling)
  and docs/INTEGRATIONS.md (every external service, how to enable it, its limits and verification status).
- docs/ARCHITECTURE.md: system context, background work, assistant request and observability diagrams.
- docs/EVALUATION.md: summary table, live AI usage, and the list of evaluations still open.
- Corrected stale claims along the way: charts are our own SVG kit (not Recharts), embeddings use fastembed,
  Adzuna and S3 are marked as not run live.

**Checks:** backend 271 tests passed (coverage 83%), ruff and mypy clean.

## Definition of done (spec section 29)

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | Register and log in | ✅ | E2E `auth-onboarding.spec.ts`; backend auth tests (rotation, reuse detection) |
| 2 | Onboarding | ✅ | E2E; preferences validated server-side |
| 3 | Upload a real resume | ✅ | PDF and DOCX through the real upload pipeline in E2E (fictional resume); OCR path tested. Content checks, size limits and zip-bomb checks tested |
| 4 | Structured extraction | ✅ | Rules + optional LLM with grounding checks; parsing eval (8 resumes, rules). ⚠️ LLM parsing eval with the real model not run yet |
| 5 | Inspect and correct the profile | ✅ | E2E `resume.spec.ts` (edit, confirm, versions) |
| 6 | Real external job listings | ✅ | 4 providers verified live, 4,857 active postings on the owner's machine. ⚠️ Adzuna not run live (no key) |
| 7 | Descriptions embedded and indexed | ✅ | fastembed MiniLM live, HNSW index; unchanged postings not re-embedded (test) |
| 8 | Semantic and hybrid search | ✅ | Retrieval eval: hybrid NDCG@5 0.942 with real embeddings; E2E `jobs.spec.ts` |
| 9 | Explainable scores | ✅ | Every score opens into its calculation; ranking eval NDCG@5 0.981; E2E `matches.spec.ts` |
| 10 | Missing skills | ✅ | Skill-gap tests (exact counts, small-sample flags); owner checked on live postings |
| 11 | Career roadmap | ✅ | E2E `career.spec.ts` (build, edit, reorder, progress); AI wording checked or replaced by templates |
| 12 | LangGraph coordinates tools and agents | ✅ | Real model on the owner's machine (assistant steps with tool calls succeeded); routing eval recall 1.000; E2E with the scripted model. ⚠️ Workflow eval with the real model pending (quota) |
| 13 | RAG answers from retrieved evidence | ✅ | Real-model eval: hit@4 1.000, citation validity 1.000, no unsupported numbers |
| 14 | Memory persists across sessions | ✅ | E2E `assistant.spec.ts` (remember, review, forget); consent required |
| 15 | Practise interviews | ✅ | E2E `interviews.spec.ts` with the scripted model. ⚠️ Real-model questions and scoring not yet checked |
| 16 | Track applications | ✅ | E2E `applications.spec.ts`; synced with match feedback |
| 17 | Analytics from stored data | ✅ | E2E `analytics.spec.ts` (empty first, then real activity); AI usage from `llm_calls` on the owner's machine |
| 18 | User data isolated | ✅ | Every route without a token → 401 (schema walk); cross-user 404 on every resource; account deletion leaves no rows |
| 19 | Core tests pass | ✅ | backend-ci, frontend-ci, docker-ci on every push |
| 20 | Deployable from documented instructions | ✅ / ⚠️ | Production stack validated and images built in CI; docs/DEPLOYMENT.md. Not yet deployed to a public server |

**What needs the owner's machine or quota to close:** the three real-model evaluations (resume parsing,
assistant workflows, routing on 28 items), a real-model check of interview scoring and document drafts, an
Adzuna key if India-wide coverage is wanted, and a first real deployment.

## How to run what exists

```bash
docker compose up --build          # db, redis, migrate, backend, worker, frontend (http://localhost:3000)
# or, without Docker:
cd backend && pip install -r requirements-dev.txt
# job search offline: DEMO_JOBS_ENABLED=true EMBEDDING_PROVIDER=hashing python -m app.cli ingest
export DATABASE_URL=postgresql+asyncpg://careerpilot:careerpilot@localhost:5432/careerpilot
alembic upgrade head && uvicorn app.main:app --reload
pytest -q                           # needs careerpilot_test DB + Redis

cd frontend && npm ci
BACKEND_INTERNAL_URL=http://localhost:8000 npm run dev      # http://localhost:3000
npm run build && npx playwright test                         # E2E; needs the backend running
```
