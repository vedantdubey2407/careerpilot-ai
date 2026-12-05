"""Compare keyword, semantic and hybrid job retrieval on a labelled query set.

    python -m app.evaluation.retrieval [--dataset evaluation/datasets/job_search_relevance.json] [--k 5]

Requires the dataset's jobs to be ingested (for the bundled set: DEMO_JOBS_ENABLED=true, then
`python -m app.cli ingest`). Prints a Markdown table with the embedding model used. Results depend on
the model: record which one produced each table (docs/EVALUATION.md).
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from statistics import mean

from sqlalchemy import select

from app.database.session import dispose_engine, get_sessionmaker
from app.evaluation.metrics import mrr, ndcg_at_k, precision_at_k, recall_at_k
from app.models import Job
from app.services.embedding_service import get_embedder
from app.services.jobs.query_parser import SearchCriteria
from app.services.jobs.search import hybrid_search


async def evaluate(dataset: Path, k: int) -> str:
    data = json.loads(await asyncio.to_thread(dataset.read_text))
    rows: dict[str, dict[str, list[float]]] = {}
    async with get_sessionmaker()() as db:
        all_jobs = (await db.execute(select(Job))).scalars().all()
        ext = {j.id: j.external_id for j in all_jobs}
        unlabelled = sum(1 for j in all_jobs if not j.is_demo)
        for mode in ("keyword", "semantic", "hybrid"):
            m: dict[str, list[float]] = {"P@k": [], "R@k": [], "MRR": [], "NDCG@k": []}
            for q in data["queries"]:
                # Free text only: isolates retrieval quality from the query parser's filters.
                res = await hybrid_search(db, SearchCriteria(text=q["query"]), mode=mode, limit=50)  # type: ignore[arg-type]
                ranked = [ext[j.id] for j, _ in res.jobs]
                rel = q["relevant"]
                m["P@k"].append(precision_at_k(ranked, rel, k))
                m["R@k"].append(recall_at_k(ranked, rel, k))
                m["MRR"].append(mrr(ranked, rel))
                m["NDCG@k"].append(ndcg_at_k(ranked, rel, k))
            rows[mode] = m
    emb = get_embedder()
    out = []
    if unlabelled:
        out += [
            f"WARNING: {unlabelled} non-sample postings are in the database. The labels only cover the sample",
            "postings, so these results understate quality. Run on a database with only the sample data.",
            "",
        ]
    out += [
        f"Dataset: `{dataset.name}` ({len(data['queries'])} queries), k={k}, embedding model: `{emb.model_id}`"
        + ("" if emb.semantic else " (lexical fallback, not semantic)"),
        "",
        f"| Mode | Precision@{k} | Recall@{k} | MRR | NDCG@{k} |",
        "|---|---|---|---|---|",
    ]
    for mode, m in rows.items():
        out.append(
            f"| {mode} | {mean(m['P@k']):.3f} | {mean(m['R@k']):.3f} | {mean(m['MRR']):.3f} | {mean(m['NDCG@k']):.3f} |"
        )
    await dispose_engine()
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="evaluation/datasets/job_search_relevance.json")
    ap.add_argument("--k", type=int, default=5)
    a = ap.parse_args()
    print(asyncio.run(evaluate(Path(a.dataset), a.k)))


if __name__ == "__main__":
    main()
