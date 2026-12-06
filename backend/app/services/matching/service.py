"""Recommendation generation, listing and feedback.

Generation:
1. Build the candidate's features (resume profile, skills, preferences) and embed their profile text.
2. Collect a candidate pool of active postings: nearest by embedding, plus postings that share skills
   with the candidate, plus anything the user saved, marked interested or applied to.
3. Drop postings the user dismissed or marked not relevant (and exact duplicates), score the rest with
   the deterministic scorer, cap postings per company for diversity, and store the top N with their full
   breakdown. Re-running is idempotent: rows are upserted and stale ones removed.

Feedback is stored as history; the latest entry per job is the current state. It feeds back into the
preference component (similarity to liked vs dismissed postings, dismissed companies) and suppression.
"""

from __future__ import annotations

import math
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import and_, delete, func, literal, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.models import (
    Job,
    JobEmbedding,
    JobSkill,
    Recommendation,
    RecommendationFeedback,
    UserProfile,
)
from app.models.enums import FeedbackType
from app.repositories.resume_repository import CandidateRepository
from app.services.embedding_service import EmbeddingUnavailableError, get_embedder
from app.services.matching.features import candidate_embedding_text, candidate_features, job_features
from app.services.matching.scorer import SCORING_VERSION, FeedbackSignal, MatchResult, match
from app.services.memory.service import MemoryService
from app.utils.logging import get_logger

log = get_logger(__name__)

POSITIVE = {FeedbackType.saved, FeedbackType.interested, FeedbackType.applied}
NEGATIVE = {FeedbackType.dismissed, FeedbackType.not_relevant}


@dataclass
class GenerateResult:
    generated: int
    scored: int
    pool: int
    excluded_by_feedback: int
    semantic_available: bool
    embedding_model: str | None
    notes: list[str] = field(default_factory=list)
    generated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    timings_ms: dict[str, float] = field(default_factory=dict)  # per stage, for performance monitoring


def _cos(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class RecommendationService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.cand = CandidateRepository(db)

    # ------------------------------------------------------------------ feedback state
    async def feedback_state(self, user_id: uuid.UUID) -> dict[uuid.UUID, FeedbackType]:
        """Latest feedback per job."""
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
        return state

    def _visible(self):
        s = get_settings()
        return and_(
            Job.is_active.is_(True),
            Job.duplicate_of_id.is_(None),
            Job.is_demo.is_(False) if not s.DEMO_JOBS_ENABLED else literal(True),
        )

    async def add_feedback(
        self, user_id: uuid.UUID, job_id: uuid.UUID, feedback: FeedbackType, rating: float | None
    ) -> RecommendationFeedback:
        job = await self.db.get(Job, job_id)
        if job is None or (job.is_demo and not get_settings().DEMO_JOBS_ENABLED):
            raise NotFoundError("Job not found.")
        rec_id = (
            await self.db.execute(
                select(Recommendation.id).where(Recommendation.user_id == user_id, Recommendation.job_id == job_id)
            )
        ).scalar_one_or_none()
        row = RecommendationFeedback(
            user_id=user_id, job_id=job_id, recommendation_id=rec_id, feedback=feedback, rating=rating
        )
        self.db.add(row)
        from app.services import applications

        await applications.sync_from_feedback(self.db, user_id, job_id, feedback)
        await self.db.commit()
        await self.db.refresh(row)
        log.info("recommendation_feedback", feedback=feedback.value, has_recommendation=rec_id is not None)
        if rec_id is None and feedback in POSITIVE:
            # Saved from search: refresh matches so the job gets a score (liked jobs are always kept).
            try:
                await self.generate(user_id)
            except AppError:
                pass  # no profile yet: the feedback is still recorded
        return row

    async def clear_feedback(self, user_id: uuid.UUID, job_id: uuid.UUID) -> int:
        res = await self.db.execute(
            delete(RecommendationFeedback).where(
                RecommendationFeedback.user_id == user_id, RecommendationFeedback.job_id == job_id
            )
        )
        await self.db.commit()
        return int(getattr(res, "rowcount", 0) or 0)

    # ------------------------------------------------------------------ generation
    async def generate(self, user_id: uuid.UUID) -> GenerateResult:
        s = get_settings()
        prefs = (await self.db.execute(select(UserProfile).where(UserProfile.user_id == user_id))).scalar_one_or_none()
        profile = await self.cand.get_profile(user_id)
        skills = await self.cand.list_skills(user_id)
        if profile is None and not skills:
            raise AppError(
                "Upload a resume (or add skills to your profile) before generating matches.",
                code="profile_incomplete",
                status_code=409,
            )
        notes: list[str] = []
        t0 = last = time.perf_counter()
        timings: dict[str, float] = {}

        def mark(stage: str) -> None:
            nonlocal last
            now = time.perf_counter()
            timings[stage] = round((now - last) * 1000, 1)
            last = now

        remembered = await MemoryService(self.db).job_preferences(user_id)
        feats, exp = candidate_features(prefs, profile, skills, remembered=remembered)
        if remembered:
            used = "; ".join(f"{k.replace('_', ' ')}: {', '.join(v)}" for k, v in remembered.items())
            notes.append(f"Also using remembered preferences ({used}). Manage them on the Memory page.")
        if profile is not None and exp is not None:
            profile.total_experience_months = exp.total_months if exp.dated_roles else None
            notes.extend(exp.notes)
        if not skills:
            notes.append("Your profile has no skills yet, so skill fit will be low for every posting.")

        # Candidate embedding
        vec: list[float] | None = None
        model_id: str | None = None
        lexical = False
        try:
            emb = get_embedder()
            text = candidate_embedding_text(prefs, profile, skills)
            if text.strip():
                vec = (await emb.embed([text]))[0]
                model_id, lexical = emb.model_id, not emb.semantic
                if profile is not None:
                    profile.embedding, profile.embedding_model = vec, model_id
                if lexical:
                    notes.append("Profile similarity uses the lexical fallback embedder (word overlap, not meaning).")
        except EmbeddingUnavailableError as exc:
            notes.append(f"Profile similarity is unavailable ({exc}); scores use the other four components.")

        mark("profile_and_embedding")
        fb_state = await self.feedback_state(user_id)
        excluded = {jid for jid, f in fb_state.items() if f in NEGATIVE}
        liked = {jid for jid, f in fb_state.items() if f in POSITIVE}

        # ---- pool
        pool: dict[uuid.UUID, float | None] = {}
        sims: dict[uuid.UUID, float] = {}
        vis = self._visible()
        if vec is not None:
            dist = JobEmbedding.embedding.cosine_distance(vec).label("dist")
            rows = (
                await self.db.execute(
                    select(Job.id, dist)
                    .join(
                        JobEmbedding,
                        and_(
                            JobEmbedding.job_id == Job.id,
                            JobEmbedding.model == model_id,
                            JobEmbedding.kind == "combined",
                        ),
                    )
                    .where(vis)
                    .order_by(dist)
                    .limit(s.MATCH_POOL_SIZE)
                )
            ).all()
            for jid, d in rows:
                sims[jid] = 1.0 - float(d)
                pool[jid] = sims[jid]
        if skills:
            overlap = func.count(JobSkill.id).label("n")
            rows = (
                await self.db.execute(
                    select(Job.id, overlap)
                    .join(JobSkill, JobSkill.job_id == Job.id)
                    .where(vis, JobSkill.skill_id.in_([cs.skill_id for cs in skills]))
                    .group_by(Job.id)
                    .order_by(overlap.desc(), func.coalesce(Job.posted_at, Job.retrieved_at).desc())
                    .limit(s.MATCH_POOL_SIZE)
                )
            ).all()
            for jid, _ in rows:
                pool.setdefault(jid, None)
        for jid in liked:
            pool.setdefault(jid, None)
        n_pool = len(pool)
        mark("candidate_pool")
        ids = [jid for jid in pool if jid not in excluded]
        if not ids:
            await self._replace(user_id, [])
            notes.append(
                "No active postings to match against yet." if n_pool == 0 else "Every candidate posting was dismissed."
            )
            return GenerateResult(0, 0, n_pool, len(excluded & set(pool)), vec is not None, model_id, notes)

        # Similarities for pool members found only via skills.
        missing = [jid for jid in ids if jid not in sims]
        if vec is not None and missing:
            dist = JobEmbedding.embedding.cosine_distance(vec)
            for jid, d in (
                await self.db.execute(
                    select(JobEmbedding.job_id, dist).where(
                        JobEmbedding.job_id.in_(missing),
                        JobEmbedding.model == model_id,
                        JobEmbedding.kind == "combined",
                    )
                )
            ).all():
                sims[jid] = 1.0 - float(d)

        mark("similarities")
        # Scoring doesn't need the raw provider payload or the search index column; both can be large.
        jobs = list(
            (
                await self.db.execute(
                    select(Job).where(Job.id.in_(ids)).options(defer(Job.raw), defer(Job.search_vector))
                )
            )
            .scalars()
            .unique()
            .all()
        )
        mark("load_postings")

        # Feedback vectors (liked / disliked postings) for the preference component.
        signal_ids = [jid for jid in fb_state if jid in liked or jid in excluded]
        fb_vecs: dict[uuid.UUID, list[float]] = {}
        if model_id and signal_ids:
            for jid, v in (
                await self.db.execute(
                    select(JobEmbedding.job_id, JobEmbedding.embedding).where(
                        JobEmbedding.job_id.in_(signal_ids),
                        JobEmbedding.model == model_id,
                        JobEmbedding.kind == "combined",
                    )
                )
            ).all():
                fb_vecs[jid] = list(v)
        job_vecs: dict[uuid.UUID, list[float]] = {}
        if fb_vecs:
            for jid, v in (
                await self.db.execute(
                    select(JobEmbedding.job_id, JobEmbedding.embedding).where(
                        JobEmbedding.job_id.in_(ids), JobEmbedding.model == model_id, JobEmbedding.kind == "combined"
                    )
                )
            ).all():
                job_vecs[jid] = list(v)
        fb_companies = {}
        if fb_state:
            for jid, co in (await self.db.execute(select(Job.id, Job.company).where(Job.id.in_(list(fb_state))))).all():
                fb_companies[jid] = co.lower()
        dismissed_cos = {fb_companies[j] for j in excluded if j in fb_companies}
        liked_cos = {fb_companies[j] for j in liked if j in fb_companies}

        weights = s.match_weights()
        floor, ceil = (
            (s.MATCH_SEMANTIC_FLOOR_LEXICAL, s.MATCH_SEMANTIC_CEIL_LEXICAL)
            if lexical
            else (s.MATCH_SEMANTIC_FLOOR, s.MATCH_SEMANTIC_CEIL)
        )
        mark("feedback_vectors")
        scored: list[tuple[Job, MatchResult]] = []
        for job in jobs:
            fb = None
            if fb_state:
                jv = job_vecs.get(job.id)
                lk = [fb_vecs[j] for j in liked if j in fb_vecs and j != job.id]
                dk = [fb_vecs[j] for j in excluded if j in fb_vecs and j != job.id]
                fb = FeedbackSignal(
                    liked_similarity=max((_cos(jv, v) for v in lk), default=None) if jv else None,
                    disliked_similarity=max((_cos(jv, v) for v in dk), default=None) if jv else None,
                    liked_count=len(lk),
                    disliked_count=len(dk),
                    company_dismissed=job.company.lower() in dismissed_cos,
                    company_liked=job.company.lower() in liked_cos,
                )
            r = match(
                feats,
                job_features(job),
                similarity=sims.get(job.id),
                weights=weights,
                feedback=fb,
                semantic_floor=floor,
                semantic_ceil=ceil,
                lexical=lexical,
                caps=s.match_caps(),
            )
            scored.append((job, r))

        # Rank, then de-duplicate identical title+company and cap per company. Jobs the user flagged
        # positively are always kept so their breakdown stays available.
        scored.sort(key=lambda x: (-x[1].score, -(sims.get(x[0].id) or 0), str(x[0].id)))
        keep: list[tuple[Job, MatchResult]] = []
        seen: set[tuple[str, str]] = set()
        per_co: dict[str, int] = {}
        for job, r in scored:
            key = (job.title.strip().lower(), job.company.strip().lower())
            co = key[1]
            if job.id in liked:
                keep.append((job, r))
                seen.add(key)
                continue
            if key in seen or per_co.get(co, 0) >= s.MATCH_MAX_PER_COMPANY:
                continue
            if sum(1 for j, _ in keep if j.id not in liked) >= s.MATCH_STORE_LIMIT:
                continue
            seen.add(key)
            per_co[co] = per_co.get(co, 0) + 1
            keep.append((job, r))
        mark("scoring")
        await self._replace(user_id, keep)
        scores = [r.score for _, r in keep]
        from app.models import RecommendationRun

        self.db.add(
            RecommendationRun(
                user_id=user_id,
                scored=len(scored),
                kept=len(keep),
                avg_score=round(sum(scores) / len(scores), 1) if scores else None,
                top_score=round(max(scores), 1) if scores else None,
                strong=sum(1 for x in scores if x >= 75),
                scoring_version=SCORING_VERSION,
            )
        )
        await self.db.commit()
        mark("save")
        log.info(
            "recommendations_generated",
            pool=n_pool,
            scored=len(scored),
            stored=len(keep),
            semantic=vec is not None,
            excluded=len(excluded),
        )
        return GenerateResult(
            generated=len(keep),
            scored=len(scored),
            pool=n_pool,
            excluded_by_feedback=len(excluded & set(pool)),
            semantic_available=vec is not None,
            embedding_model=model_id,
            notes=notes,
            timings_ms={**timings, "total": round((time.perf_counter() - t0) * 1000, 1)},
        )

    async def _replace(self, user_id: uuid.UUID, keep: list[tuple[Job, MatchResult]]) -> None:
        now = datetime.now(UTC)
        kept_ids = [j.id for j, _ in keep]
        for job, r in keep:
            stmt = pg_insert(Recommendation).values(
                id=uuid.uuid4(),
                user_id=user_id,
                job_id=job.id,
                score=r.score,
                breakdown=r.breakdown(),
                explanation=r.explanation(),
                weights=r.weights,
                scoring_version=SCORING_VERSION,
                created_at=now,
                updated_at=now,
            )
            stmt = stmt.on_conflict_do_update(
                constraint="uq_recommendations_user_job",
                set_={
                    "score": stmt.excluded.score,
                    "breakdown": stmt.excluded.breakdown,
                    "explanation": stmt.excluded.explanation,
                    "weights": stmt.excluded.weights,
                    "scoring_version": stmt.excluded.scoring_version,
                    "updated_at": now,
                },
            )
            await self.db.execute(stmt)
        stale = delete(Recommendation).where(Recommendation.user_id == user_id)
        if kept_ids:
            stale = stale.where(Recommendation.job_id.not_in(kept_ids))
        await self.db.execute(stale)
        await self.db.commit()

    # ------------------------------------------------------------------ reading
    async def list_recommendations(
        self, user_id: uuid.UUID, status: str, limit: int, offset: int, min_score: float | None
    ) -> tuple[list[tuple[Recommendation, Job, FeedbackType | None]], int, datetime | None]:
        fb_state = await self.feedback_state(user_id)
        q = (
            select(Recommendation, Job)
            .join(Job, Job.id == Recommendation.job_id)
            .where(Recommendation.user_id == user_id, self._visible())
        )
        if min_score is not None:
            q = q.where(Recommendation.score >= min_score)
        if status == "active":
            neg = [j for j, f in fb_state.items() if f in NEGATIVE]
            if neg:
                q = q.where(Recommendation.job_id.not_in(neg))
        elif status == "new":
            if fb_state:
                q = q.where(Recommendation.job_id.not_in(list(fb_state)))
        elif status != "all":
            want = FeedbackType(status)
            ids = [j for j, f in fb_state.items() if f == want]
            q = q.where(Recommendation.job_id.in_(ids or [uuid.UUID(int=0)]))
        total = (await self.db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
        rows = (
            await self.db.execute(
                q.order_by(Recommendation.score.desc(), Recommendation.id).limit(limit).offset(offset)
            )
        ).all()
        last = (
            await self.db.execute(select(func.max(Recommendation.updated_at)).where(Recommendation.user_id == user_id))
        ).scalar_one_or_none()
        return [(rec, job, fb_state.get(job.id)) for rec, job in rows], total, last

    async def get(self, user_id: uuid.UUID, rec_id: uuid.UUID) -> tuple[Recommendation, Job, FeedbackType | None]:
        row = (
            await self.db.execute(
                select(Recommendation, Job)
                .join(Job, Job.id == Recommendation.job_id)
                .where(Recommendation.id == rec_id, Recommendation.user_id == user_id)
            )
        ).first()
        if row is None:
            raise NotFoundError("Recommendation not found.")
        rec, job = row
        state = await self.feedback_state(user_id)
        return rec, job, state.get(job.id)

    async def for_jobs(
        self, user_id: uuid.UUID, job_ids: list[uuid.UUID]
    ) -> tuple[dict[uuid.UUID, float], dict[uuid.UUID, FeedbackType]]:
        """Match scores and feedback for a set of jobs, to decorate search results."""
        if not job_ids:
            return {}, {}
        scores = {
            jid: sc
            for jid, sc in (
                await self.db.execute(
                    select(Recommendation.job_id, Recommendation.score).where(
                        Recommendation.user_id == user_id, Recommendation.job_id.in_(job_ids)
                    )
                )
            ).all()
        }
        state = await self.feedback_state(user_id)
        return scores, {j: f for j, f in state.items() if j in set(job_ids)}
