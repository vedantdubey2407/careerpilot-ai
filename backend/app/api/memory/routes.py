from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.api.deps import DB, CurrentUser
from app.models import AgentMemory
from app.schemas.common import Message
from app.schemas.memory import MemoryEdit, MemoryList, MemoryOut
from app.services.memory.service import KEYS, MemoryService

router = APIRouter(prefix="/memory", tags=["memory"])


def _out(m: AgentMemory) -> MemoryOut:
    st = m.structured or {}
    return MemoryOut(
        id=m.id,
        category=m.category,
        key=m.key,
        value=m.value,
        items=list(st.get("items") or []),
        evidence=st.get("evidence"),
        source_type=m.source_type,
        source_ref=m.source_ref,
        confidence=m.confidence,
        valid_from=m.valid_from,
        valid_until=m.valid_until,
        is_active=m.is_active,
        user_edited=m.user_edited,
    )


@router.get("", response_model=MemoryList)
async def list_memory(db: DB, user: CurrentUser, include_history: bool = False) -> MemoryList:
    """What CareerPilot remembers about you, with where each fact came from."""
    svc = MemoryService(db)
    return MemoryList(
        items=[_out(m) for m in await svc.list_all(user.id, include_history)],
        consent=await svc.consent(user.id),
        categories={c.value: list(k) for c, k in KEYS.items()},
    )


@router.patch("/{memory_id}", response_model=MemoryOut)
async def edit_memory(memory_id: uuid.UUID, body: MemoryEdit, db: DB, user: CurrentUser) -> MemoryOut:
    """Correct a memory. The old value is kept as history; the new one is marked as edited by you."""
    return _out(await MemoryService(db).edit(user.id, memory_id, body.value, body.items))


@router.delete("/{memory_id}", response_model=Message)
async def delete_memory(memory_id: uuid.UUID, db: DB, user: CurrentUser) -> Message:
    """Forget a fact, including its earlier values."""
    await MemoryService(db).delete(user.id, memory_id)
    return Message(message="Forgotten.")


@router.delete("", response_model=Message)
async def delete_all_memory(db: DB, user: CurrentUser) -> Message:
    n = await MemoryService(db).delete_all(user.id)
    return Message(message=f"Forgot {n} memor{'y' if n == 1 else 'ies'}.")
