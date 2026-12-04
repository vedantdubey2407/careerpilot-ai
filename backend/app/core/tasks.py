"""Background task dispatch.

TASK_MODE=inline runs work in the request (simple local development and deterministic tests).
TASK_MODE=queue enqueues to the arq worker over Redis (production; see app/workers/settings.py).
"""

from __future__ import annotations

import uuid

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from app.config import get_settings

_pool: ArqRedis | None = None


async def _get_pool() -> ArqRedis:
    global _pool
    if _pool is None:
        _pool = await create_pool(RedisSettings.from_dsn(get_settings().REDIS_URL))
    return _pool


async def close_task_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.aclose()
    _pool = None


async def dispatch_resume_processing(resume_id: uuid.UUID) -> str:
    """Returns "inline" if processing already finished, "queued" if a worker will pick it up."""
    if get_settings().TASK_MODE == "queue":
        pool = await _get_pool()
        await pool.enqueue_job("process_resume", str(resume_id), _job_id=f"resume:{resume_id}:{uuid.uuid4().hex[:8]}")
        return "queued"
    from app.database.session import get_sessionmaker
    from app.services.resume.service import ResumeService

    async with get_sessionmaker()() as db:
        await ResumeService(db).process(resume_id)
    return "inline"
