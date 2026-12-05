"""Career assistant: streaming chat over Server-Sent Events, approvals, conversations.

Event stream (`data: {json}` lines), in order:
  conversation → plan → status / tool (start, end, error) … → token … → memory? → done
or, when an action needs the user's approval: … → approval (the run pauses; POST .../approve resumes it).
`error` ends the stream if something fails. Tokens are the answer as it's written; `done` carries the final
answer after citation checking, plus cards, sources and suggested next steps. No chain-of-thought is sent.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command
from sqlalchemy import delete, select

from app.agents.orchestrator import provider_problem
from app.agents.runtime import delete_thread, get_graph
from app.api.deps import DB, CurrentUser
from app.config import get_settings
from app.core.errors import ConflictError, NotFoundError, ServiceUnavailableError
from app.core.redis import get_redis
from app.database.session import get_sessionmaker
from app.middleware.rate_limit import rate_limiter
from app.models import Conversation, ConversationMessage
from app.models.enums import MessageRole
from app.schemas.career import ApprovalRequest, ChatRequest, ConversationDetail, ConversationOut, MessageOut
from app.schemas.common import Message
from app.utils.logging import get_logger

router = APIRouter(prefix="/career", tags=["career assistant"])
log = get_logger(__name__)
LOCK_TTL_S = 300

NEXT_STEPS = {
    "job_discovery": {"label": "Search jobs yourself", "href": "/jobs"},
    "matching": {"label": "Open your matches", "href": "/recommendations"},
    "resume": {"label": "Open your resume", "href": "/resume"},
    "application": {"label": "See saved and applied jobs", "href": "/recommendations"},
    "skill_gap": {"label": "Compare with your matches", "href": "/recommendations"},
}


def _sse(event: dict) -> bytes:
    return f"data: {json.dumps(event, default=str)}\n\n".encode()


async def _conversation(db, user_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation:
    conv = await db.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user_id:
        raise NotFoundError("Conversation not found.")
    return conv


def _require_llm() -> None:
    if not get_settings().llm_configured:
        raise ServiceUnavailableError(
            "The assistant needs an AI provider. Ask the administrator to set LLM_PROVIDER, LLM_API_KEY and LLM_MODEL.",
            code="llm_not_configured",
        )


async def _lock(conversation_id: uuid.UUID) -> str:
    key = f"chat_lock:{conversation_id}"
    if not await get_redis().set(key, "1", nx=True, ex=LOCK_TTL_S):
        raise ConflictError("CareerPilot is still answering in this conversation.", code="busy")
    return key


@dataclass(frozen=True)
class ConvRef:
    id: uuid.UUID
    thread_id: str
    title: str | None


async def _release(db) -> None:
    """Close the request's DB session before streaming, so no transaction stays open for the whole answer."""
    await db.close()


async def _run(
    graph_input: Any, conv: ConvRef, user_id: uuid.UUID, lock_key: str, *, first: bool
) -> AsyncIterator[bytes]:
    run_id = uuid.uuid4().hex
    config: RunnableConfig = {"configurable": {"thread_id": conv.thread_id, "user_id": str(user_id), "run_id": run_id}}
    try:
        graph = await get_graph()
        yield _sse({"type": "conversation", "id": str(conv.id), "title": conv.title, "new": first})
        async for ns, mode, chunk in graph.astream(
            graph_input, config, stream_mode=["custom", "messages", "updates"], subgraphs=True
        ):
            if mode == "custom" and isinstance(chunk, dict):
                yield _sse(chunk)
            elif mode == "messages" and not ns and isinstance(chunk, tuple):
                msg, meta = chunk
                node = meta.get("langgraph_node") if isinstance(meta, dict) else None
                if node == "synthesize" and isinstance(msg, AIMessageChunk) and msg.content:
                    yield _sse({"type": "token", "text": msg.content})
        state = await graph.aget_state(config)
        pending = [i.value for t in state.tasks for i in t.interrupts]
        async with get_sessionmaker()() as db:
            if pending:
                db.add(
                    ConversationMessage(
                        conversation_id=conv.id,
                        role=MessageRole.assistant,
                        content=pending[0].get("summary", "Approval needed."),
                        meta={"pending_approval": pending[0], "run_id": run_id},
                    )
                )
                await db.commit()
                yield _sse({"type": "approval", **pending[0]})
                return
            v = state.values
            answer = next((m for m in reversed(v.get("messages", [])) if isinstance(m, AIMessage)), None)
            plan = v.get("plan", [])
            meta = {
                "agents": plan,
                "routed_by": v.get("routed_by"),
                "cards": v.get("cards", []),
                "sources": v.get("sources", []),
                "citations": v.get("citations", []),
                "memories_saved": v.get("memories_saved", []),
                "failed_agents": [f["agent"] for f in v.get("findings", []) if f.get("error")],
                "degraded": v.get("degraded"),
                "next_steps": [NEXT_STEPS[a] for a in plan if a in NEXT_STEPS][:3],
                "run_id": run_id,
            }
            row = ConversationMessage(
                conversation_id=conv.id,
                role=MessageRole.assistant,
                content=str(answer.content) if answer else "",
                meta=meta,
            )
            db.add(row)
            c = await db.get(Conversation, conv.id)
            if c is not None:
                c.updated_at = row.created_at or c.updated_at
            await db.commit()
            await db.refresh(row)
        yield _sse({"type": "done", "message_id": str(row.id), "answer": row.content, **meta})
    except Exception as exc:  # noqa: BLE001 — report and end the stream cleanly
        log.exception("chat_run_failed", error=type(exc).__name__)
        is_provider = "LLM" in type(exc).__name__ or type(exc).__module__.startswith("openai")
        msg = (
            f"Couldn't answer: {provider_problem(exc)}."
            if is_provider
            else "Something went wrong while answering. Try again."
        )
        yield _sse({"type": "error", "message": msg})
    finally:
        await get_redis().delete(lock_key)


_ai_limit = [Depends(rate_limiter("career_chat", "AI_RATE_LIMIT_PER_MINUTE"))]


@router.post("/chat", dependencies=_ai_limit)
async def chat(body: ChatRequest, db: DB, user: CurrentUser) -> StreamingResponse:
    """Ask the assistant. Streams Server-Sent Events (see module docstring)."""
    _require_llm()
    if body.conversation_id:
        conv = await _conversation(db, user.id, body.conversation_id)
        first = False
    else:
        title = " ".join(body.message.split())[:80]
        conv = Conversation(user_id=user.id, title=title, thread_id=uuid.uuid4().hex)
        db.add(conv)
        await db.flush()
        first = True
    pending = (
        await db.execute(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conv.id)
            .order_by(ConversationMessage.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if pending is not None and pending.meta.get("pending_approval"):
        raise ConflictError("Approve or decline the pending action first.", code="approval_pending")
    lock_key = await _lock(conv.id)
    human = HumanMessage(body.message, id=uuid.uuid4().hex)
    ref = ConvRef(conv.id, conv.thread_id, conv.title)
    db.add(ConversationMessage(conversation_id=conv.id, role=MessageRole.user, content=body.message, meta={}))
    await db.commit()
    await _release(db)
    return StreamingResponse(
        _run({"messages": [human]}, ref, user.id, lock_key, first=first),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/chat/{conversation_id}/approve", dependencies=_ai_limit)
async def approve(conversation_id: uuid.UUID, body: ApprovalRequest, db: DB, user: CurrentUser) -> StreamingResponse:
    """Approve or decline the action the assistant asked about, and continue the answer."""
    _require_llm()
    conv = await _conversation(db, user.id, conversation_id)
    last = (
        await db.execute(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conv.id)
            .order_by(ConversationMessage.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if last is None or not last.meta.get("pending_approval"):
        raise ConflictError("Nothing is waiting for approval.", code="no_pending_approval")
    lock_key = await _lock(conv.id)
    ref = ConvRef(conv.id, conv.thread_id, conv.title)
    last.meta = {**last.meta, "pending_approval": None, "resolved": "approved" if body.approved else "declined"}
    await db.commit()
    await _release(db)
    return StreamingResponse(
        _run(Command(resume={"approved": body.approved}), ref, user.id, lock_key, first=False),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(db: DB, user: CurrentUser) -> list[ConversationOut]:
    rows = (
        await db.execute(
            select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.updated_at.desc())
        )
    ).scalars()
    return [ConversationOut.model_validate(c, from_attributes=True) for c in rows]


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(conversation_id: uuid.UUID, db: DB, user: CurrentUser) -> ConversationDetail:
    conv = await _conversation(db, user.id, conversation_id)
    msgs = (
        (
            await db.execute(
                select(ConversationMessage)
                .where(ConversationMessage.conversation_id == conv.id)
                .order_by(ConversationMessage.created_at, ConversationMessage.id)
            )
        )
        .scalars()
        .all()
    )
    pending = msgs[-1].meta.get("pending_approval") if msgs else None
    return ConversationDetail(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[MessageOut.model_validate(m, from_attributes=True) for m in msgs],
        pending_approval=pending,
    )


@router.delete("/conversations/{conversation_id}", response_model=Message)
async def delete_conversation(conversation_id: uuid.UUID, db: DB, user: CurrentUser) -> Message:
    """Delete the conversation and its checkpointed state. Long-term memories stay (manage them separately)."""
    conv = await _conversation(db, user.id, conversation_id)
    thread = conv.thread_id
    await db.execute(delete(Conversation).where(Conversation.id == conv.id))
    await db.commit()
    await delete_thread(thread)
    return Message(message="Conversation deleted.")
