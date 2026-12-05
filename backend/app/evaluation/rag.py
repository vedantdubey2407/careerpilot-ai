"""Evaluate retrieval relevance (and, with an LLM, answer faithfulness) for the RAG assistant.

    python -m app.evaluation.rag [--k 4] [--answers]

Needs the database (DATABASE_URL). Indexes the dataset's documents under a temporary user, runs each
question through the production retriever, then deletes the user (and its chunks).

Retrieval: hit@k and MRR on answerable questions; on unanswerable ones, the share that correctly
returned nothing ("abstained").
Faithfulness (--answers, needs LLM_*): each answerable question is answered with the production answer
prompt from the retrieved passages, then scored by `faithfulness()` — citation validity, share of cited
sentences whose words are supported by the cited passage, and numbers not found in any passage.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import uuid
from pathlib import Path
from statistics import mean

from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.orchestrator import SYNTH_SYSTEM, validate_citations
from app.config import get_settings
from app.database.session import get_sessionmaker
from app.integrations.jobs.demo import _PATH as DEMO_PATH
from app.integrations.llm.client import untrusted_block
from app.models import User
from app.services.embedding_service import get_embedder
from app.services.jobs.normalize import html_to_text
from app.services.rag.chunking import chunk_job, chunk_resume
from app.services.rag.service import RagService, Retrieved

DATASET = Path(__file__).resolve().parents[2] / "evaluation" / "datasets" / "rag_relevance.json"
_WORDS = re.compile(r"[a-z0-9][a-z0-9+#.%-]*")
_STOP = set(
    "the a an and or of to in on for with my your i you is are was were be by at as it this that from "
    "have has had do does did what which who where when how not only".split()
)
_NUM = re.compile(r"\b\d+(?:[.,]\d+)?%?")


def _label(r: Retrieved) -> str:
    return f"{r.source_type}:{r.source_id.split('|')[-1]}"


def faithfulness(answer: str, sources: list[dict]) -> dict[str, float]:
    """Heuristic faithfulness for an answer citing [S#] passages (no LLM judge).

    - citation_validity: share of citations that point at a provided source.
    - cited_support: share of cited sentences where ≥40% of their content words appear in the cited passage(s).
    - unsupported_numbers: count of numbers in the answer that appear in no source.
    """
    by_id = {s["id"]: s["snippet"].lower() for s in sources}
    cites = re.findall(r"\[S(\d+)\]", answer)
    valid = [c for c in cites if f"S{c}" in by_id]
    sentences = [s for s in re.split(r"(?<=[.!?])\s+|\n", answer) if "[S" in s]
    supported = 0
    for sent in sentences:
        ids = [f"S{c}" for c in re.findall(r"\[S(\d+)\]", sent) if f"S{c}" in by_id]
        words = {w for w in _WORDS.findall(re.sub(r"\[S\d+\]", "", sent.lower())) if w not in _STOP}
        text = " ".join(by_id[i] for i in ids)
        if ids and words and sum(1 for w in words if w in text) / len(words) >= 0.4:
            supported += 1
    corpus = " ".join(by_id.values())
    nums = [n for n in _NUM.findall(answer) if not re.fullmatch(r"S?\d", n) or len(n) > 1]
    unsupported = [n for n in nums if n not in corpus and not re.fullmatch(r"\d", n)]
    return {
        "citation_validity": len(valid) / len(cites) if cites else 1.0,
        "cited_support": supported / len(sentences) if sentences else 0.0,
        "unsupported_numbers": float(len(unsupported)),
        "cited": float(len(sentences)),
    }


async def _index(rag: RagService, user_id: uuid.UUID, data: dict) -> None:
    chunks = chunk_resume(data["resume_text"])
    for c in chunks:
        c.meta["title"] = f"Your resume, {c.meta['section_title']}"
    # source_id carries the section so results can be labelled per section for scoring.
    for section in {c.meta["section"] for c in chunks}:
        await rag._replace(user_id, "resume", f"eval|{section}", [c for c in chunks if c.meta["section"] == section])
    demo = {j["id"]: j for j in json.loads(DEMO_PATH.read_text())["jobs"]}
    for jid in data["jobs"]:
        j = demo[jid]
        title = f"{j['title']} at {j['company']}"
        chunks = chunk_job(
            html_to_text(j["description"]),
            title=j["title"],
            company=j["company"],
            location=j.get("location"),
            meta={"title": title},
        )
        await rag._replace(user_id, "job", f"eval|{jid}", chunks)
    await rag.db.commit()


async def run(k: int, answers: bool, delay: float = 0.0) -> str:
    data = json.loads(DATASET.read_text())
    emb = get_embedder()
    async with get_sessionmaker()() as db:
        user = User(email=f"rag-eval-{uuid.uuid4().hex[:8]}@example.invalid", hashed_password="!", is_active=False)
        db.add(user)
        await db.commit()
        try:
            rag = RagService(db)
            await _index(rag, user.id, data)
            hits, rrs, abstained, unanswerable, misses = [], [], 0, 0, []
            answered: list[tuple[str, list[Retrieved]]] = []
            for item in data["questions"]:
                res = await rag.retrieve(user.id, item["q"], k=k, sync=False)
                labels = [_label(r) for r in res]
                if not item["relevant"]:
                    unanswerable += 1
                    abstained += not res
                    if res:
                        misses.append(f"- {item['q']!r}: expected nothing, got {labels[:3]}")
                    continue
                rank = next((i + 1 for i, lab in enumerate(labels) if lab in item["relevant"]), None)
                hits.append(rank is not None)
                rrs.append(1 / rank if rank else 0.0)
                if rank != 1:
                    misses.append(f"- {item['q']!r}: relevant at rank {rank}, got {labels[:3]}")
                answered.append((item["q"], res))
            out = [
                f"Dataset: `{DATASET.name}` ({len(hits)} answerable + {unanswerable} unanswerable questions), "
                f"k={k}, embedding model `{emb.model_id}`" + ("" if emb.semantic else " (lexical fallback)"),
                "",
                f"| hit@{k} | MRR | abstained on unanswerable |",
                "|---|---|---|",
                f"| {mean(hits):.3f} | {mean(rrs):.3f} | {abstained}/{unanswerable} |",
                "",
                "Misses:",
                *(misses or ["- none"]),
            ]
            if answers:
                out += ["", await _faithfulness(answered, delay)]
            return "\n".join(out)
        finally:
            await db.delete(user)
            await db.commit()


async def _faithfulness(answered: list[tuple[str, list[Retrieved]]], delay: float = 0.0) -> str:
    if not get_settings().llm_configured:
        return "Faithfulness: skipped (no LLM configured)."
    from app.integrations.llm.chat_model import plain

    rows = []
    for q, res in answered:
        if delay:
            await asyncio.sleep(delay)
        sources = [r.as_card() for r in res]
        block = "\n\n".join(f"[{s['id']}] {s['title']}\n{s['snippet']}" for s in sources) or "(no relevant passages)"
        msg = await plain(0.0).ainvoke(
            [
                SystemMessage(SYNTH_SYSTEM),
                HumanMessage(
                    f"Latest request (standalone): {q}\n\nSpecialist findings:\n(none)\n\n"
                    + untrusted_block("sources", block, 12000)
                ),
            ]
        )
        raw = str(msg.content)
        rows.append(faithfulness(raw, sources))
        validate_citations(raw, sources)
    agg = {k: mean(r[k] for r in rows) for k in rows[0]}
    return (
        f"Faithfulness ({get_settings().LLM_MODEL}, {len(rows)} answers): citation validity "
        f"{agg['citation_validity']:.3f}, cited-sentence support {agg['cited_support']:.3f}, "
        f"unsupported numbers per answer {agg['unsupported_numbers']:.2f}, "
        f"cited sentences per answer {agg['cited']:.1f}."
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--k", type=int, default=4)
    ap.add_argument("--answers", action="store_true", help="also generate answers and score faithfulness (needs LLM)")
    ap.add_argument("--delay", type=float, default=0.0, help="seconds between model calls (free tiers: try 4)")
    a = ap.parse_args()
    print(asyncio.run(run(a.k, a.answers, a.delay)))


if __name__ == "__main__":
    main()
