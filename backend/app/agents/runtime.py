"""Compiled orchestrator graph with a Postgres checkpointer (one connection pool per process).

Checkpoints (conversation state per thread) live in LangGraph's own tables, created idempotently by
`setup()`; Alembic ignores them (see alembic/env.py). Long-term memory is separate (`agent_memories`).
"""

from __future__ import annotations

import asyncio

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph.state import CompiledStateGraph
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.agents.orchestrator import build_graph
from app.config import get_settings
from app.utils.logging import get_logger

_pool: AsyncConnectionPool | None = None
_graph: CompiledStateGraph | None = None
_saver: AsyncPostgresSaver | None = None
_loop: asyncio.AbstractEventLoop | None = None
_lock = asyncio.Lock()
_setup_done = False


def _dsn() -> str:
    url = get_settings().DATABASE_URL
    return url.replace("postgresql+asyncpg://", "postgresql://", 1).replace("postgres+asyncpg://", "postgresql://", 1)


async def get_graph() -> CompiledStateGraph:
    global _pool, _graph, _saver, _loop, _setup_done
    loop = asyncio.get_running_loop()
    if _graph is not None and _loop is loop:
        return _graph
    async with _lock:
        if _graph is not None and _loop is loop:
            return _graph
        await close_graph()
        _pool = AsyncConnectionPool(
            _dsn(),
            min_size=1,
            max_size=5,
            open=False,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        )
        await _pool.open()
        _saver = AsyncPostgresSaver(_pool)  # type: ignore[arg-type]
        if not _setup_done:
            await _saver.setup()
            _setup_done = True
        _graph = build_graph().compile(checkpointer=_saver, name="career_orchestrator")
        _loop = loop
        return _graph


async def delete_thread(thread_id: str) -> None:
    await get_graph()
    assert _saver is not None
    await _saver.adelete_thread(thread_id)


async def close_graph() -> None:
    global _pool, _graph, _saver, _loop
    if _pool is not None:
        try:
            await _pool.close()
        except Exception as exc:  # noqa: BLE001 - e.g. a pool opened on a loop that has since closed
            get_logger(__name__).debug("checkpointer_pool_close_failed", error=type(exc).__name__)
    _pool, _graph, _saver, _loop = None, None, None, None
