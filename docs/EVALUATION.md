# Evaluation

Rule: only numbers produced by running the code go in this file, each with the data, model and commit
that produced it. Nothing is estimated or carried over from elsewhere.

## Summary

| Area | Data | Best recorded result | Section |
|---|---|---|---|
| Job retrieval | 13 queries × 14 postings, graded | Hybrid NDCG@5 0.942, recall@5 0.981 (fastembed) | [link](#job-retrieval-keyword-vs-semantic-vs-hybrid) |
| Match ranking | 6 personas, graded | NDCG@5 0.981; beats every single signal | [link](#recommendation-ranking) |
| Agent routing | 24–28 requests | Model router recall 1.000, exact 0.917 | [link](#agent-routing) |
| RAG | 15 questions | hit@4 1.000, MRR 0.903, citation validity 1.000 | [link](#rag-retrieval-and-faithfulness) |
| Resume parsing | 8 synthetic resumes | Rules: all fields 1.0 except skills F1 0.981 (in-sample) | [link](#resume-parsing-phase-11) |
| Assistant workflows | 10 requests | Harness only (scripted model) | [link](#assistant-workflows-phase-11) |
| Performance | 4,856 real postings | Reads ≤ 30 ms median; refresh 0.4 s warm | [link](#api-performance-phase-11) |

## Job retrieval: keyword vs semantic vs hybrid

**Harness:** `python -m app.evaluation.retrieval [--dataset ...] [--k 5]` (backend). It runs every
labelled query through the three modes, using free text only (no parsed filters), so it measures
retrieval itself. Metrics: Precision@k, Recall@k, MRR and NDCG@k (`app/evaluation/metrics.py`,
unit-tested).

**Labelled set:** `backend/evaluation/datasets/job_search_relevance.json`. It has 13 queries over the
14-posting **sample** dataset, judged by the developer (grade 2 = the posting the query targets,
1 = reasonably related). Several queries avoid the target posting's own words ("cloud infrastructure
automation" → the DevOps posting) to test meaning-based matching. Limits: it's tiny, synthetic and
single-annotator, so treat results as a smoke test of the pipeline. A real benchmark needs
human-labelled queries over ingested live postings.

### Results

**Run 1: lexical fallback embedder (not semantic).** 2026-12-04, embedding model `hashing:v1`,
weights semantic 0.6 / keyword 0.4, RRF k=60.

| Mode | Precision@5 | Recall@5 | MRR | NDCG@5 |
|---|---|---|---|---|
| keyword | 0.277 | 0.846 | 0.827 | 0.807 |
| semantic | 0.277 | 0.859 | 0.910 | 0.853 |
| hybrid | 0.292 | 0.885 | 0.923 | 0.870 |

How to read it: the "semantic" leg here is a hashed bag of words and character trigrams, so it captures
word overlap, not meaning. Precision@5 is low because most queries have only one to three relevant
postings among 14. This run shows the harness and fusion work end to end; it is **not** evidence of
semantic quality.

**Run 2: real embedding model (`fastembed:sentence-transformers/all-MiniLM-L6-v2`).** 2026-12-05,
commit `6cb2bdf`, run by the project owner in Docker Compose on a database holding only the sample
postings. Weights semantic 0.6 / keyword 0.4, RRF k=60, `SEARCH_MIN_SIMILARITY=0.25`.

| Mode | Precision@5 | Recall@5 | MRR | NDCG@5 |
|---|---|---|---|---|
| keyword | 0.277 | 0.846 | 0.827 | 0.807 |
| semantic | 0.338 | 0.962 | 0.962 | **0.953** |
| hybrid | 0.338 | **0.981** | 0.962 | 0.942 |

What it shows: real embeddings lift the semantic leg from 0.853 to 0.953 NDCG@5 and hybrid from 0.870 to
0.942, with hybrid finding 98% of relevant postings in its top 5. With a real model, semantic alone now
ranks slightly better than hybrid (0.953 vs 0.942): in some queries the keyword leg pulls a weaker
literal match into the top 5. Hybrid is kept as the default because it has the best recall and still
handles exact terms (company names, rare skills) that embeddings can miss, but this is the first
candidate for tuning: try `SEARCH_SEMANTIC_WEIGHT=0.7`–`0.8` once there are more labelled queries.
Thirteen queries over 14 postings is too small to tune on. `SEARCH_MIN_SIMILARITY` wasn't recalibrated
in this run (it reports rankings, not the similarity distribution).

## Resume parsing

Field-level extraction is checked in `tests/test_resume_files.py` against a fictional fixture in both
PDF and DOCX form: exact name, email, phone, location, institution, degree, graduation year, grade,
title, company, internship type, project names, certification and achievement counts, skill
recall ≥ 95% and no unexpected skills. That's a regression check on one layout, not a benchmark across
resume formats.

## Recommendation ranking

`python -m app.evaluation.recommendation [--k 5] [--tune]` (offline; no database needed).

**Dataset:** `backend/evaluation/datasets/recommendation_relevance.json`. Six fictional personas
(backend student, ML student, data-analyst fresher, frontend developer with 2 years, senior data
scientist, DevOps engineer with 3 years), each graded 0–3 against all 14 bundled sample postings.
Grades were written by the developer from the job text before looking at scores for the last five
personas; the first persona's ranking had been seen during development. The set is small and not
independently labelled, so it's a regression check, not a benchmark. It runs the production
normaliser, feature builder and scorer. P/R/MRR count grade ≥ 2 as relevant; NDCG uses the grades.

**Run 1: lexical fallback embedder (`hashing:v1`), 2026-12-04.**

| Ranking | Precision@5 | Recall@5 | MRR | NDCG@5 |
|---|---|---|---|---|
| Full score (configured weights) | 0.333 | 0.944 | 1.000 | 0.944 |
| Skills only | 0.333 | 0.944 | 0.917 | 0.866 |
| Semantic only | 0.333 | 0.944 | 0.917 | 0.908 |
| Preference only | 0.367 | 1.000 | 0.917 | 0.913 |
| Equal weights | 0.333 | 0.944 | 1.000 | 0.954 |

Precision@5 is capped low because most personas have only one or two postings graded ≥ 2 out of 14.
The full score puts a wanted posting first for every persona (MRR 1.0) and beats each single
signal on NDCG@5. Equal weights score marginally higher here (0.954 vs 0.944), a difference of one
swapped low-grade item that this set can't distinguish from noise.

Weight tuning (`--tune`): grid step 0.05 (3,876 combinations), leave-one-persona-out. Weights tuned on
five personas scored **0.935** NDCG@5 on the held-out one, below the defaults' 0.944. The best in-sample
weights (skills 0.10, experience 0.05, semantic 0.30, location 0.15, preference 0.40 → 0.971) overfit
six personas. **Decision: keep the spec's default weights.** Re-run with more personas or real
feedback data before changing them.

`tests/test_eval_metrics.py` fails CI if the full score drops below NDCG@5 0.90, if any persona's top
match is unwanted, or if it stops beating skills-only.

**Run 2: real embedding model (`fastembed:sentence-transformers/all-MiniLM-L6-v2`), 2026-12-05,
commit `bdda828`.** Run by the project owner on Windows (Python 3.13) with
`EMBEDDING_PROVIDER=fastembed python -m app.evaluation.recommendation --tune`.

| Ranking | Precision@5 | Recall@5 | MRR | NDCG@5 |
|---|---|---|---|---|
| Full score (configured weights) | 0.367 | 1.000 | 1.000 | **0.981** |
| Skills only | 0.333 | 0.944 | 0.917 | 0.866 |
| Semantic only | 0.367 | 1.000 | 0.917 | 0.935 |
| Preference only | 0.367 | 1.000 | 0.917 | 0.913 |
| Equal weights | 0.367 | 1.000 | 1.000 | 0.982 |

Per persona (full score), top 5 with grades:

| Persona | NDCG@5 | Top 5 (grade) |
|---|---|---|
| backend-student | 0.990 | demo-001 (3), demo-011 (3), demo-013 (1), demo-002 (2), demo-004 (1) |
| ml-student | 1.000 | demo-012 (3), demo-003 (3), demo-004 (2), demo-011 (1), demo-001 (1) |
| data-analyst-fresher | 0.922 | demo-005 (3), demo-014 (0), demo-003 (1), demo-001 (0), demo-011 (0) |
| frontend-2y | 1.000 | demo-006 (3), demo-007 (3), demo-002 (0), demo-013 (0), demo-009 (0) |
| senior-data-scientist | 0.986 | demo-010 (3), demo-003 (1), demo-005 (0), demo-008 (0), demo-004 (1) |
| devops-3y | 0.986 | demo-008 (3), demo-009 (1), demo-002 (0), demo-003 (0), demo-013 (1) |

Tuning (leave-one-persona-out, 3,876 weight combinations): defaults **0.981**; weights tuned on the
other five personas score **0.961** on the held-out one; best in-sample weights (skills 0.05,
experience 0.10, semantic 0.40, location 0.10, preference 0.35) reach 0.998 but don't generalise.

**What changed vs Run 1 (lexical):** the full score rises from 0.944 to 0.981 NDCG@5, and every wanted
posting is now in the top 5 (recall 1.000). Semantic-only rises from 0.908 to 0.935, so the real model
adds meaning the lexical fallback couldn't. The full score still beats every single signal, and every
persona's first match is a grade-3 posting.

**Decision:** keep the spec's default weights. Equal weights score 0.001 higher (one tie-level swap),
and tuning loses on held-out personas in both runs.

**Weak spot found:** for the data-analyst persona, *Business Development Associate* (grade 0) ranks
second. Only one posting in the sample set is relevant to that persona, and the BD role scores well on
experience (entry level), location and job type, which pushes it up even with little skill overlap.
That's the scorer working as designed on a thin pool, but it suggests the target-role signal could
weigh more when it clearly doesn't match. Revisit with more labelled postings rather than tuning to
one case.

**Not measured:** the similarity → 0–100 bounds (`MATCH_SEMANTIC_FLOOR=0.10`, `CEIL=0.60`) weren't
calibrated from this run, which reports rankings, not raw similarities. The live check measured 0.48 for
a related pair and 0.05 for an unrelated one, which sits inside those bounds.

## Agent routing

`python -m app.evaluation.routing [--model]`. Dataset `agent_routing.json`: 24 requests labelled with the
specialists that should handle them (single-agent, multi-agent, and no-agent greetings). Metrics: exact-set
accuracy, micro precision/recall over agents, over-routing (an unneeded agent) and under-routing.

**Keyword fallback router, 2026-12-05.** First run: exact 0.667, precision 0.727, recall 0.923, over-routed
0.292. The misses showed three general faults (the career coach added on "should I" next to a clear
specialist; job search triggered by the word "job" without a search verb; "saved" not matching), which were
fixed as rules, not per-sentence patches. After: **exact 0.958, precision 1.000, recall 0.962, over-routed
0.000, under-routed 0.042.** Because the dataset informed the rules this is in-sample and optimistic. Ten
unseen phrasings route correctly in 9 cases; the miss ("Show me jobs similar to my saved ones") goes to
Application only. The model router is the primary path; the fallback runs only when the model fails.

**Model router, 2026-12-05/06** (owner's machine, Docker, OpenRouter `nvidia/nemotron-3-ultra-550b-a55b:free`,
`--delay 4`; commit `620493b`):

| Router | Exact set | Precision | Recall | Over-routed | Under-routed |
|---|---|---|---|---|---|
| keyword fallback | 0.958 | 1.000 | 0.962 | 0.000 | 0.042 |
| model (Nemotron 3 Ultra, free) | 0.917 | 0.929 | **1.000** | 0.083 | **0.000** |

The model never left out a needed specialist. Both misses added one: Matching for "What skills am I missing
for my top matches?" and Resume for "What should I learn first to get backend roles?". Both are defensible
readings (the first mentions matches; the second can use the resume), and an extra specialist costs latency,
not correctness. The keyword router's higher exact score is in-sample (its rules were refined on this set),
so the two aren't directly comparable. Latency per routing call: median about 5 s, range 2.5–28 s (the
slowest produced 1,286 output tokens, likely reasoning); about 540 input tokens per call.

**Phase 8 additions, 2026-12-06.** Four career-intelligence requests were added (28 items). Before any rule
change the keyword router missed three of them (milestone progress, "which technologies do postings ask
for", "compare my skills with what the posting needs"). General vocabulary for the new scope (milestones,
"my plan", skills/technologies near ask for/need/require) was then added: **exact 0.964, precision 1.000,
recall 0.967.** In-sample, like the rest of this table. The model router has not been re-run on the 28.

## Skill gaps and roadmaps (Phase 8)

No ranking benchmark yet: gap rankings would need labels from people who hire for these roles, and labels
written by the developer would only measure agreement with the developer. What is tested instead
(`tests/test_career_intel.py`) are properties that must hold: market counts are exact on a seeded set;
small samples are flagged; trends appear only with two full windows; "not mentioned" is never reported as
"missing"; gaps are ordered by importance × gap factor; roadmap resources come only from the curated list;
AI-written milestones that promise outcomes, use percentages, drop their skills or name skills outside the
plan are replaced by template text. The owner checked the skill-gap and roadmap pages on the live postings
(2026-12-06) and found them correct; that is a manual check, not a metric.

## RAG retrieval and faithfulness

`python -m app.evaluation.rag [--k 4] [--answers]` (needs the database). Dataset `rag_relevance.json`: the
fictional test resume and two sample postings; 12 answerable questions labelled with the chunk that
answers them (resume section or posting) and 3 unanswerable ones (nothing should be retrieved).

**Run 1: lexical embedder (`hashing:v1`), 2026-12-05.**

| hit@4 | MRR | abstained on unanswerable |
|---|---|---|
| 1.000 | 0.854 | 1/3 |

Every answerable question finds its passage in the top 4; three rank it second to fourth (e.g. "Where did I
do my backend internship?" ranks Summary above Experience, since "internship" doesn't stem to "intern").
On unanswerable questions, word overlap still retrieves loosely related chunks for 2 of 3 ("Do I have a
driving licence?"), which is why the answer prompt also requires saying when the sources don't answer
the question. CI fails if hit@4 drops below 0.9 or MRR below 0.8.

**Faithfulness** (`--answers`, needs an LLM): each answerable question is answered with the production answer
prompt and scored for citation validity, cited-sentence support (≥40% of a cited sentence's content words
appear in the cited passage) and numbers that appear in no source. Not run yet (needs a key); the metric
itself is unit-tested. Every live answer also has invalid citations removed before it's shown.

**Run 2: real embedding model (fastembed MiniLM) and real answers (Nemotron 3 Ultra free), 2026-12-06,**
owner's machine, Docker, commit `58af461` (before contextual headers):

| hit@4 | MRR | abstained on unanswerable |
|---|---|---|
| 0.917 | 0.861 | 2/3 |

Faithfulness over 12 answers: **citation validity 1.000**, cited-sentence support 0.708, **unsupported
numbers 0.00 per answer**, 1.3 cited sentences per answer. Every citation pointed at a real source and no
answer introduced a number absent from the sources. Support at 0.71 is the strict word-overlap heuristic
(paraphrased sentences score lower); it is not an LLM judge.

The real model ignored more irrelevant material than the lexical one (abstained on 2 of 3, vs 1 of 3) but
missed two internship questions. "Where did I do my backend internship?" (rank 3) and "What did I build
during my internship?" (not in the top 4) both retrieved the saved internship *posting* first. The posting
chunk starts with its title ("Backend Engineer Intern at …"), while the resume chunk had no context saying
it was the user's own experience.

**Change (chunker v2): contextual headers.** Each resume chunk now starts with what it is ("Resume,
Experience: work experience, jobs, internships"), and posting chunks with "Saved job posting: …". The
headers avoid filler words: a first version using "my"/"I" matched almost any question and stopped
abstention entirely in lexical mode. Existing indexes rebuild automatically (chunker version in metadata).

Lexical re-run with v2: hit@4 1.000, **MRR 0.917** (was 0.854), abstained 1/3 (unchanged).

**Run 3: real model with chunker v2, 2026-12-06** (owner's machine, commit `082255a`):

| | v1 (Run 2) | v2 (Run 3) |
|---|---|---|
| hit@4 | 0.917 | **1.000** |
| MRR | 0.861 | **0.903** |
| Abstained on unanswerable | 2/3 | 2/3 |
| Citation validity | 1.000 | 1.000 |
| Cited-sentence support | 0.708 | **0.750** |
| Unsupported numbers per answer | 0.00 | 0.00 |

Both internship questions now reach the resume within the top 3 (ranks 3 and 2); the saved internship posting
still ranks first for them, which is defensible since it is about an internship, and the answer step sees
both. "What salary does Google offer new graduates?" still retrieves loosely related chunks; the answer
prompt's rule to say when sources don't answer covers that case.

## Resume parsing (Phase 11)

`python -m app.evaluation.resume_parsing [--model] [--delay 4]`. Dataset `resume_parsing.json`: 8 synthetic
resumes (invented people, colleges and companies) with different layouts, labelled with what a correct parser
should extract. Field accuracy for name, email, phone, location and education; precision/recall/F1 for
experience (title + company), project names and canonical skills; schema validity.

**Rules only, 2026-12-06.** First run: name 0.875, education degree 0.75, education year 0.938, projects
recall 0.729, skills F1 0.95; everything else 1.0, schema validity 8/8. The misses were four general parser
bugs (see DEVELOPMENT_STATUS, Phase 11), fixed with regression tests. After: every field 1.0 except skills
(precision 0.975, recall 0.99, F1 0.981: "Django REST" isn't read as REST APIs). **In-sample:** the fixes were
made after seeing these resumes, so the second run is optimistic. The scorer was also corrected to treat
"Master of Technology" and "M.Tech" as the same degree and to pair two degrees from one college by year.
Not yet run with the real model (`--model`).

## Assistant workflows (Phase 11)

`python -m app.evaluation.agents --delay 6`. Dataset `agent_workflows.json`: 10 requests labelled with the
specialists that should run and the tools they should use. Each runs through the real orchestrator as a
temporary synthetic user (deleted afterwards); results are read from `agent_traces`. Metrics: completion,
routing exact-set, tool recall, tool-call errors, recovery after a failed step, router plans produced by the
model (structured-output validity), seconds and tokens per request.

**Scripted model only so far** (the CI test model, which routes with the keyword rules): 10/10 complete,
routing 9/10, tool recall 0.9. That only shows the harness works; it says nothing about a real model. Its one
miss exposed a keyword-router fault ("Should I focus on backend or ML roles…" went to job search because of
the word "roles"), now fixed and tested. Owner to run with the configured OpenRouter model.

## API performance (Phase 11)

`python -m app.evaluation.performance [--n 20]`, in-process (app + database, no network), 20 calls per
endpoint, temporary user. Run in the development container with **4,014 active postings** (14 demo + 4,000
synthetic, removed afterwards), hashing embedder:

| Endpoint | Median ms (before) | Median ms (after) | p95 ms (after) |
|---|---|---|---|
| Job search (hybrid) | 17.2 | 16.3 | 20.5 |
| Matches list | 13.9 | 14.5 | 18.9 |
| Skill gaps | 85.2 | 9.5 | 11.5 |
| Market insights | 55.7 | 6.4 | 7.8 |
| Analytics | 149.0 | 19.6 | 25.4 |
| Application tracker | 4.3 | 3.1 | 4.1 |

**Owner's machine, 2026-12-06** (Docker Compose on Windows, fastembed MiniLM, **4,857 active real postings**):

| Endpoint | Median ms | p95 ms |
|---|---|---|
| Job search (hybrid) | 27.6 | 38.8 |
| Job search, another query | 24.7 | 31.8 |
| Matches list | 28.4 | 49.5 |
| Skill gaps | 19.4 | 29.5 |
| Market insights | 10.0 | 17.0 |
| Analytics | 40.5 | 223.2 |
| Application tracker | 7.3 | 9.5 |
| Profile | 10.2 | 13.5 |

Market statistics cache: first request 992 ms, then 9.8 ms median (101x). Analytics' p95 includes its first,
uncached computation. One match refresh took 19.5 s in that run: the very first refresh after a rebuild.

**Re-run with per-stage timings, same machine, 4,856 postings:** endpoints 5.6–29.4 ms median (search 22.6,
matches 21.6, skill gaps 15.1, market 9.6, analytics 29.4). Match refresh: **3.4 s cold, 1.9 s, then 0.4 s**.
Cold stages: embedding (model load) 1,467 ms, first database writes 967 ms, candidate pool 251 ms; warm stages:
loading postings 194 ms, scoring 66 ms, saving 90 ms, everything else under 15 ms. So the slow refresh was a
cold start (model load plus cold database caches after a restart), not matching itself. The backend now loads
the embedding model in the background at startup, so the first user doesn't wait for it.

In the development container, "after" caches computed market statistics per role and location (they're the same for every user, and reset
when postings change). Cache effectiveness: first market request 154 ms, then 5.4 ms median (28x). One match
refresh: about 0.4 s. These are development-container numbers; the owner's machine and real postings differ.

## Live AI usage (Phase 10)

`python -m app.cli usage --days N` reads `llm_calls` (metadata only). Owner's machine, 2026-12-06: the
assistant's real model calls succeeded, including tool calling. The failed steps (matching and skill-gap
specialists on 2026-12-05) were OpenRouter free-tier rate limits (`OpenAIRateLimitError`), which the
assistant reported to the user as a rate limit rather than an answer.

## What's still open

- Resume parsing with the real model (`python -m app.evaluation.resume_parsing --model --delay 4`).
- Assistant workflows with the real model (`python -m app.evaluation.agents --delay 6`).
- The model router on the 28-item routing set (`python -m app.evaluation.routing --model --delay 4`).

All three need a fresh OpenRouter daily quota. Every dataset here is small and mostly synthetic or
developer-labelled: the results show the system behaves as designed and catch regressions. They are not
accuracy claims for arbitrary real users.
