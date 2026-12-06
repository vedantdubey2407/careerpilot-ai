# External integrations

Every external service CareerPilot can use, what it's used for, how to switch it on, and what it can't do.
`GET /api/v1/system/status` reports which are configured (booleans and public identifiers only, never
secrets), and the UI uses that to label unavailable features rather than pretending they work.

| Integration | Used for | Required? | Without it |
|---|---|---|---|
| AI provider (OpenRouter or any OpenAI-compatible API) | Assistant, AI resume parsing, rewrites, roadmap wording, interview questions and scoring, documents, memory extraction | Optional | Assistant, interview scoring and documents are switched off with an explanation; resume parsing uses rules only; roadmaps and interviews use templates |
| Embedding model (fastembed, local) | Semantic job search, profile-to-posting similarity, RAG retrieval | Recommended | `hashing` gives lexical similarity only (labelled as such); `none` disables the semantic parts |
| Job providers (Adzuna, Greenhouse, Lever, Remotive, Arbeitnow) | Real postings | At least one for real use | Only the labelled sample dataset (dev/demo, refused in production) |
| Object storage (S3-compatible) | Uploaded resume files | Optional | Files stay on the server's disk (`uploads` volume) |
| Tesseract OCR (in the backend image) | Scanned/image-only PDFs | Optional | Scanned PDFs are refused with a clear message |
| PostgreSQL + pgvector, Redis | Core storage, vectors, queue, rate limits, locks, assistant state | Required | n/a |

## AI provider

- Configure `LLM_PROVIDER` (`openrouter` or `openai_compatible`), the key (`OPENROUTER_API_KEY` or
  `LLM_API_KEY`), `LLM_MODEL` and optionally `LLM_FALLBACK_MODEL`. Nothing is hardcoded; any model the
  provider serves can be used. The assistant needs a model with tool calling.
- Behaviour: JSON-mode structured output validated against schemas with one repair attempt; retries with
  backoff on timeouts, 429 and 5xx; falls back to the second model; every failure is typed and shown to the
  user in plain words (rate limit, timeout, bad key, unknown model).
- Every call is logged as metadata in `llm_calls` (feature, model, latency, tokens, outcome). No prompts or
  completions are stored.
- **Limits:** OpenRouter free models allow about 20 requests/minute and 50/day (1,000/day after a one-time
  credit purchase). One assistant answer uses several calls (routing, one or more specialists, the answer,
  memory extraction), so the free daily quota runs out quickly; the assistant then returns a fallback answer
  built from what its tools found. Model quality varies: free models may route or call tools less reliably.
  Output is always checked (citations, grounding, fact checks), but checks are lexical and can't catch every
  misstatement.

## Embeddings

- Default `EMBEDDING_PROVIDER=fastembed` with `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions,
  ONNX, CPU). Downloaded once (about 90 MB) into `EMBEDDING_CACHE_DIR`; Docker keeps it in the `models`
  volume. Loaded in the background at startup.
- `EMBEDDING_DIM` must match the vector columns created by the migrations (384). Changing the model to a
  different dimension needs a migration; changing to another 384-d model needs `python -m app.cli reembed`.
- **Limits:** a small English model: good for skills and titles, weaker for long or non-English text.

## Job providers

Verified live: Remotive, Arbeitnow, Greenhouse and Lever (4,857 active postings ingested on the owner's
machine, 2026-12-06). Adzuna is implemented and tested with mocked responses but hasn't been run with a key.


| Source | Access | Covers | Terms followed | Known limits |
|---|---|---|---|---|
| Adzuna (`ADZUNA_APP_ID`, `ADZUNA_APP_KEY`) | Free key | Search across employers; best India coverage | Adzuna developer terms | Description is a snippet only (skills may be missing; the UI says so); predicted salaries are labelled estimates. **Tested only against recorded-format responses; not yet run live (no key)** |
| Greenhouse (`GREENHOUSE_BOARDS`) | Public job board API | One company per board token | Read-only public data | No original publish date in list responses (left empty, not guessed) |
| Lever (`LEVER_COMPANIES`) | Public postings API | One company per site | Read-only public data | EU sites answer on `api.eu.lever.co` (tried automatically) |
| Remotive (`REMOTIVE_ENABLED`) | Public | Remote jobs, 24h delayed | Credit Remotive and link each job to its Remotive page; no resubmitting to other boards | About 4 fetches/day; more than 2 requests/minute is blocked |
| Arbeitnow (`ARBEITNOW_ENABLED`) | Public | Europe/remote | Commercial use: contact Arbeitnow | Postings expire only after a full walk of every page |

- Ingestion runs every `INGEST_SCHEDULE_HOURS` in the worker, and on demand by admins
  (`POST /jobs/ingest`, `python -m app.cli ingest`). Idempotent: postings are deduplicated by provider id and
  by a content hash across providers; unchanged postings aren't re-embedded.
- Every provider has timeouts, retries honouring `Retry-After`, per-scope cooldowns, and isolated failures
  (one failing never stops another, and a failed fetch never expires postings).
- **Limits:** coverage is whatever these sources publish: many Indian employers post only on LinkedIn or
  Naukri, which have no public API and aren't scraped. Market statistics describe the postings collected here,
  never the whole job market, and say so with their sample size.
- CareerPilot never applies to jobs, contacts employers or sends messages; drafts are for the user to send.

## Object storage

- `STORAGE_PROVIDER=s3` with `OBJECT_STORAGE_BUCKET`, `OBJECT_STORAGE_REGION`, credentials, and
  `OBJECT_STORAGE_ENDPOINT` for S3-compatible stores (Cloudflare R2, MinIO, Backblaze B2). Objects are private;
  downloads go through the authenticated API, never public URLs.
- `local` keeps files under `LOCAL_STORAGE_PATH` (the `uploads` volume in Docker). Back the volume up.
- Deleting a resume or an account deletes its files.
- **Verification:** local storage is covered by the test suite. The S3 adapter (boto3) has only its configuration
  checks tested and hasn't been run against a real bucket yet; try an upload and download after switching.

## OCR

- Tesseract (English) is installed in the backend image; `OCR_ENABLED` controls it. Used only when a PDF has
  no text layer. **Limits:** slow (seconds per page) and less accurate than a text PDF; results are marked
  as OCR so the user checks them.
