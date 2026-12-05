"""Agent observability: one `agent_traces` row per model step, tool call and orchestrator node.

Records workflow, node, tool, status, latency, model and token counts. Never prompts, tool outputs or
document text. Tracing failures are logged and never break a run.
"""

from __future__ import annotations

import uuid
from typing import Any

from langchain_core.runnables import RunnableConfig

from app.database.session import get_sessionmaker
from app.models import AgentTrace
from app.models.enums import TraceStatus
from app.utils.logging import get_logger

log = get_logger(__name__)


async def record(
    config: RunnableConfig,
    workflow: str,
    *,
    node: str | None = None,
    tool: str | None = None,
    latency_ms: float | None = None,
    message: Any = None,
    error: str | None = None,
) -> None:
    c = (config or {}).get("configurable", {})
    usage = getattr(message, "usage_metadata", None) or {}
    meta = getattr(message, "response_metadata", None) or {}
    try:
        async with get_sessionmaker()() as db:
            db.add(
                AgentTrace(
                    user_id=uuid.UUID(str(c["user_id"])) if c.get("user_id") else None,
                    run_id=str(c.get("run_id") or "unknown"),
                    thread_id=c.get("thread_id"),
                    workflow=workflow,
                    node=node,
                    tool=tool,
                    status=TraceStatus.failed if error else TraceStatus.succeeded,
                    latency_ms=round(latency_ms, 1) if latency_ms is not None else None,
                    model=meta.get("model_name") or meta.get("model"),
                    input_tokens=usage.get("input_tokens"),
                    output_tokens=usage.get("output_tokens"),
                    error=error[:500] if error else None,
                )
            )
            await db.commit()
    except Exception as exc:  # noqa: BLE001 - observability must never break the run
        log.warning("agent_trace_failed", error=type(exc).__name__)
