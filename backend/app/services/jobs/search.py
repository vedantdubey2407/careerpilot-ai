"""Hybrid job retrieval: Postgres full-text + pgvector cosine, fused with weighted Reciprocal Rank Fusion.

score(job) = w_sem / (k + rank_semantic) + w_kw / (k + rank_keyword)

Both legs apply the same metadata filters in SQL, so fusion only ever sees eligible postings. Every
result carries an explanation: its rank in each leg, cosine similarity, which query terms matched, and
each leg's contribution, so the ordering is inspectable. If embeddings are unavailable, search degrades
to keyword-only and says so in `notes`.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import Select, and_, exists, func, literal, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Job, JobEmbedding, JobSkill, Skill
from app.models.enums import ExperienceLevel, WorkMode
from app.services.embedding_service import EmbeddingUnavailableError, get_embedder
from app.services.jobs.query_parser import LOCATION_SYNONYMS, SearchCriteria

Mode = Literal["hybrid", "keyword", "semantic"]
_WORD = re.compile(r"[a-z0-9+#]+")
_REMOTE_OPEN = ["worldwide", "anywhere", "global"]
_REGION_OF = {"India": ["india", "asia", "apac", "worldwide", "anywhere", "global"]}


@dataclass
class Explanation:
    keyword_rank: int | None = None
    semantic_rank: int | None = None
    similarity: float | None = None
    keyword_score: float | None = None
    matched_terms: list[str] = field(default_factory=list)
    keyword_contribution: float = 0.0
    semantic_contribution: float = 0.0
    score: float = 0.0


@dataclass
class SearchResult:
    jobs: list[tuple[Job, Explanation]]
    total: int
    mode_used: Mode
    semantic_available: bool
    embedding_model: str | None
    notes: list[str]


def _filters(c: SearchCriteria, include_demo: bool) -> list:
    conds: list = [Job.is_active.is_(True), Job.duplicate_of_id.is_(None)]
    if not include_demo:
        conds.append(Job.is_demo.is_(False))
    if c.work_modes:
        conds.append(Job.work_mode.in_(c.work_modes))
    if c.employment_types:
        conds.append(Job.employment_type.in_(c.employment_types))
    if c.experience_levels:
        # A posting that doesn't state a level isn't excluded; the UI labels it "level not stated".
        conds.append(
            or_(Job.experience_level.in_(c.experience_levels), Job.experience_level == ExperienceLevel.unknown)
        )
    if c.locations:
        place: list = []
        for loc in c.locations:
            for term in LOCATION_SYNONYMS.get(loc, [loc.lower()]):
                place.append(Job.location.ilike(f"%{term}%"))
            place.append(func.lower(func.coalesce(Job.country, "")) == loc.lower())
        if c.remote_ok:
            regions = {r for loc in c.locations for r in _REGION_OF.get(loc, [])} | set(_REMOTE_OPEN)
            place.append(
                and_(
                    Job.work_mode == WorkMode.remote,
                    or_(
                        Job.location.is_(None),
                        *[Job.location.ilike(f"%{r}%") for r in regions],
                        *[Job.location.ilike(f"%{loc}%") for loc in c.locations],
                    ),
                )
            )
        conds.append(or_(*place))
    for sk in c.skills:
        conds.append(exists().where(JobSkill.job_id == Job.id, JobSkill.skill_id == Skill.id, Skill.name == sk))
    if c.companies:
        conds.append(or_(*[Job.company.ilike(f"%{co}%") for co in c.companies]))
    if c.posted_within_days:
        since = datetime.now(UTC) - timedelta(days=c.posted_within_days)
        conds.append(func.coalesce(Job.posted_at, Job.retrieved_at) >= since)
    if c.salary_min is not None:
        conds.append(func.coalesce(Job.salary_max, Job.salary_min) >= c.salary_min)
    return conds


def _tsquery(q: str):
    """OR of stemmed terms: recall-friendly; ts_rank_cd still rewards postings matching more terms."""
    words = [w for w in _WORD.findall(q.lower()) if len(w) > 1][:20]
    if not words:
        return None
    return func.to_tsquery("english", " | ".join(f"'{w}'" for w in words)), words


async def hybrid_search(
    db: AsyncSession,
    criteria: SearchCriteria,
    *,
    mode: Mode = "hybrid",
    limit: int = 20,
    offset: int = 0,
    query_vector: list[float] | None = None,
) -> SearchResult:
    s = get_settings()
    conds = _filters(criteria, include_demo=s.DEMO_JOBS_ENABLED)
    notes: list[str] = []
    n_cand = s.SEARCH_CANDIDATES
    query_text = criteria.text.strip()

    # ---------- keyword leg
    kw_rank: dict[uuid.UUID, tuple[int, float]] = {}
    terms: list[str] = []
    if mode in ("hybrid", "keyword") and query_text:
        tq = _tsquery(query_text)
        if tq is not None:
            tsq, terms = tq
            rank = func.ts_rank_cd(Job.search_vector, tsq, 32).label("rank")
            rows = (
                await db.execute(
                    select(Job.id, rank)
                    .where(*conds, Job.search_vector.op("@@")(tsq))
                    .order_by(rank.desc())
                    .limit(n_cand)
                )
            ).all()
            kw_rank = {jid: (i + 1, float(r)) for i, (jid, r) in enumerate(rows)}

    # ---------- semantic leg
    sem_rank: dict[uuid.UUID, tuple[int, float]] = {}
    semantic_available = False
    model_id: str | None = None
    if mode in ("hybrid", "semantic") and (query_text or query_vector is not None):
        try:
            embedder = get_embedder()
            model_id = embedder.model_id
            vec = query_vector if query_vector is not None else (await embedder.embed([query_text]))[0]
            semantic_available = True
            if not embedder.semantic:
                notes.append("Similarity uses a lexical fallback model (word overlap, not meaning) on this server.")
            dist = JobEmbedding.embedding.cosine_distance(vec).label("dist")
            await db.execute(text(f"SET LOCAL hnsw.ef_search = {max(40, min(1000, n_cand))}"))
            rows = (
                await db.execute(
                    select(Job.id, dist)
                    .join(
                        JobEmbedding,
                        and_(
                            JobEmbedding.job_id == Job.id,
                            JobEmbedding.kind == "combined",
                            JobEmbedding.model == embedder.model_id,
                        ),
                    )
                    .where(*conds)
                    .order_by(dist)
                    .limit(n_cand)
                )
            ).all()
            floor = s.SEARCH_MIN_SIMILARITY if embedder.semantic else s.SEARCH_MIN_SIMILARITY_LEXICAL
            kept = [(jid, 1.0 - float(d)) for jid, d in rows]
            # A semantic hit below the floor only counts if the keyword leg also found it.
            kept = [(jid, sim) for jid, sim in kept if sim >= floor or jid in kw_rank]
            sem_rank = {jid: (i + 1, sim) for i, (jid, sim) in enumerate(kept)}
        except EmbeddingUnavailableError as exc:
            notes.append(f"Semantic search is unavailable ({exc}); showing keyword matches only.")
            if mode == "semantic":
                mode = "keyword"

    # ---------- no text query: newest first
    if not query_text and query_vector is None:
        total = (await db.execute(select(func.count()).select_from(Job).where(*conds))).scalar_one()
        jobs = (
            (
                await db.execute(
                    select(Job)
                    .where(*conds)
                    .order_by(func.coalesce(Job.posted_at, Job.retrieved_at).desc(), Job.id)
                    .offset(offset)
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return SearchResult([(j, Explanation()) for j in jobs], total, mode, False, None, notes)

    # ---------- fusion
    k = s.SEARCH_RRF_K
    w_sem = s.SEARCH_SEMANTIC_WEIGHT if mode != "keyword" else 0.0
    w_kw = s.SEARCH_KEYWORD_WEIGHT if mode != "semantic" else 0.0
    if mode == "hybrid" and not semantic_available:
        w_kw, mode_used = 1.0, "keyword"
    else:
        mode_used = mode
    ids = set(kw_rank) | (set(sem_rank) if w_sem else set())
    scored: list[tuple[uuid.UUID, Explanation]] = []
    for jid in ids:
        e = Explanation()
        if jid in kw_rank:
            e.keyword_rank, e.keyword_score = kw_rank[jid]
            e.keyword_contribution = w_kw / (k + e.keyword_rank)
        if jid in sem_rank and w_sem:
            e.semantic_rank, e.similarity = sem_rank[jid]
            e.semantic_contribution = w_sem / (k + e.semantic_rank)
        e.score = e.keyword_contribution + e.semantic_contribution
        scored.append((jid, e))
    scored.sort(key=lambda x: (-x[1].score, str(x[0])))
    page = scored[offset : offset + limit]
    by_id = {j.id: j for j in (await db.execute(select(Job).where(Job.id.in_([p[0] for p in page])))).scalars().all()}
    out: list[tuple[Job, Explanation]] = []
    for jid, e in page:
        job = by_id.get(jid)
        if job is None:
            continue
        hay = f"{job.title} {job.description}".lower()
        e.matched_terms = [t for t in terms if re.search(rf"\b{re.escape(t)}", hay)]
        out.append((job, e))
    return SearchResult(out, len(scored), mode_used, semantic_available, model_id, notes)  # type: ignore[arg-type]


async def similar_jobs(db: AsyncSession, job: Job, limit: int = 5) -> list[tuple[Job, float]]:
    try:
        model = get_embedder().model_id
    except EmbeddingUnavailableError:
        return []
    mine = (
        await db.execute(
            select(JobEmbedding.embedding).where(
                JobEmbedding.job_id == job.id, JobEmbedding.model == model, JobEmbedding.kind == "combined"
            )
        )
    ).scalar_one_or_none()
    if mine is None:
        return []
    dist = JobEmbedding.embedding.cosine_distance(mine).label("dist")
    q: Select = (
        select(Job, dist)
        .join(
            JobEmbedding,
            and_(JobEmbedding.job_id == Job.id, JobEmbedding.model == model, JobEmbedding.kind == "combined"),
        )
        .where(
            Job.id != job.id,
            Job.is_active.is_(True),
            Job.duplicate_of_id.is_(None),
            Job.is_demo.is_(False) if not get_settings().DEMO_JOBS_ENABLED else literal(True),
        )
        .order_by(dist)
        .limit(limit)
    )
    return [(j, 1.0 - float(d)) for j, d in (await db.execute(q)).all()]
