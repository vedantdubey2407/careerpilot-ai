# Database Schema

PostgreSQL 16 with the `vector` extension. Migrations: `backend/alembic/versions/`.
All user-owned tables carry `user_id` with `ON DELETE CASCADE`, so deleting an account removes that user's data.
Every table has a UUID primary key plus `created_at` and `updated_at`.

```mermaid
erDiagram
  users ||--|| user_profiles : has
  users ||--o{ refresh_tokens : has
  users ||--|| notification_preferences : has
  users ||--o{ resumes : uploads
  resumes ||--o{ resume_versions : versions
  users ||--|| candidate_profiles : derived
  candidate_profiles }o--|| resume_versions : from
  skills ||--o{ candidate_skills : ""
  users ||--o{ candidate_skills : ""
  jobs ||--o{ job_skills : requires
  skills ||--o{ job_skills : ""
  jobs ||--o{ job_embeddings : embedded
  users ||--o{ recommendations : gets
  jobs ||--o{ recommendations : ""
  users ||--o{ recommendation_feedback : gives
  users ||--o{ conversations : ""
  conversations ||--o{ conversation_messages : ""
  users ||--o{ agent_memories : ""
  users ||--o{ document_chunks : ""
  users ||--o{ applications : tracks
  users ||--o{ interview_sessions : ""
  interview_sessions ||--o{ interview_questions : ""
  interview_questions ||--o{ interview_answers : ""
  users ||--o{ learning_roadmaps : ""
  learning_roadmaps ||--o{ learning_milestones : ""
  users ||--o{ learning_progress : ""
  users ||--o{ career_documents : ""
  users ||--o{ agent_traces : ""
```

## Migration 0003 (Phase 7)

- `ix_document_chunks_fts`: GIN index on `to_tsvector('english', content)` for the keyword leg of RAG.
- `ix_document_chunks_user_source` and `ix_agent_memories_user_cat_key` for re-indexing and memory
  conflict resolution.
- LangGraph's checkpoint tables (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`,
  `checkpoint_migrations`) are created by `AsyncPostgresSaver.setup()` at startup and excluded from Alembic
  autogenerate (`alembic/env.py`).

## Migration 0004 (Phase 8)

- `user_profiles.lacking_skills` (JSONB): skills the user says they don't have, kept out of
  `candidate_skills` so "lacks X" can never be read as "has X".
- `learning_roadmaps.weekly_hours`, `generated_by` (template | ai | ai+template).
- `learning_milestones.skills` (canonical names), `target_date`, `notes`, `user_edited`.
- Index `ix_learning_progress_milestone`.

## Migration 0005 (Phase 9)

- `career_documents.meta` (JSONB: checks, model, attempts, tone, target, project) and
  `career_documents.application_id` (FK, SET NULL).
- Applications, interview sessions/questions/answers already existed from 0001; Phase 9 uses
  `applications.status_history` for the audit trail and `interview_answers.scores` for the rubric result.

## Migration 0006 (Phase 10)

- `llm_calls`: user (nullable, cascade), feature, model, ok, error_type, latency_ms, input/output tokens.
  Metadata only. Indexed by user and by (created_at, feature).
- `recommendation_runs`: one row per match generation (scored, kept, average and top score, count of
  75+ matches, scoring version), for match quality over time.

## Notable design choices

| Table | Notes |
|---|---|
| `resumes` | Only metadata plus `storage_key`; file bytes live in object storage. `UNIQUE(user_id, sha256)` blocks duplicate uploads. |
| `resume_versions` | Extracted text, validated `parsed_data` (JSONB), `analysis`, and `is_optimized` for AI-improved versions. |
| `candidate_profiles` | User-correctable structured profile; `extraction_confidence`, `missing_fields` and `user_corrected` support honest parsing. |
| `jobs` | `UNIQUE(source, external_id)` for idempotent ingestion; `dedupe_hash` plus `duplicate_of_id` for cross-provider duplicates; `is_demo` flags demo rows; generated, weighted `search_vector` (GIN) for keyword and hybrid search. |
| `job_embeddings` | One row per (job, kind, model), so model changes can be re-embedded side by side. HNSW `vector_cosine_ops` index. |
| `recommendations` | `breakdown`, `explanation` and `weights` stored so every score can be inspected and reproduced. |
| `agent_memories` | Category, provenance (`source_type`, `source_ref`), `confidence`, `valid_from/valid_until`, `superseded_by_id`, `user_edited`. |
| `document_chunks` | RAG store with HNSW index; `user_id` is NULL only for shared non-personal knowledge. |
| `agent_traces` | Per-step latency, tokens, cost and errors. Never stores prompt or resume content. |
| LangGraph checkpoints | Managed by `langgraph-checkpoint-postgres` (Phase 7), not by Alembic. |

JSONB is used only for variable-shape data (parsed resume sections, score breakdowns, rubric scores).
Anything we filter or join on is a real column.
