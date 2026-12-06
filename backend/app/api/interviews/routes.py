"""Mock interviews: one question at a time, each answer scored against a written rubric."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import DB, CurrentUser
from app.middleware.rate_limit import rate_limiter
from app.models.enums import QuestionCategory
from app.schemas.common import Message
from app.services.interviews import service as svc

router = APIRouter(prefix="/interviews", tags=["interviews"])
_ai_limit = [Depends(rate_limiter("interviews", "AI_RATE_LIMIT_PER_MINUTE"))]


class StartIn(BaseModel):
    role: str | None = Field(default=None, max_length=200)
    job_id: uuid.UUID | None = None
    count: int = Field(default=6, ge=1, le=10)
    categories: list[QuestionCategory] | None = Field(default=None, max_length=6)


class AnswerIn(BaseModel):
    session_id: uuid.UUID
    question_id: uuid.UUID
    answer: str = Field(min_length=1, max_length=8000)


class EvaluateIn(BaseModel):
    session_id: uuid.UUID


@router.post("/start", status_code=201, dependencies=_ai_limit)
async def start(body: StartIn, db: DB, user: CurrentUser) -> dict:
    s = await svc.start(db, user.id, role=body.role, job_id=body.job_id, count=body.count, categories=body.categories)
    return svc.serialize(s)


@router.post("/answer", dependencies=_ai_limit)
async def answer(body: AnswerIn, db: DB, user: CurrentUser) -> dict:
    s, a = await svc.answer(db, user.id, body.session_id, body.question_id, body.answer)
    return {"evaluation": svc.serialize_answer(a), "session": svc.serialize(s)}


@router.post("/evaluate")
async def evaluate(body: EvaluateIn, db: DB, user: CurrentUser) -> dict:
    """Finish the interview and summarise it (per-criterion averages, change since the last session)."""
    return svc.serialize(await svc.finish(db, user.id, body.session_id))


@router.get("/history")
async def history(db: DB, user: CurrentUser) -> list[dict]:
    return [svc.serialize(s, full=False) for s in await svc.history(db, user.id)]


@router.get("/{session_id}")
async def get_session(session_id: uuid.UUID, db: DB, user: CurrentUser) -> dict:
    return svc.serialize(await svc.get(db, user.id, session_id))


@router.delete("/{session_id}", response_model=Message)
async def delete_session(session_id: uuid.UUID, db: DB, user: CurrentUser) -> Message:
    await svc.delete(db, user.id, session_id)
    return Message(message="Interview deleted.")
