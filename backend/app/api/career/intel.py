"""Career intelligence: skill gaps, market insights and learning roadmaps."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.middleware.rate_limit import rate_limiter
from app.models import UserProfile
from app.schemas.common import Message
from app.services.career import market, roadmap, skill_gap
from app.services.skills.taxonomy import get_taxonomy

router = APIRouter(prefix="/career", tags=["career intelligence"])
_ai_limit = [Depends(rate_limiter("career_roadmap", "AI_RATE_LIMIT_PER_MINUTE"))]


class SkillStatusIn(BaseModel):
    skill: str = Field(min_length=1, max_length=120)
    status: Literal["have", "strong", "intermediate", "needs_improvement", "lack", "clear"]


class RoadmapCreate(BaseModel):
    role: str | None = Field(default=None, max_length=200)
    job_id: uuid.UUID | None = None
    location: str | None = Field(default=None, max_length=120)
    deadline: date | None = None
    weekly_hours: float | None = Field(default=None, gt=0, le=80)
    max_skills: int = Field(default=roadmap.MAX_SKILLS, ge=1, le=10)
    skills: list[str] | None = Field(default=None, max_length=10)


class RoadmapUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    deadline: date | None = None
    weekly_hours: float | None = Field(default=None, gt=0, le=80)
    status: Literal["active", "archived", "completed"] | None = None


class ResourceIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    url: str | None = Field(default=None, max_length=1000, pattern=r"^https?://")
    kind: str = Field(default="user", max_length=20)


class MilestoneUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    objective: str | None = Field(default=None, max_length=2000)
    topics: list[str] | None = Field(default=None, max_length=20)
    project: str | None = Field(default=None, max_length=3000)
    estimated_hours: float | None = Field(default=None, ge=0, le=500)
    target_date: date | None = None
    notes: str | None = Field(default=None, max_length=5000)
    resources: list[ResourceIn] | None = Field(default=None, max_length=20)
    status: Literal["not_started", "in_progress", "completed", "skipped"] | None = None
    progress_note: str | None = Field(default=None, max_length=1000)


class MilestoneCreate(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    skill: str | None = Field(default=None, max_length=120)
    objective: str | None = Field(default=None, max_length=2000)
    topics: list[str] | None = Field(default=None, max_length=20)
    project: str | None = Field(default=None, max_length=3000)
    estimated_hours: float | None = Field(default=None, ge=0, le=500)
    target_date: date | None = None
    notes: str | None = Field(default=None, max_length=5000)
    after_id: uuid.UUID | None = None


class OrderIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


@router.get("/roles")
async def roles(db: DB, user: CurrentUser, location: str | None = Query(default=None, max_length=120)) -> dict:
    """Roles the analysis knows a baseline for, plus the user's own targets, with how many collected postings
    match each."""
    prefs = (await db.execute(select(UserProfile).where(UserProfile.user_id == user.id))).scalar_one_or_none()
    tax = get_taxonomy()
    mine = list(dict.fromkeys(r for r in (prefs.target_roles if prefs else []) if r))
    covered = {p.name for r in mine if (p := tax.role(r))}
    known = [r.name for r in tax.roles.values() if r.name not in covered]
    names = [*mine, *known]
    sizes = await market.role_sample_sizes(db, names, location)
    return {
        "roles": [
            {
                "role": n,
                "baseline": tax.role(n).name if tax.role(n) else None,
                "yours": n in mine,
                "postings": sizes[n],
            }
            for n in names
        ],
        "preferred_locations": list(prefs.preferred_locations) if prefs else [],
        "min_sample": market.MIN_SAMPLE,
    }


@router.get("/skill-gaps")
async def skill_gaps(
    db: DB,
    user: CurrentUser,
    role: str | None = Query(default=None, max_length=200),
    job_id: uuid.UUID | None = None,
    location: str | None = Query(default=None, max_length=120),
) -> dict:
    return await skill_gap.analyze(db, user.id, role=role, job_id=job_id, location=location)


@router.put("/skills/status")
async def set_skill_status(body: SkillStatusIn, db: DB, user: CurrentUser) -> dict:
    """Say whether you have a skill (optionally how well), don't have it, or clear your earlier answer."""
    return await skill_gap.set_skill_status(db, user.id, body.skill, body.status)


@router.get("/market")
async def market_insights(
    db: DB,
    user: CurrentUser,
    role: str | None = Query(default=None, max_length=200),
    location: str | None = Query(default=None, max_length=120),
) -> dict:
    return await market.insights(db, role, location)


@router.get("/roadmap")
async def list_roadmaps(db: DB, user: CurrentUser) -> list[dict]:
    return [roadmap.serialize(r) for r in await roadmap.list_for_user(db, user.id)]


@router.post("/roadmap", status_code=201, dependencies=_ai_limit)
async def create_roadmap(body: RoadmapCreate, db: DB, user: CurrentUser) -> dict:
    rm = await roadmap.generate(
        db,
        user.id,
        role=body.role,
        job_id=body.job_id,
        location=body.location,
        deadline=body.deadline,
        weekly_hours=body.weekly_hours,
        max_skills=body.max_skills,
        skills=body.skills,
    )
    return roadmap.serialize(rm)


@router.get("/roadmap/{roadmap_id}")
async def get_roadmap(roadmap_id: uuid.UUID, db: DB, user: CurrentUser) -> dict:
    return roadmap.serialize(await roadmap.get(db, user.id, roadmap_id))


@router.patch("/roadmap/{roadmap_id}")
async def update_roadmap(roadmap_id: uuid.UUID, body: RoadmapUpdate, db: DB, user: CurrentUser) -> dict:
    data = body.model_dump(exclude_unset=True)
    return roadmap.serialize(await roadmap.update_roadmap(db, user.id, roadmap_id, data))


@router.delete("/roadmap/{roadmap_id}", response_model=Message)
async def delete_roadmap(roadmap_id: uuid.UUID, db: DB, user: CurrentUser) -> Message:
    await roadmap.delete_roadmap(db, user.id, roadmap_id)
    return Message(message="Roadmap deleted.")


@router.get("/roadmap/{roadmap_id}/reassess")
async def reassess(roadmap_id: uuid.UUID, db: DB, user: CurrentUser) -> dict:
    return await roadmap.reassess(db, user.id, roadmap_id)


@router.post("/roadmap/{roadmap_id}/milestones", status_code=201)
async def add_milestone(roadmap_id: uuid.UUID, body: MilestoneCreate, db: DB, user: CurrentUser) -> dict:
    return roadmap.serialize(await roadmap.add_milestone(db, user.id, roadmap_id, body.model_dump(exclude_unset=True)))


@router.patch("/roadmap/{roadmap_id}/milestones/{milestone_id}")
async def update_milestone(
    roadmap_id: uuid.UUID, milestone_id: uuid.UUID, body: MilestoneUpdate, db: DB, user: CurrentUser
) -> dict:
    data = body.model_dump(exclude_unset=True, mode="python")
    if "resources" in data and data["resources"] is not None:
        data["resources"] = [r if isinstance(r, dict) else r.model_dump() for r in data["resources"]]
    return roadmap.serialize(await roadmap.update_milestone(db, user.id, roadmap_id, milestone_id, data))


@router.delete("/roadmap/{roadmap_id}/milestones/{milestone_id}")
async def delete_milestone(roadmap_id: uuid.UUID, milestone_id: uuid.UUID, db: DB, user: CurrentUser) -> dict:
    return roadmap.serialize(await roadmap.delete_milestone(db, user.id, roadmap_id, milestone_id))


@router.put("/roadmap/{roadmap_id}/order")
async def reorder(roadmap_id: uuid.UUID, body: OrderIn, db: DB, user: CurrentUser) -> dict:
    return roadmap.serialize(await roadmap.reorder(db, user.id, roadmap_id, body.ids))
