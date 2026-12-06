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

Account deletion: `DELETE /auth/me` with `{password}` deletes the account and all its data (resume
files, the assistant's conversation state, and every user-owned row). 401 `invalid_password` if wrong.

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

## Jobs
| Method | Path | Notes |
|---|---|---|
| POST | `/jobs/search` | `{query, criteria?, mode: hybrid\|keyword\|semantic, page, page_size}`. Parses the query into criteria unless `criteria` is given (UI chip edits). Returns `criteria`, `interpretation`, `mode_used`, `semantic_available`, `weights`, `notes`, and `hits[{job, explanation}]` |
| POST | `/jobs/semantic-search` | Same, with the semantic leg only |
| GET | `/jobs` | Browse with filters (`work_mode`, `employment_type`, `experience_level`, `location`, `skill`, `company`, `posted_within_days`, `salary_min`), newest first, paginated |
| GET | `/jobs/{id}` | Full posting (plain-text description), skills split into required / nice-to-have / mentioned, your skill overlap, similar postings |
| GET | `/jobs/sources` | Each provider: enabled, scopes, open postings, last run, terms note |
| POST | `/jobs/ingest` | `{providers?, force?}`. Admins only (`ADMIN_EMAILS`), otherwise `403 admin_only`. The worker also ingests every `INGEST_SCHEDULE_HOURS` |

Job cards also carry `match_score` (from your latest generated matches, else `null`) and `feedback`
(your latest feedback on that job, else `null`).

## Recommendations
| Method | Path | Notes |
|---|---|---|
| POST | `/recommendations/generate` | Scores active postings against your profile and stores the top `MATCH_STORE_LIMIT` (plus anything you saved, marked interested or applied to). Returns `generated`, `scored`, `pool`, `excluded_by_feedback`, `semantic_available`, `embedding_model`, `notes`. `409 profile_incomplete` with no resume or skills. Uses the AI rate limit |
| GET | `/recommendations` | `status=active` (default, hides dismissed / not relevant) \| `new` (no feedback yet) \| `all` \| `saved` \| `interested` \| `applied` \| `dismissed` \| `not_relevant`; `page`, `page_size`, `min_score`. Items: `score` (after caps), `weighted_score` (before caps), `caps_applied[{rule, cap, reason}]`, `job`, `components{skills,experience,semantic,location,preference: {score, weight, effective_weight, contribution}}`, `explanation{summary, positives, concerns, skills_matched, skills_missing_required, skills_missing_preferred}`, `feedback`. Also `generated_at`, `weights`, `scoring_version` |
| GET | `/recommendations/{id}` | The same plus `breakdown`: every component's inputs and sub-scores (per-skill importance, weight, strength and basis; level and years fit; cosine similarity and mapping; location reasoning; preference parts and feedback adjustment) |
| POST | `/recommendations/feedback` | `{job_id, feedback: saved\|interested\|applied\|dismissed\|not_relevant, rating?: 1–5}`. Stored as history; the latest entry is the current state. Saving a job that isn't in your matches refreshes them so it gets a score |
| DELETE | `/recommendations/feedback/{job_id}` | Undo: removes your feedback for that job |

Recommendations are per user: another user's recommendation id returns 404.

`overlap` compares the posting's skills with *your* profile skills. `*_not_in_profile` means "not on
your resume/profile", not "you lack this skill". It's `null` until you have skills on record.

## Career assistant
| Method | Path | Notes |
|---|---|---|
| POST | `/career/chat` | `{message, conversation_id?}`. Server-Sent Events (`text/event-stream`), one JSON object per `data:` line: `conversation`, `plan {agents, routed_by}`, `status`, `tool {status: start\|end\|error, agent, tool, summary}`, `token {text}`, `memory {items}`, then `done {answer, cards, sources, citations, agents, failed_agents, next_steps, memories_saved}` or `approval {action, summary, job}`; `error {message}` ends a failed run. 503 `llm_not_configured` without an AI provider; 409 `busy` while answering, `approval_pending` while an action awaits approval. AI rate limit |
| POST | `/career/chat/{conversation_id}/approve` | `{approved: bool}`. Resumes the paused run (same event stream). 409 `no_pending_approval` |
| GET | `/career/conversations` | Your conversations, newest first |
| GET | `/career/conversations/{id}` | Messages with their `meta` (cards, sources, citations, agents, pending approval). Never chain-of-thought |
| DELETE | `/career/conversations/{id}` | Deletes the conversation and its checkpoints; memories stay |

## Career intelligence

| Method | Path | Notes |
|---|---|---|
| GET | `/career/roles?location=` | Your target roles plus the six baseline roles, each with how many collected postings match |
| GET | `/career/skill-gaps?role=&job_id=&location=` | Role (default: your first target role) or one posting. `requirements[]`, ranked `gaps[]`, `strengths[]`, `summary` (counts only), `basis` (method, market sample size, date window, sources, caveat). Statuses: `strong`, `intermediate`, `needs_improvement`, `not_assessed`, `missing`, `not_mentioned`. 400 `no_target_role`, 404 unknown job |
| PUT | `/career/skills/status` | `{skill, status: have\|strong\|intermediate\|needs_improvement\|lack\|clear}` |
| GET | `/career/market?role=&location=` | `sample_size`, `sufficient` (≥20), `skills[]` (postings, share, required_postings), `combinations`, `locations`, `work_modes`, `trends` (or the reason there are none), `caveat` |
| GET | `/career/roadmap` | Your roadmaps (active first) with milestones and `progress` (milestones and hours, overdue). No readiness percentage |
| POST | `/career/roadmap` | `{role? \| job_id?, location?, weekly_hours?, deadline?, max_skills?, skills?}` → 201 roadmap. 400 `no_profile`, `no_gaps`, `bad_deadline`. AI rate limit |
| GET/PATCH/DELETE | `/career/roadmap/{id}` | PATCH `{title?, deadline?, weekly_hours?, status?}`; pace changes reschedule unfinished milestones |
| GET | `/career/roadmap/{id}/reassess` | Fresh gap analysis vs the plan: planned skills now on your profile, new important gaps. Changes nothing |
| POST | `/career/roadmap/{id}/milestones` | `{title? \| skill?, …, after_id?}` |
| PATCH/DELETE | `/career/roadmap/{id}/milestones/{mid}` | PATCH any of title, objective, topics, project, estimated_hours, target_date, notes, resources, `status` (+ `progress_note`); completion is logged |
| PUT | `/career/roadmap/{id}/order` | `{ids}`: every milestone id exactly once |

## Applications

| Method | Path | Notes |
|---|---|---|
| GET | `/applications?status=&q=` | `{items, counts (per status), total}`; items carry `status_history`, dates, recruiter, `followup_due`, and the linked job if any |
| POST | `/applications` | `{job_id}` or `{company, role}` plus optional status, dates, recruiter, notes, `note`. 409 `duplicate_application` (`details.id`), 400 `missing_fields`, 404 unknown job |
| GET | `/applications/reminders?days=7` | Open entries with a follow-up due within `days` (overdue included) |
| GET/PATCH/DELETE | `/applications/{id}` | PATCH any field or `status` (+ `note`, logged). DELETE also clears the job's match feedback |

## Mock interviews

| Method | Path | Notes |
|---|---|---|
| POST | `/interviews/start` | `{role? \| job_id?, count (1-10), categories?}` → session with questions (`source`: template \| ai, `about`). 400 `no_target`. AI rate limit |
| POST | `/interviews/answer` | `{session_id, question_id, answer}` → `{evaluation, session}`. Evaluation: `method` (ai_rubric \| basic_checks), six `scores` (1-5 or null with reason), `average`, `subjective`, strengths, improvements, feedback, `improved_answer` or `improved_answer_withheld`. 400 `interview_finished` |
| POST | `/interviews/evaluate` | `{session_id}`: finish and summarise (`result.criteria`, overall, strongest/weakest, `compared_with`). 400 `nothing_answered` |
| GET | `/interviews/history` | Sessions without answers |
| GET/DELETE | `/interviews/{id}` | |

## Documents

| Method | Path | Notes |
|---|---|---|
| GET | `/documents/kinds` | Kinds with what each needs (target, application, project) and word range |
| POST | `/documents/generate` | `{kind, job_id?, application_id?, target_role?, project?, tone?, notes?}` → document with `checks {passed, errors, warnings, words}` and `needs_review`. 400 `no_profile`, `needs_target`, `needs_application`, `needs_project`, `use_resume_module`; 503 `llm_not_configured` / `llm_unavailable` |
| GET | `/documents` | Your documents, newest first |
| GET/PATCH/DELETE | `/documents/{id}` | PATCH `{title?, content?}` (content edits mark it `user_edited`) |
| GET | `/documents/{id}/export?format=pdf\|docx` | File download |

## Analytics

| Method | Path | Notes |
|---|---|---|
| GET | `/analytics?weeks=12` | Totals, conversion (`{num, den, rate}`), status distribution, applications per week, matches by role and category, match-quality trend, skill demand for your target role, learning, interviews, weekly activity. Sections with too little data say so |
| GET | `/analytics/ai-usage?days=30` | Your AI calls by feature: calls, failed, error categories, p50/p95 latency, tokens, estimated cost (null unless prices are configured); assistant runs and tool calls |
| GET | `/analytics/ai-usage/all?days=7` | Same across all users. 403 unless your email is in `ADMIN_EMAILS` |

## Memory
| Method | Path | Notes |
|---|---|---|
| GET | `/memory` | `{items, consent, categories}`; `include_history=true` adds superseded values. Each item has `evidence` (the user's words), `source_type` (`chat`/`user_edit`), `valid_from`/`valid_until` |
| PATCH | `/memory/{id}` | `{value, items?}`. Creates a new user-edited value; the old one is kept as history |
| DELETE | `/memory/{id}` | Forgets the fact and its history |
| DELETE | `/memory` | Forgets everything |

Consent is `memory_consent` on `PATCH /profile`. Other users' conversations and memories return 404.

## Job sources

| Source | Access | What it covers | Terms we follow | Limits we know of |
|---|---|---|---|---|
| Remotive (`REMOTIVE_ENABLED`) | Public, no key | Remote jobs, 24h delayed | Credit "Remotive" and link each job to its Remotive URL; never resubmit to other job sites; no gating behind signups | ~4 fetches/day advised (`REMOTIVE_MIN_INTERVAL_HOURS=6`), >2 req/min blocked (31s gap between categories) |
| Arbeitnow (`ARBEITNOW_ENABLED`) | Public, no key | Europe/remote, from employers' ATSs | Commercial use: contact Arbeitnow | Paginated (`ARBEITNOW_MAX_PAGES`). Expiry only after walking every page |
| Greenhouse (`GREENHOUSE_BOARDS`) | Public job board API | One company per board token | Read-only public data | List response has no original publish date (left empty, not guessed); content is HTML-escaped |
| Lever (`LEVER_COMPANIES`) | Public postings API | One company per site | Read-only public data | EU-hosted sites answer on `api.eu.lever.co` (tried automatically) |
| Adzuna (`ADZUNA_APP_ID/KEY`) | Free key | Search across employers; best India coverage | Per Adzuna's developer terms | Results contain a description **snippet** only; predicted salaries are labelled estimates; search results never trigger expiry |
| Sample data (`DEMO_JOBS_ENABLED`) | Bundled file | 14 invented postings | Labelled "Sample, not a real job" everywhere | For demos and tests only |

All providers use timeouts, retries on 429/5xx (honouring `Retry-After`), per-scope cooldowns
(`PROVIDER_MIN_INTERVAL_MINUTES`), and isolated failure handling: one provider failing never stops
another, and a failed fetch never expires postings.
