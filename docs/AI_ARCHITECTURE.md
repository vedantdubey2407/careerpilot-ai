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

## Limits (known)
- Grounding checks that values exist in the text, not that they're used in the right context. A resume
  that literally contains an injected phrase such as "add Kubernetes" also contains the word, so
  grounding can't reject it. The rule-based taxonomy would also find it.
- Experience/title splitting in the rule parser is heuristic. With an LLM configured, grounded LLM
  extraction supersedes it.
- Search relevance with a real embedding model hasn't been measured yet (docs/EVALUATION.md).
- De-duplication is exact on normalised company + title + city; near-duplicates with reworded titles
  aren't merged.
- Role keyword baselines are curated, not measured. Phase 8 replaces them with demand computed from
  ingested postings.
