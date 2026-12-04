from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.core.errors import NotFoundError
from app.models import CandidateProfile, CandidateSkill, UserProfile
from app.repositories.resume_repository import CandidateRepository
from app.schemas.auth import UserOut
from app.schemas.profile import PreferencesUpdate, ProfileResponse, ProfileUpdate, UserProfileOut
from app.schemas.resume import CandidateProfileOut, CandidateProfileUpdate
from app.services.matching.experience import summarize_experience
from app.services.skills.taxonomy import get_taxonomy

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


@router.get("/candidate", response_model=CandidateProfileOut)
async def get_candidate(db: DB, user: CurrentUser) -> CandidateProfileOut:
    profile = await CandidateRepository(db).get_profile(user.id)
    if profile is None:
        raise NotFoundError("Upload a resume to create your candidate profile.", code="no_candidate_profile")
    return CandidateProfileOut.model_validate(profile)


@router.patch("/candidate", response_model=CandidateProfileOut)
async def update_candidate(body: CandidateProfileUpdate, db: DB, user: CurrentUser) -> CandidateProfileOut:
    """User corrections. Corrected profiles are not overwritten when a resume is re-processed."""
    repo = CandidateRepository(db)
    profile = await repo.get_profile(user.id)
    if profile is None:
        profile = CandidateProfile(user_id=user.id)
        db.add(profile)
    data = body.model_dump(exclude_unset=True, mode="json")
    skills = data.pop("skills", None)
    for k, v in data.items():
        setattr(profile, k, v)
    if "experience" in data:
        exp = summarize_experience(profile.experience or [])
        profile.total_experience_months = exp.total_months if exp.dated_roles else None
    if data:
        profile.user_corrected = True
        conf = dict(profile.extraction_confidence or {})
        for k in data:
            conf[k] = {"confidence": 1.0, "source": "user"}
        profile.extraction_confidence = conf
        profile.missing_fields = [f for f in (profile.missing_fields or []) if not data.get(f)]
    if skills is not None:
        tax = get_taxonomy()
        wanted: dict[str, tuple[str, str | None]] = {}
        for raw in skills:
            raw = raw.strip()
            if not raw:
                continue
            canon = tax.normalize(raw)
            name = canon or raw.lower()[:120]
            wanted[name] = (tax.display(canon) if canon else raw[:120], tax.category(canon) if canon else "other")
        ids = await repo.ensure_skills([(n, d, c) for n, (d, c) in wanted.items()])
        existing = {cs.skill_id: cs for cs in await repo.list_skills(user.id)}
        keep_ids = set(ids.values())
        await repo.delete_skills(user.id, skill_ids=[sid for sid in existing if sid not in keep_ids])
        for _name, sid in ids.items():
            if sid not in existing:
                db.add(
                    CandidateSkill(
                        user_id=user.id, skill_id=sid, evidence=[{"section": "user"}], source="user", confidence=1.0
                    )
                )
    await db.commit()
    await db.refresh(profile)
    return CandidateProfileOut.model_validate(profile)
