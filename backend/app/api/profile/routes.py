from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.models import CandidateSkill, UserProfile
from app.schemas.auth import UserOut
from app.schemas.profile import PreferencesUpdate, ProfileResponse, ProfileUpdate, UserProfileOut

router = APIRouter(prefix="/profile", tags=["profile"])


async def _profile(db: DB, user: CurrentUser) -> UserProfile:
    res = await db.execute(select(UserProfile).where(UserProfile.user_id == user.id))
    profile = res.scalar_one_or_none()
    if profile is None:
        profile = UserProfile(user_id=user.id)
        db.add(profile)
        await db.flush()
    return profile


def _out(user, profile) -> ProfileResponse:
    return ProfileResponse(user=UserOut.model_validate(user), profile=UserProfileOut.model_validate(profile))


@router.get("", response_model=ProfileResponse)
async def get_profile(db: DB, user: CurrentUser) -> ProfileResponse:
    return _out(user, await _profile(db, user))


@router.patch("", response_model=ProfileResponse)
async def update_profile(body: ProfileUpdate, db: DB, user: CurrentUser) -> ProfileResponse:
    profile = await _profile(db, user)
    data = body.model_dump(exclude_unset=True)
    if "full_name" in data:
        user.full_name = data.pop("full_name")
    for k, v in data.items():
        setattr(profile, k, v)
    await db.commit()
    await db.refresh(profile)
    return _out(user, profile)


@router.patch("/preferences", response_model=ProfileResponse)
async def update_preferences(body: PreferencesUpdate, db: DB, user: CurrentUser) -> ProfileResponse:
    profile = await _profile(db, user)
    for k, v in body.model_dump(exclude_unset=True).items():
        if isinstance(v, list):
            v = [str(getattr(x, "value", x)).strip() for x in v if str(getattr(x, "value", x)).strip()]
        setattr(profile, k, v)
    await db.commit()
    await db.refresh(profile)
    return _out(user, profile)


@router.get("/skills")
async def get_skills(db: DB, user: CurrentUser) -> list[dict]:
    res = await db.execute(select(CandidateSkill).where(CandidateSkill.user_id == user.id))
    return [
        {
            "skill": cs.skill.display_name,
            "category": cs.skill.category,
            "level": cs.level.value,
            "evidence": cs.evidence,
            "source": cs.source,
            "confidence": cs.confidence,
        }
        for cs in res.scalars().unique().all()
    ]
