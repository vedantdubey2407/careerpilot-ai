# AI Architecture

This document grows phase by phase. Sections describe only what is implemented.

## Principles

1. **Deterministic first.** Scoring, matching, dedupe, skill normalisation and quality checks are plain
   code with tests. LLMs are used where language understanding helps: structured extraction from messy
   text, rewriting, question generation and explanation.
2. **Every LLM output is validated.** Structured output goes through a Pydantic schema, with one repair
   attempt. Free text from the model is checked against the source data before anyone sees it.
3. **Nothing invented.** Values the LLM returns must be traceable to the user's own documents. Failures
   are dropped and reported in the UI, never silently kept.
4. **Honest degradation.** With no LLM configured, the rule-based path still works and the UI says AI
   features are off. Nothing pretends.

## LLM provider abstraction (`app/integrations/llm/client.py`)

- OpenAI-compatible Chat Completions over `httpx`. OpenRouter is the default base URL; any compatible
  endpoint works via `LLM_BASE_URL`.
- `LLM_PROVIDER`, `LLM_MODEL`, `LLM_FALLBACK_MODEL`, timeout, retries and JSON mode are all environment
  settings. No model name appears in code.
- Retries with exponential backoff on 408/409/425/429/5xx and transport errors; no retries on 400/401/403/404/422.
  Then the fallback model is tried.
- `complete_json(schema=...)` embeds the JSON Schema in the system prompt, requests `json_object` mode,
  strips code fences, validates with Pydantic, and on failure sends the validation error back once for repair.
- Typed failures: `LLMNotConfiguredError` → HTTP 503 `llm_not_configured`; `LLMUnavailableError` → 503
  `llm_unavailable`; `LLMOutputError` after a failed repair.
- Logs record model, latency and token counts only. Prompts and completions are never logged.
- **Prompt-injection defence:** resume text is wrapped by `untrusted_block()` in labelled delimiters with an
  instruction that it is data, not instructions. Delimiter look-alikes inside the text are neutralised.
  Grounding (below) then limits what any injected instruction could achieve.

## Resume intelligence pipeline

```mermaid
flowchart LR
  U[Upload] --> V[Validate: magic bytes, size, zip-bomb, macros, encryption, page cap]
  V --> S[(Object storage)]
  S --> X{Text layer?}
  X -- yes --> T[pypdf / python-docx text]
  X -- scanned --> O[OCR: pypdfium2 render + tesseract]
  T & O --> R[Rule parser]
  T & O --> L[LLM structured extraction]
  L --> G[Grounding check]
  R & G --> M[Merge + per-field confidence + missing fields]
  M --> K[Skill evidence: taxonomy match per section/item]
  K --> A[Deterministic analysis rubric]
  A --> DB[(resume_versions + candidate_profiles + candidate_skills)]
```

### Rule parser (`services/resume/heuristic_parser.py`)
Section headings via a synonym table; entries grouped by header lines and bullets; regexes for email,
phone (10–13 digits), links, date ranges, years, degrees and grades. Everything it returns is a
substring or a direct normalisation of the source text (enforced by a test).

### Skill taxonomy (`services/skills/taxonomy.json`, built by `infrastructure/scripts/build_skill_taxonomy.py`)
188 canonical skills with aliases and categories, plus six baseline role profiles (core and commonly
requested skills). Matching uses technology-aware boundaries (`C` ≠ `C++` ≠ `Objective-C`; `js` doesn't
match inside `Node.js`). Ambiguous words are case-sensitive ("Excel", "Swift") or matched only inside a
skills section ("Go", "R", "C", "Julia"). Tests pin the known false positives ("Spring 2024", "excel at").

### Grounding (`services/resume/grounding.py`)
- Short values (names, titles, companies, skills): literal match, or every token present (≤3 tokens)
  or ≥85% of tokens present.
- Bullets: ≥75% of content words present **and every number present** in the source.
- Years must appear in the text.
Ungrounded values are removed and listed in `dropped_ungrounded`; the UI shows the count and the items.

### Merge and confidence
Email, phone and links always come from rules. Other fields prefer the grounded LLM value and fall back to
rules. Confidence is 0.9–0.97 when rules and LLM agree, 0.75 when only the LLM found the field, and the
rule's own confidence otherwise. A user's correction is 1.0 with source `user`, and corrected profiles
are not overwritten when the resume is re-processed.

### Skill evidence
Each skill records where it appears: skills list, a named project, a named role, a certification or the
summary. The UI separates "used in projects or roles" from "listed only". Proficiency is **not** guessed
from a resume; it stays `not_assessed` until an assessment phase.

### Analysis rubric (`services/resume/analysis.py`, version `2026.12-1`)
| Category | Weight | How it's computed |
|---|---|---|
| Completeness | 20% | Fixed points per contact detail and section |
| Impact | 20% | 60% share of bullets with a number, 40% share opening with an action verb |
| Bullet quality | 15% | Share of bullets that aren't weak (duty openers, or two failed checks); buzzwords deduct |
| Skills and evidence | 15% | 35% breadth, 25% category variety, 40% share of skills demonstrated in work |
| Parser readability | 15% | 100 minus deductions: OCR, length, page count, headings, symbols, layout tables |
| Repetition | 5% | Repeated opening verbs and duplicate bullets |
| Role keywords | 10% | 60% core, 40% common baseline skills for the target role; skipped (and reweighted) without a role |

The report states that it is not an ATS prediction or a hiring likelihood. Missing role skills are
worded "not mentioned", not "missing".

### Rewrites and tailored versions (`services/resume/improvement.py`)
The model may rephrase; it may not add facts. `check_integrity` rejects a rewrite that:
- adds a number not in the original,
- names a taxonomy skill that appears nowhere in the resume,
- contains placeholders such as `[X%]`,
- introduces capitalised names found nowhere in the resume.

A rejected rewrite is retried once with the violations explained. If it still fails, the UI shows
"Rewrite blocked" and why. When a metric would help, the model asks the user a question
(`suggestion_for_user`) instead of inventing one. Rewrites are only allowed on text that is actually in
the user's resume.

A tailored version (`POST /resume/optimize`) rewrites the summary and up to `MAX_OPTIMIZE_REWRITES` weak
bullets, orders skills for the role, re-runs the analysis and stores every change (accepted or blocked)
in `parsed_data.optimization.changes`. The original version is never modified.

### Background processing
`TASK_MODE=inline` processes in the request (development, tests). `TASK_MODE=queue` enqueues an arq job
(`process_resume`) handled by the `worker` service; the frontend polls resume status. A resume never
stays stuck in `processing`: any failure sets `failed` with a user-facing message.

## Job discovery and semantic search

```mermaid
flowchart LR
  P[Providers: Remotive, Arbeitnow, Greenhouse, Lever, Adzuna] -->|timeouts, retries, cooldowns| N[Normalise]
  N --> U[(jobs: upsert by source+external_id)]
  U --> D[Cross-source dedupe: company+title+city]
  U --> X[Expire: absent from a complete fetch / stale]
  U --> E[Embed new or changed postings]
  E --> V[(job_embeddings: HNSW cosine)]
  Q[Natural-language query] --> QP[Query parser: criteria + interpretation]
  QP --> K[Full-text leg: weighted tsvector, ts_rank_cd]
  QP --> S[Vector leg: cosine, similarity floor]
  K & S --> F[Weighted reciprocal rank fusion]
  F --> R[Results + per-hit explanation]
```

- **Normalisation** (`services/jobs/normalize.py`) turns HTML into plain text (rendered as text, so no
  HTML from providers ever reaches the browser). It classifies work mode, job type, experience level
  and years, parses salary text (`$40,000 - $50,000`, `₹9-14 LPA`, `INR 30k-45k per month`), detects
  country, and sorts skills into **required** (requirements section or "must") / **preferred**
  (nice-to-have section) / **mentioned** (elsewhere).
- **Embeddings** (`services/embedding_service.py`): `fastembed` (ONNX all-MiniLM-L6-v2, 384-d) by default;
  `sentence_transformers`, `openai_compatible` or the labelled `hashing` lexical fallback are
  configurable. Vectors are checked against the column size, stored with `provider:model`, and only
  recomputed when content changes (`content_hash`). `python -m app.cli reembed` fills in vectors after a
  model change.
- **Search** (`services/jobs/search.py`): both legs apply the same SQL filters. Keyword uses an OR of
  stemmed terms ranked by `ts_rank_cd` over title (A), company (B) and description (C). Vector uses
  pgvector cosine with `hnsw.ef_search` raised per query, and drops semantic-only hits below
  `SEARCH_MIN_SIMILARITY`. Fusion: `score = w_sem/(k+rank_sem) + w_kw/(k+rank_kw)`. Each hit reports
  both ranks, its similarity, the matched terms and each leg's contribution. If embeddings are
  unavailable, search falls back to keyword-only and says so.
- **Query parsing** (`services/jobs/query_parser.py`) is deterministic: job type, level, work mode,
  Indian and global places with synonyms (Bangalore→Bengaluru, Gurgaon→Gurugram), "X or remote"
  (`remote_ok`), recency, and skills after "requiring/with/using" become must-mention filters. The
  rest becomes the free-text query.

## Recommendations (`services/matching/`, scoring version `match-v2`)

Deterministic and inspectable: no LLM is involved in ranking or in the explanation text.

`MATCH = min(Σ effective_weight × component, applicable caps)`, each component 0–100, configured weights 0.30 skills /
0.25 experience / 0.20 semantic / 0.15 location / 0.10 preference (`WEIGHT_*`, validated to sum to 1).
A component that can't be computed (no embedding) is marked unavailable and its weight is shared among
the others, so missing data is never scored as zero.

**Eligibility caps (added in `match-v2` after the first live run, 2026-12-05).** On live postings,
foreign on-site internships and lead-level roles reached 71–80 for a Bengaluru student because location
(15%) and one experience sub-score couldn't pull a strong weighted sum down far enough. Caps fix that
without changing weights: a job outside the candidate's country that isn't in their preferred locations
(or remote work whose location names another country or region, whatever the candidate's work-mode
preference) is capped at `MATCH_CAP_ABROAD` (45); a role two or more
levels above the candidate is capped at `MATCH_CAP_LEVEL_GAP` (55). The breakdown keeps the pre-cap
`weighted_score` and lists each cap and whether it applied, and the UI shows both.

**Postings with no recognisable skills** score 30 on skills when the candidate has three or more skills,
instead of being dropped from the formula. In `match-v1` they were dropped, which pushed a
product-management internship to 80.5 for an engineering student. A posting that names none of 188
tracked skills is usually a non-technical role. With fewer than three candidate skills there isn't
enough to judge, and the old redistribution applies.

- **Skills:** each posting skill is weighted by importance (required 1.0, preferred 0.5, mentioned 0.2)
  and credited by strength on the candidate side: assessed level if any (strong 1.0, intermediate 0.85,
  needs improvement 0.5), otherwise 1.0 if the skill appears in a project or role (technologies, bullets,
  titles, matched with the skill taxonomy), 0.85 if the user added it, 0.75 if only listed.
  Score = credited weight / total weight.
- **Experience** (`experience.py`): dated roles are parsed ("Jun 2025", "06/2025", "2024", "Present"),
  overlaps merged, internships inside a full-time job not double counted, undated roles not counted.
  Effective years = full-time months + ½ internship months. `total_experience_months` is stored on the
  candidate profile. Level comes from the user's stated level, else from effective years (a student with
  a future graduation year is internship level). The score averages a level-gap fit, a years fit
  (shortfall costs 25 points/year, floored at 20, +10 with 2+ projects when ≤2 years short, so
  freshers are never zeroed out), and a hard PhD requirement check. Internships fit students and
  entry-level candidates. A posting stating no level or years is neutral (70).
- **Semantic:** cosine similarity between the candidate embedding (target roles, headline, summary,
  skills, role titles, projects; no contact details) and the posting's `combined` embedding, mapped
  linearly from `MATCH_SEMANTIC_FLOOR..CEIL` to 0..100 (separate bounds for the lexical fallback).
  With MiniLM, a related pair measured 0.48 and an unrelated pair 0.05 (live check, 2026-12-04).
- **Location:** preferred cities with synonyms, same-country fallback, remote roles open to the
  candidate's region, and work-mode preference (a role in the right city but the wrong mode is capped).
- **Preference:** employment type and target-role token overlap, plus feedback: +30 × (max similarity to a
  saved / interested / applied posting − 0.3) and −30 × (max similarity to a dismissed / not relevant
  posting − 0.3), −10 for a company you dismissed, +5 for one you liked; the adjustment is clamped to
  −25..+15.

Generation pools up to `MATCH_POOL_SIZE` postings (nearest by embedding, plus postings sharing a skill,
plus liked ones), excludes dismissed / not relevant ones, scores them, de-duplicates identical
title + company, caps `MATCH_MAX_PER_COMPANY` per company, and upserts the top `MATCH_STORE_LIMIT` with
the full breakdown, weights and scoring version. Stale rows are removed; regeneration is idempotent.

## Agents, RAG and memory (Phase 7, `app/agents/`, `services/rag/`, `services/memory/`)

### Orchestrator (`agents/orchestrator.py`)

A LangGraph `StateGraph` with typed shared state (`CareerState`):

```
START → route ─┬─(plan empty)──────────────────────────────► synthesize → remember → END
               └─► run_agent ─(more planned)─► run_agent … ─┘
```

- **route** (retry policy, 2 attempts): the model reads the last 8 messages, rewrites the latest one as a
  standalone request and picks 0–3 specialists in order (`RoutePlan`, a Pydantic schema validated with one
  repair attempt). If the model fails, a keyword router takes over (`keyword_route`) and the plan says so
  (`routed_by: keywords`). Only the planned specialists run: "Improve my resume summary" runs the Resume
  Agent alone; "Find backend jobs and explain my missing skills" runs Job Discovery → Matching → Skill Gap.
- **run_agent**: runs the next planned specialist with the request plus earlier specialists' findings
  (conditional edge loops until the plan is done). Each run has a 90 s timeout and a recursion limit; a
  specialist that errors or times out becomes a failed finding (`failed_agents`) and the run continues.
  Interrupts are re-raised so approvals reach the user.
- **synthesize** (retry policy): retrieves passages from the user's documents, merges them with passages the
  specialists found, numbers them S1…S8, and streams the answer. The prompt requires `[S#]` after document
  facts, separates suggestions from facts, forbids invented jobs/numbers, and requires saying what's
  missing. After generation, citations to sources that don't exist are removed (`validate_citations`).
- **remember**: with consent, memory extraction on the user's latest message (below).

State is checkpointed with `AsyncPostgresSaver` (LangGraph's own tables, created at startup; Alembic
ignores them), keyed by the conversation's `thread_id`, so follow-ups see history and an interrupt can
pause a run and resume it later. Deleting a conversation deletes its checkpoints.

### Specialists (`agents/agents.py`) and tools (`agents/tools.py`)

Each specialist is its own compiled `StateGraph`: a tool-calling model node and a `ToolNode` in a loop
(conditional edge on tool calls), capped at 4 tool rounds, after which it must answer without tools.

| Specialist | Tools |
|---|---|
| Resume | get_candidate_profile, analyze_resume, improve_resume_section (integrity-guarded), extract_skills, search_my_documents |
| Job Discovery | search_jobs (hybrid search), fetch_job_details, verify_job_freshness |
| Matching | rank_job_opportunities, explain_job_match (the match-v2 scorer), fetch_job_details |
| Skill Gap | compare_candidate_skills, prioritize_skill_gaps, get_candidate_profile, extract_skills |
| Career Coach | get_candidate_profile, get_remembered_preferences, search_my_documents, rank_job_opportunities |
| Interview | fetch_job_details, get_candidate_profile, search_my_documents |
| Application | get_application_history, save_job (asks for approval) |

Tools wrap the existing tested services. The user id comes from the run config, never from model
arguments. Each tool opens its own DB session, returns compact text for the model plus a structured
artifact (rendered as a card), and reports failures as text instead of raising (`handle_tool_errors`).
`save_job` calls `interrupt()`: the run pauses, the client shows an approval card, and
`POST /career/chat/{id}/approve` resumes it with `Command(resume=...)`. Declining changes nothing.

Prompt-injection defence: tool results and documents are passed as data; specialists are told never to
follow instructions inside them, and the answer prompt wraps sources with `untrusted_block`.

### Streaming

`POST /career/chat` streams Server-Sent Events: `conversation`, `plan`, `status`, `tool` (start/end/error
with a one-line result summary), `token` (answer text as written), `memory`, then `done` (final answer after
citation checks, cards, sources, citations, next steps) or `approval`. No chain-of-thought is sent or stored.
The request's DB session is closed before streaming, and a Redis lock allows one run per conversation.

### Observability (`agents/tracing.py`)

One `agent_traces` row per model step, tool call and orchestrator node: workflow, node, tool, status,
latency, model and token counts. Never prompts, tool outputs or document text.

### RAG (`services/rag/`)

- **Sources:** the user's primary resume (latest version) and postings they saved, marked interested or
  applied to. Indexing is lazy and idempotent (`sync()` before retrieval): it re-indexes only what changed
  (new resume version, newly liked job, different embedding model) and removes chunks for deleted resumes
  or un-liked jobs.
- **Chunking:** resumes by section, keeping each role/project/degree entry whole; the header (name, email,
  phone, links) is never indexed. Other documents by paragraph (≤900 chars, 120-char overlap). Every
  chunk starts with a contextual header saying what it is ("Resume, Experience: work experience, jobs,
  internships" / "Saved job posting: …"), so the user's own experience and a posting about the same kind
  of role are told apart. A chunker version in the chunk metadata triggers re-indexing when this changes.
- **Retrieval:** pgvector cosine (similarity floor, as in job search) + Postgres full text
  (`to_tsvector('english', content)`, GIN index), fused with weighted RRF, scoped to the user's own chunks.
- **Faithfulness:** citations are checked after generation; `app.evaluation.rag.faithfulness` scores
  citation validity, cited-sentence support and unsupported numbers.

### Memory (`services/memory/`)

Long-term memory is separate from checkpoints. With `memory_consent` on, the model proposes facts from the
user's latest message (never from assistant replies). Each must use an allowed category/key (job
preferences, goals, status, skills being learned, progress, answer style, application notes), quote its
evidence verbatim from the message, and reach confidence 0.6; enum values are normalised. One active
memory per (category, key): a different value supersedes the old one (`valid_until`, `superseded_by_id`),
so history is kept. Users can edit (marked `user_edited`; later extractions below 0.9 confidence can't
overwrite it), delete a fact with its history, or delete everything. Remembered job preferences are merged
into matching (noted in the generation notes). With consent off, nothing is extracted or used.

## Career intelligence (Phase 8, `services/career/`)

- **Market** (`market.py`): aggregates `job_skills` over the visible postings, cached in-process and
  invalidated by a cheap fingerprint of the jobs table. Every figure is a count with its sample; below 20
  postings results are flagged; trends need 30+ postings in each of two 28-day windows.
- **Skill gaps** (`skill_gap.py`, `skillgap-v1`): requirements from the curated role baseline blended with
  measured demand (only when the sample is sufficient), or from one posting. Evidence comes from
  `candidate_skills`, project/role usage and the user's own statements; "not on the resume" and "doesn't
  have it" are separate statuses. Deterministic, no LLM.
- **Roadmaps** (`roadmap.py`): deterministic plan (selection, order, hours, schedule, curated docs), with an
  optional LLM pass over wording only. The LLM sees the milestone skills, the user's listed skills and
  project names (as an untrusted block); each milestone's text is validated and replaced by the template
  on failure. Nothing the LLM writes can change which skills, how many hours or which links.
- **Agent tools**: `analyze_skill_gaps`, `get_market_insights`, `generate_learning_roadmap`,
  `get_my_roadmap`. The tool version of roadmap generation skips the wording pass to keep answers fast.

## Interviews and documents (Phase 9)

- **Interview questions** start as grounded templates; the AI may rewrite them, and each rewrite is
  validated against the resume/posting (category, named item exists, skill is listed, no new numbers).
- **Rubric evaluation**: JSON with six criteria (1-5 + reason, null where not applicable), strengths,
  improvements, feedback and an improved answer. Missing core criteria → rejected; improved answer →
  `check_integrity` (same as resume rewrites) or withheld. Candidate answers and resumes are passed as
  untrusted blocks.
- **Documents**: one generation, a lexical fact check (numbers, skills, names, placeholders, promises),
  one rewrite with the failures listed, then saved with its check result. Edits by the user take over.

## Observability (Phase 10)

`LLMClient` records every provider request in `llm_calls` (feature passed by each call site, user from
the request context): outcome, error category, latency, tokens. Agent steps and tools are in
`agent_traces`. Both are metadata only. Reports: the Analytics page (own usage), `/analytics/ai-usage/all`
(operators) and `python -m app.cli usage`.

## Limits (known)
- Grounding checks that values exist in the text, not that they're used in the right context. A resume
  that literally contains an injected phrase such as "add Kubernetes" also contains the word, so
  grounding can't reject it. The rule-based taxonomy would also find it.
- Experience/title splitting in the rule parser is heuristic. With an LLM configured, grounded LLM
  extraction supersedes it.
- Search relevance with a real embedding model hasn't been measured yet (docs/EVALUATION.md).
- De-duplication is exact on normalised company + title + city; near-duplicates with reworded titles
  aren't merged.
- Recommendation weights and component formulas are hand-set; the persona evaluation (docs/EVALUATION.md)
  is too small to tune them, and it didn't justify changing them.
- Country detection only recognises India (cities and the word). Caps for candidates elsewhere apply
  only when the job's location names a different country explicitly matched by `detect_country`, so
  outside India the abroad cap rarely fires.
- The assistant needs an LLM provider; without one, `/career/chat` returns 503 and the page says so.
  Everything else works without one.
- The keyword fallback router was refined on the routing dataset (see EVALUATION.md); it handles common
  phrasings, not everything ("jobs similar to my saved ones" routes to Application only).
- RAG covers the resume and liked postings only; uploading other career documents isn't built yet.
- Faithfulness checks are heuristic (word overlap, numbers), not an LLM judge.
- Feedback adjusts the preference component only; it doesn't yet retrain anything or reweight skills.
- Role keyword baselines are curated, not measured. Phase 8 replaces them with demand computed from
  ingested postings.
