"""Application tracker: one entry per job (or per company + role for jobs found elsewhere)."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Query
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.models import Job
from app.models.enums import ApplicationStatus
from app.schemas.common import Message
from app.services import applications as svc

router = APIRouter(prefix="/applications", tags=["applications"])


class ApplicationIn(BaseModel):
    job_id: uuid.UUID | None = None
    company: str | None = Field(default=None, max_length=200)
    role: str | None = Field(default=None, max_length=300)
    job_url: str | None = Field(default=None, max_length=1000, pattern=r"^https?://")
    status: ApplicationStatus = ApplicationStatus.saved
    applied_at: datetime | None = None
    interview_at: datetime | None = None
    followup_at: datetime | None = None
    recruiter_name: str | None = Field(default=None, max_length=200)
    recruiter_email: EmailStr | None = None
    notes: str | None = Field(default=None, max_length=10000)
    note: str | None = Field(default=None, max_length=500, description="Short note stored with the status change")


class ApplicationPatch(BaseModel):
    company: str | None = Field(default=None, max_length=200)
    role: str | None = Field(default=None, max_length=300)
    job_url: str | None = Field(default=None, max_length=1000, pattern=r"^https?://")
    status: ApplicationStatus | None = None
    applied_at: datetime | None = None
    interview_at: datetime | None = None
    followup_at: datetime | None = None
    recruiter_name: str | None = Field(default=None, max_length=200)
    recruiter_email: EmailStr | None = None
    notes: str | None = Field(default=None, max_length=10000)
    outcome: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=500)


async def _out(db, apps) -> list[dict]:
    ids = [a.job_id for a in apps if a.job_id]
    jobs = {j.id: j for j in (await db.execute(select(Job).where(Job.id.in_(ids)))).scalars()} if ids else {}
    return [svc.serialize(a, jobs.get(a.job_id)) for a in apps]


@router.get("")
async def list_applications(
    db: DB,
    user: CurrentUser,
    status: ApplicationStatus | None = None,
    q: str | None = Query(default=None, max_length=100),
) -> dict:
    apps = await svc.list_for_user(db, user.id, status, q)
    items = await _out(db, apps)
    counts = {s.value: 0 for s in ApplicationStatus}
    for a in apps:
        counts[a.status.value] += 1
    return {"items": items, "counts": counts, "total": len(items)}


@router.post("", status_code=201)
async def create_application(body: ApplicationIn, db: DB, user: CurrentUser) -> dict:
    app = await svc.create(db, user.id, body.model_dump(exclude_unset=True))
    return (await _out(db, [app]))[0]


@router.get("/reminders")
async def reminders(db: DB, user: CurrentUser, days: int = Query(default=7, ge=0, le=60)) -> list[dict]:
    return await _out(db, await svc.reminders(db, user.id, days))


@router.get("/{app_id}")
async def get_application(app_id: uuid.UUID, db: DB, user: CurrentUser) -> dict:
    return (await _out(db, [await svc.get(db, user.id, app_id)]))[0]


@router.patch("/{app_id}")
async def update_application(app_id: uuid.UUID, body: ApplicationPatch, db: DB, user: CurrentUser) -> dict:
    app = await svc.update(db, user.id, app_id, body.model_dump(exclude_unset=True))
    return (await _out(db, [app]))[0]


@router.delete("/{app_id}", response_model=Message)
async def delete_application(app_id: uuid.UUID, db: DB, user: CurrentUser) -> Message:
    await svc.delete(db, user.id, app_id)
    return Message(message="Removed from your tracker.")
