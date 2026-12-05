"""RAG over the user's own documents: their primary resume and the postings they saved or applied to.

Indexing is lazy and idempotent: `sync()` runs before retrieval and (re)indexes only what changed —
a new primary resume version, a newly liked job, or a different embedding model — and removes
chunks for documents that are gone. Retrieval is hybrid (pgvector cosine + Postgres full text,
combined with reciprocal rank fusion) with a similarity floor, scoped to the user's own chunks.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import DocumentChunk, Job, RecommendationFeedback, Resume, ResumeVersion
from app.models.enums import FeedbackType
from app.services.embedding_service import EmbeddingUnavailableError, get_embedder
from app.services.rag.chunking import CHUNKER_VERSION, Chunk, chunk_job, chunk_resume
from app.utils.logging import get_logger

log = get_logger(__name__)
_WORD = re.compile(r"[a-z0-9][a-z0-9+#.]*")
LIKED = (FeedbackType.saved, FeedbackType.interested, FeedbackType.applied)


@dataclass
class Retrieved:
    id: str  # citation id shown to the model and the user: S1, S2, ...
    chunk_id: uuid.UUID
    source_type: str  # resume | job
    source_id: str
    title: str
    content: str
    similarity: float | None
    keyword_rank: float | None

    def as_card(self) -> dict:
        return {
            "id": self.id,
            "source_type": self.source_type,
            "source_id": self.source_id,
            "title": self.title,
            "snippet": self.content[:400],
        }


class RagService:
    def __init__(self, db: AsyncSession):
        self.db = db

    # ------------------------------------------------------------------ indexing
    async def _replace(self, user_id: uuid.UUID, source_type: str, source_id: str, chunks: list[Chunk]) -> int:
        await self.db.execute(
            delete(DocumentChunk).where(
                DocumentChunk.user_id == user_id,
                DocumentChunk.source_type == source_type,
                DocumentChunk.source_id == source_id,
            )
        )
        if not chunks:
            return 0
        emb = get_embedder()
        vecs = await emb.embed([c.content for c in chunks])
        for i, (c, v) in enumerate(zip(chunks, vecs, strict=True)):
            self.db.add(
                DocumentChunk(
                    user_id=user_id,
                    source_type=source_type,
                    source_id=source_id,
                    chunk_index=i,
                    content=c.content,
                    meta=c.meta,
                    model=emb.model_id,
                    embedding=v,
                )
            )
        return len(chunks)

    async def sync(self, user_id: uuid.UUID) -> dict[str, int]:
        """Bring the user's index up to date. Returns counts of re-indexed documents."""
        try:
            model = get_embedder().model_id
        except EmbeddingUnavailableError:
            return {"resume": 0, "job": 0}
        indexed = {
            (st, sid): (m, meta)
            for st, sid, m, meta in (
                await self.db.execute(
                    select(
                        DocumentChunk.source_type, DocumentChunk.source_id, DocumentChunk.model, DocumentChunk.meta
                    ).where(DocumentChunk.user_id == user_id, DocumentChunk.chunk_index == 0)
                )
            ).all()
        }
        done = {"resume": 0, "job": 0}

        # Resume: the latest version of the primary resume.
        resume = (
            await self.db.execute(select(Resume).where(Resume.user_id == user_id, Resume.is_primary.is_(True)))
        ).scalar_one_or_none()
        version = (
            (
                await self.db.execute(
                    select(ResumeVersion)
                    .where(ResumeVersion.resume_id == resume.id)
                    .order_by(ResumeVersion.version_number.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            if resume
            else None
        )
        current = indexed.get(("resume", str(resume.id))) if resume else None
        for st, sid in [k for k in indexed if k[0] == "resume" and (resume is None or k[1] != str(resume.id))]:
            await self._replace(user_id, st, sid, [])
        if resume and version and version.extracted_text:
            stale = (
                current is None
                or current[0] != model
                or current[1].get("version_id") != str(version.id)
                or current[1].get("chunker") != CHUNKER_VERSION
            )
            if stale:
                chunks = chunk_resume(version.extracted_text)
                for c in chunks:
                    c.meta.update(
                        title=f"Your resume ({resume.original_filename}), {c.meta['section_title']}",
                        version_id=str(version.id),
                        version_number=version.version_number,
                        chunker=CHUNKER_VERSION,
                    )
                await self._replace(user_id, "resume", str(resume.id), chunks)
                done["resume"] = 1

        # Jobs the user saved, marked interested or applied to (latest feedback wins).
        rows = (
            await self.db.execute(
                select(RecommendationFeedback.job_id, RecommendationFeedback.feedback)
                .where(RecommendationFeedback.user_id == user_id)
                .order_by(RecommendationFeedback.created_at, RecommendationFeedback.id)
            )
        ).all()
        state: dict[uuid.UUID, FeedbackType] = {}
        for jid, fb in rows:
            state[jid] = fb
        liked = {str(j) for j, f in state.items() if f in LIKED}
        for st, sid in [k for k in indexed if k[0] == "job" and k[1] not in liked]:
            await self._replace(user_id, st, sid, [])
        todo = [
            j
            for j in liked
            if ("job", j) not in indexed
            or indexed[("job", j)][0] != model
            or indexed[("job", j)][1].get("chunker") != CHUNKER_VERSION
        ]
        if todo:
            jobs = (await self.db.execute(select(Job).where(Job.id.in_([uuid.UUID(j) for j in todo])))).scalars()
            for job in jobs:
                title = f"{job.title} at {job.company}" + (f" ({job.location})" if job.location else "")
                meta = {"title": title, "url": job.url, "is_demo": job.is_demo, "chunker": CHUNKER_VERSION}
                chunks = chunk_job(
                    job.description, title=job.title, company=job.company, location=job.location, meta=meta
                )
                await self._replace(user_id, "job", str(job.id), chunks)
                done["job"] += 1
        if done["resume"] or done["job"]:
            await self.db.commit()
            log.info("rag_index_synced", **done)
        return done

    # ------------------------------------------------------------------ retrieval
    async def retrieve(
        self,
        user_id: uuid.UUID,
        query: str,
        *,
        k: int = 6,
        source_types: list[str] | None = None,
        sync: bool = True,
    ) -> list[Retrieved]:
        """`sync=False` skips the index refresh (evaluation indexes its own fixed documents)."""
        s = get_settings()
        if sync:
            await self.sync(user_id)
        scope = [DocumentChunk.user_id == user_id]
        if source_types:
            scope.append(DocumentChunk.source_type.in_(source_types))
        cand = 30
        sem: list[tuple[uuid.UUID, float]] = []
        floor = s.SEARCH_MIN_SIMILARITY
        try:
            emb = get_embedder()
            qv = (await emb.embed([query]))[0]
            if not emb.semantic:
                floor = s.SEARCH_MIN_SIMILARITY_LEXICAL
            dist = DocumentChunk.embedding.cosine_distance(qv).label("d")
            for cid, d in (
                await self.db.execute(
                    select(DocumentChunk.id, dist)
                    .where(*scope, DocumentChunk.model == emb.model_id)
                    .order_by(dist)
                    .limit(cand)
                )
            ).all():
                if 1 - float(d) >= floor:
                    sem.append((cid, 1 - float(d)))
        except EmbeddingUnavailableError:
            pass
        kw: list[tuple[uuid.UUID, float]] = []
        words = [w for w in _WORD.findall(query.lower()) if len(w) > 1][:20]
        if words:
            tsq = func.to_tsquery("english", " | ".join(f"'{w}'" for w in words))
            tsv = func.to_tsvector("english", DocumentChunk.content)
            rank = func.ts_rank_cd(tsv, tsq, 32).label("r")
            kw = [
                (cid, float(r))
                for cid, r in (
                    await self.db.execute(
                        select(DocumentChunk.id, rank)
                        .where(*scope, tsv.op("@@")(tsq))
                        .order_by(rank.desc())
                        .limit(cand)
                    )
                ).all()
            ]
        rrf: dict[uuid.UUID, float] = {}
        for weight, leg in ((s.SEARCH_SEMANTIC_WEIGHT, sem), (s.SEARCH_KEYWORD_WEIGHT, kw)):
            for rank_i, (cid, _) in enumerate(leg):
                rrf[cid] = rrf.get(cid, 0.0) + weight / (s.SEARCH_RRF_K + rank_i + 1)
        if not rrf:
            return []
        top = sorted(rrf, key=lambda c: -rrf[c])[:k]
        rows = {
            c.id: c for c in (await self.db.execute(select(DocumentChunk).where(DocumentChunk.id.in_(top)))).scalars()
        }
        sims, ranks = dict(sem), dict(kw)
        out = []
        for i, cid in enumerate(top, start=1):
            c = rows[cid]
            out.append(
                Retrieved(
                    id=f"S{i}",
                    chunk_id=cid,
                    source_type=c.source_type,
                    source_id=c.source_id,
                    title=str(c.meta.get("title") or c.source_type),
                    content=c.content,
                    similarity=sims.get(cid),
                    keyword_rank=ranks.get(cid),
                )
            )
        return out

    async def counts(self, user_id: uuid.UUID) -> dict[str, int]:
        rows = (
            await self.db.execute(
                select(DocumentChunk.source_type, func.count(func.distinct(DocumentChunk.source_id)))
                .where(DocumentChunk.user_id == user_id)
                .group_by(DocumentChunk.source_type)
            )
        ).all()
        return {st: n for st, n in rows}


def format_sources(chunks: list[Retrieved]) -> str:
    """Sources block for prompts. Wrapped as untrusted data by the caller."""
    return "\n\n".join(f"[{c.id}] {c.title}\n{c.content}" for c in chunks)
