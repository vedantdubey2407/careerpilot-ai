"""Job ingestion: fetch → normalise → upsert → de-duplicate → expire → embed.

Guarantees:
- Idempotent: (source, external_id) is unique; re-running updates in place. Unchanged postings are
  only touched to refresh `last_seen_at`.
- Provider isolation: one provider failing is recorded on its run and doesn't affect the others.
- Expiry only from evidence: a posting is expired when a *complete* fetch of its board no longer
  contains it, or (for search-based sources) when it hasn't been seen for JOB_STALE_DAYS.
  A failed fetch never expires anything.
- Politeness: per-provider/scope cooldowns (Remotive: REMOTIVE_MIN_INTERVAL_HOURS) and request gaps.
- Embeddings are created only for new or changed postings, and only with the configured model.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.redis import get_redis
from app.integrations.jobs import JobProvider, ProviderError, enabled_providers
from app.integrations.jobs.base import http_client
from app.models import IngestionRun, Job, JobEmbedding, JobSkill
from app.models.enums import IngestionStatus
from app.repositories.skill_repository import ensure_skills
from app.services.embedding_service import EmbeddingUnavailableError, get_embedder, job_embedding_text
from app.services.jobs.normalize import NormalizedJob, normalize
from app.services.skills.taxonomy import get_taxonomy
from app.utils.logging import get_logger

log = get_logger(__name__)
LOCK_KEY = "lock:job-ingestion"


@dataclass
class UpsertCounts:
    created: int = 0
    updated: int = 0
    unchanged: int = 0


def _cooldown(provider: JobProvider) -> timedelta:
    s = get_settings()
    if provider.name == "remotive":
        return timedelta(hours=s.REMOTIVE_MIN_INTERVAL_HOURS)
    return timedelta(minutes=s.PROVIDER_MIN_INTERVAL_MINUTES)


class IngestionService:
    def __init__(self, db: AsyncSession):
        self.db = db

    # ------------------------------------------------------------------ entry
    async def run(self, providers: list[JobProvider] | None = None, *, force: bool = False) -> list[IngestionRun]:
        """Ingest from all enabled providers. A Redis lock prevents overlapping runs."""
        providers = enabled_providers() if providers is None else providers
        redis = get_redis()
        got = await redis.set(LOCK_KEY, uuid.uuid4().hex, nx=True, ex=3600)
        if not got:
            log.info("ingestion_already_running")
            return []
        runs: list[IngestionRun] = []
        try:
            async with http_client() as client:
                for provider in providers:
                    for i, scope in enumerate(provider.scopes()):
                        if i and provider.request_gap_seconds:
                            await asyncio.sleep(provider.request_gap_seconds)
                        runs.append(await self._run_scope(client, provider, scope, force))
        finally:
            await redis.delete(LOCK_KEY)
        return runs

    async def _last_success(self, source: str, scope: str) -> datetime | None:
        return (
            await self.db.execute(
                select(func.max(IngestionRun.started_at)).where(
                    IngestionRun.source == source,
                    IngestionRun.scope == scope,
                    IngestionRun.status == IngestionStatus.succeeded,
                )
            )
        ).scalar_one_or_none()

    async def _run_scope(self, client, provider: JobProvider, scope: str, force: bool) -> IngestionRun:
        now = datetime.now(UTC)
        last = await self._last_success(provider.name, scope)
        if not force and last and now - last < _cooldown(provider):
            run = IngestionRun(
                source=provider.name,
                scope=scope,
                status=IngestionStatus.skipped,
                started_at=now,
                finished_at=now,
                error=f"Fetched recently ({last:%Y-%m-%d %H:%M} UTC); cooldown active.",
            )
            self.db.add(run)
            await self.db.commit()
            return run

        run = IngestionRun(source=provider.name, scope=scope, status=IngestionStatus.running, started_at=now)
        self.db.add(run)
        await self.db.commit()
        try:
            result = await provider.fetch(client, scope)
        except ProviderError as exc:
            run.status, run.error, run.finished_at = IngestionStatus.failed, str(exc)[:2000], datetime.now(UTC)
            await self.db.commit()
            log.warning("ingestion_provider_failed", source=provider.name, scope=scope, error=str(exc)[:300])
            return run
        except Exception as exc:  # noqa: BLE001 — a bug in one connector must not stop the others
            log.exception("ingestion_provider_crashed", source=provider.name, scope=scope)
            run.status, run.error, run.finished_at = (
                IngestionStatus.failed,
                f"Unexpected error: {type(exc).__name__}",
                datetime.now(UTC),
            )
            await self.db.commit()
            return run

        counts = UpsertCounts()
        touched: list[uuid.UUID] = []
        for raw in result.jobs:
            raw.raw = {**raw.raw, "scope": scope}
            try:
                job_id, outcome = await self._upsert(normalize(raw), seen_at=run.started_at)
            except Exception:  # noqa: BLE001 — skip one bad record, keep the batch
                await self.db.rollback()
                log.exception("ingestion_record_failed", source=provider.name, external_id=raw.external_id[:80])
                continue
            setattr(counts, outcome, getattr(counts, outcome) + 1)
            if outcome != "unchanged":
                touched.append(job_id)
        await self.db.commit()

        run.fetched = len(result.jobs)
        run.created, run.updated, run.unchanged = counts.created, counts.updated, counts.unchanged
        run.duplicates = await self._mark_duplicates(touched)
        run.expired = await self._expire(provider.name, scope, run.started_at, result.complete)
        try:
            run.embedded = await embed_jobs(self.db, touched)
        except EmbeddingUnavailableError as exc:
            run.error = f"Saved without embeddings (semantic search won't include these yet): {exc}"[:2000]
        run.status, run.finished_at = IngestionStatus.succeeded, datetime.now(UTC)
        await self.db.commit()
        log.info(
            "ingestion_scope_done",
            source=provider.name,
            scope=scope,
            fetched=run.fetched,
            created=run.created,
            updated=run.updated,
            expired=run.expired,
            duplicates=run.duplicates,
            embedded=run.embedded,
        )
        return run

    # ------------------------------------------------------------------ upsert
    async def _upsert(self, n: NormalizedJob, *, seen_at: datetime) -> tuple[uuid.UUID, str]:
        existing = (
            await self.db.execute(select(Job).where(Job.source == n.source, Job.external_id == n.external_id))
        ).scalar_one_or_none()
        if existing is not None and existing.content_hash == n.content_hash:
            existing.last_seen_at = seen_at
            existing.retrieved_at = seen_at
            existing.is_active = True
            existing.expires_at = None
            return existing.id, "unchanged"

        fields = dict(
            title=n.title,
            company=n.company,
            url=n.url,
            description=n.description,
            location=n.location,
            country=n.country,
            work_mode=n.work_mode,
            employment_type=n.employment_type,
            experience_level=n.experience_level,
            min_years=n.min_years,
            max_years=n.max_years,
            salary_min=n.salary_min,
            salary_max=n.salary_max,
            salary_currency=n.salary_currency,
            salary_period=n.salary_period,
            salary_is_estimated=n.salary_is_estimated,
            category=n.category,
            posted_at=n.posted_at,
            dedupe_hash=n.dedupe_hash,
            content_hash=n.content_hash,
            raw=n.raw,
            retrieved_at=seen_at,
            last_seen_at=seen_at,
            is_active=True,
            expires_at=None,
            is_demo=n.source == "demo",
        )
        if existing is None:
            job = Job(source=n.source, external_id=n.external_id, **fields)
            self.db.add(job)
            await self.db.flush()
            outcome = "created"
        else:
            job = existing
            for k, v in fields.items():
                setattr(job, k, v)
            await self.db.execute(delete(JobSkill).where(JobSkill.job_id == job.id))
            await self.db.execute(delete(JobEmbedding).where(JobEmbedding.job_id == job.id))  # content changed
            outcome = "updated"
        tax = get_taxonomy()
        ids = await ensure_skills(self.db, [(k, tax.display(k), tax.category(k)) for k in n.skills])
        for name, imp in n.skills.items():
            if name in ids:
                self.db.add(JobSkill(job_id=job.id, skill_id=ids[name], importance=imp))
        await self.db.flush()
        return job.id, outcome

    async def _mark_duplicates(self, job_ids: list[uuid.UUID]) -> int:
        """Same company + title + city from another source/ID → point at the earliest one (canonical)."""
        if not job_ids:
            return 0
        hashes = (await self.db.execute(select(Job.dedupe_hash).where(Job.id.in_(job_ids)).distinct())).scalars().all()
        marked = 0
        for h in hashes:
            group = (
                (
                    await self.db.execute(
                        select(Job)
                        .where(Job.dedupe_hash == h, Job.is_active.is_(True))
                        .order_by(Job.created_at, Job.id)
                    )
                )
                .scalars()
                .all()
            )
            if len(group) < 2:
                for j in group:
                    j.duplicate_of_id = None
                continue
            canonical = group[0]
            canonical.duplicate_of_id = None
            for j in group[1:]:
                if j.duplicate_of_id != canonical.id:
                    j.duplicate_of_id = canonical.id
                    marked += 1
        await self.db.commit()
        return marked

    async def _expire(self, source: str, scope: str, started_at: datetime, complete: bool) -> int:
        now = datetime.now(UTC)
        conds = [Job.source == source, Job.is_active.is_(True)]
        if complete:
            # Taken down: part of this board/scope but absent from a complete fetch.
            stmt = update(Job).where(and_(*conds, Job.raw["scope"].astext == scope, Job.last_seen_at < started_at))
        else:
            stmt = update(Job).where(
                and_(*conds, Job.last_seen_at < now - timedelta(days=get_settings().JOB_STALE_DAYS))
            )
        res = await self.db.execute(
            stmt.values(is_active=False, expires_at=now).execution_options(synchronize_session=False)
        )
        await self.db.commit()
        return int(getattr(res, "rowcount", 0) or 0)


async def embed_jobs(db: AsyncSession, job_ids: list[uuid.UUID] | None = None, batch: int = 64) -> int:
    """Embed active jobs that lack a vector for the current model. `job_ids=None` = all (re-embed job)."""
    embedder = get_embedder()
    tax = get_taxonomy()
    have = select(JobEmbedding.job_id).where(JobEmbedding.model == embedder.model_id, JobEmbedding.kind == "combined")
    q = select(Job).where(Job.is_active.is_(True), Job.id.not_in(have))
    if job_ids is not None:
        if not job_ids:
            return 0
        q = q.where(Job.id.in_(job_ids))
    jobs = (await db.execute(q)).scalars().all()
    done = 0
    for i in range(0, len(jobs), batch):
        chunk = jobs[i : i + batch]
        texts = [
            job_embedding_text(
                j.title, j.company, j.location, [tax.display(s.skill.name) for s in j.skills], j.description
            )
            for j in chunk
        ]
        vectors = await embedder.embed(texts)
        for j, v in zip(chunk, vectors, strict=True):
            db.add(JobEmbedding(job_id=j.id, kind="combined", model=embedder.model_id, dim=len(v), embedding=v))
        await db.commit()
        done += len(chunk)
    return done
