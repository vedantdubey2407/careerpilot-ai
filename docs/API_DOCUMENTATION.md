# API Documentation

Interactive OpenAPI docs: `http://localhost:8000/docs` (schema at `/openapi.json`).
This file lists implemented endpoints only.

**Conventions**
- Base path `/api/v1`. JSON in and out unless noted.
- Auth: `Authorization: Bearer <access token>`. Refresh uses the httpOnly `cp_refresh` cookie (or a body field).
- Errors always look like `{"error": {"code": "...", "message": "...", "details": ...}}`.
- Every user-owned resource is scoped to the caller. Another user's resource returns `404`, never `403`,
  so existence isn't leaked.
- Rate limits: login/register `AUTH_RATE_LIMIT_PER_MINUTE`; AI endpoints `AI_RATE_LIMIT_PER_MINUTE`;
  everything else `API_RATE_LIMIT_PER_MINUTE`. Exceeding one returns `429 rate_limited`.

## Health and system
| Method | Path | Notes |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/ready` | DB, pgvector, Redis checks plus integration status; 503 if not ready |
| GET | `/api/v1/system/status` | Public: which integrations are configured (booleans), OCR availability, scoring weights |

## Auth
| Method | Path | Body | Notes |
|---|---|---|---|
| POST | `/auth/register` | `{email, password, full_name?}` | 201; `409 email_taken` |
| POST | `/auth/login` | `{email, password}` | Returns access token and sets refresh cookie |
| POST | `/auth/refresh` | `{refresh_token?}` | Rotates the token; reusing an old one revokes the family (`401 refresh_reuse`) |
| POST | `/auth/logout` | `{refresh_token?}` | Revokes the token family |
| GET | `/auth/me` | | Current user |

## Profile
| Method | Path | Notes |
|---|---|---|
| GET / PATCH | `/profile` | Goals, headline, location, onboarding and memory consent |
| PATCH | `/profile/preferences` | Target roles, locations, work modes, job types, experience level |
| GET | `/profile/skills` | Skills with level, evidence, source (`resume` / `user`) and confidence |
| GET | `/profile/candidate` | Structured profile from the main resume; `404 no_candidate_profile` before upload |
| PATCH | `/profile/candidate` | Corrections. `skills` replaces the full list; corrected profiles survive re-processing |

## Resume
| Method | Path | Notes |
|---|---|---|
| POST | `/resume/upload` | multipart `file` (PDF/DOCX), optional `make_primary`. 201 `{resume, processing: "inline"\|"queued"}`. Errors: `413 file_too_large`, `415 unsupported_type`/`macro_document`, `409 duplicate_resume`, `422 encrypted_pdf`/`too_many_pages`/`unsafe_archive`/`corrupt_file` |
| GET | `/resume` | Your resumes with version summaries (poll while `status` is `uploaded`/`processing`) |
| GET | `/resume/{id}` | One resume |
| GET | `/resume/{id}/versions/{vid}` | Full parsed data plus analysis report |
| GET | `/resume/{id}/report?version_id=` | Stored analysis report |
| POST | `/resume/analyze` | `{resume_id, version_id?, target_role?}`. Re-runs the rubric (deterministic) |
| POST | `/resume/improve` | `{resume_id, kind: bullet\|summary\|project_description, text, target_role?}`. Guarded rewrite. `503 llm_not_configured`; `400 text_not_in_resume` |
| POST | `/resume/optimize` | `{resume_id, target_role}`. Creates a tailored version (201) |
| POST | `/resume/{id}/primary` | Make the main resume and re-sync the candidate profile |
| POST | `/resume/{id}/reprocess` | Read the file again (e.g. after enabling an LLM); creates a new version |
| GET | `/resume/{id}/versions/{vid}/export?format=pdf\|docx` | Download. Single-column, parser-friendly layout |
| DELETE | `/resume/{id}` | Deletes the file from storage, its versions, and resume-derived skills |
