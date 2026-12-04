# Evaluation

Rule: only numbers produced by running the code go in this file, each with the data, model and commit
that produced it. Nothing is estimated or carried over from elsewhere.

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

**Run 2: real embedding model (`fastembed:sentence-transformers/all-MiniLM-L6-v2`).** Not run yet.
The build environment couldn't download the model. See DEVELOPMENT_STATUS.md, "Live verification".
Record the table here with the date and commit, and tune `SEARCH_MIN_SIMILARITY` from the
similarity distribution of relevant vs non-relevant hits.

## Resume parsing

Field-level extraction is checked in `tests/test_resume_files.py` against a fictional fixture in both
PDF and DOCX form: exact name, email, phone, location, institution, degree, graduation year, grade,
title, company, internship type, project names, certification and achievement counts, skill
recall ≥ 95% and no unexpected skills. That's a regression check on one layout, not a benchmark across
resume formats.

## Still to come

Recommendation ranking (NDCG@k, Phase 6), RAG faithfulness and context relevance (Phase 7), agent tool
selection and completion rates (Phase 7), latency and token usage (Phase 10).
