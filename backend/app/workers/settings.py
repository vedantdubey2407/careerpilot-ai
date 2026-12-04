"""arq worker. Run with: arq app.workers.settings.WorkerSettings"""

from __future__ import annotations

import uuid

from arq import cron
from arq.connections import RedisSettings

from app.config import get_settings
from app.database.session import dispose_engine, get_sessionmaker
from app.utils.logging import configure_logging, get_logger

log = get_logger("worker")


async def process_resume(ctx: dict, resume_id: str) -> None:  # noqa: ARG001
    from app.services.resume.service import ResumeService

    async with get_sessionmaker()() as db:
        await ResumeService(db).process(uuid.UUID(resume_id))


async def ingest_jobs(ctx: dict) -> None:  # noqa: ARG001
    """Scheduled ingestion from every enabled provider (cooldowns still apply per provider)."""
    from app.services.jobs.ingestion import IngestionService

    async with get_sessionmaker()() as db:
        runs = await IngestionService(db).run()
    log.info("scheduled_ingestion_done", runs=len(runs))


def _ingest_hours() -> set[int]:
    every = max(1, min(24, get_settings().INGEST_SCHEDULE_HOURS))
    return set(range(0, 24, every))


async def startup(ctx: dict) -> None:  # noqa: ARG001
    s = get_settings()
    configure_logging(s.LOG_LEVEL, json=s.ENVIRONMENT != "development")
    log.info("worker_started", llm_configured=s.llm_configured)


async def shutdown(ctx: dict) -> None:  # noqa: ARG001
    await dispose_engine()


class WorkerSettings:
    functions = [process_resume, ingest_jobs]
    cron_jobs = [cron(ingest_jobs, hour=_ingest_hours(), minute=7, run_at_startup=True, timeout=3600, unique=True)]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().REDIS_URL)
    max_jobs = 4
    job_timeout = 300
    max_tries = 2
