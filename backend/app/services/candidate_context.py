"""The user's own material for grounding generated text: resume text, structured profile, skills."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CandidateProfile, CandidateSkill, Resume, ResumeVersion, UserProfile
from app.models.enums import SkillLevel
from app.services.resume.schemas import ParseResult
from app.services.resume.service import render_text


@dataclass
class CandidateContext:
    resume_text: str = ""
    profile: CandidateProfile | None = None
    prefs: UserProfile | None = None
    skills: list[str] = field(default_factory=list)  # display names on the profile (not "missing")

    @property
    def has_resume(self) -> bool:
        return bool(self.resume_text.strip())

    @property
    def name(self) -> str | None:
        return self.profile.full_name if self.profile else None

    def projects(self) -> list[dict]:
        return list(self.profile.projects or []) if self.profile else []

    def experience(self) -> list[dict]:
        return list(self.profile.experience or []) if self.profile else []

    def target_role(self) -> str | None:
        return self.prefs.target_roles[0] if self.prefs and self.prefs.target_roles else None


async def load(db: AsyncSession, user_id: uuid.UUID) -> CandidateContext:
    ctx = CandidateContext()
    ctx.prefs = (await db.execute(select(UserProfile).where(UserProfile.user_id == user_id))).scalar_one_or_none()
    ctx.profile = (
        await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
    ).scalar_one_or_none()
    rows = (await db.execute(select(CandidateSkill).where(CandidateSkill.user_id == user_id))).scalars().unique()
    ctx.skills = sorted(cs.skill.display_name for cs in rows if cs.level != SkillLevel.missing)
    resume = (
        await db.execute(select(Resume).where(Resume.user_id == user_id, Resume.is_primary.is_(True)))
    ).scalar_one_or_none()
    if resume is not None:
        v = (
            await db.execute(
                select(ResumeVersion)
                .where(ResumeVersion.resume_id == resume.id)
                .order_by(ResumeVersion.version_number.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if v is not None and v.parsed_data:
            ctx.resume_text = v.extracted_text or render_text(ParseResult.model_validate(v.parsed_data))
    if not ctx.resume_text and ctx.profile is not None:
        # Profile entered by hand (no uploaded resume): build plain text from it so checks still have a source.
        p = ctx.profile
        parts = [p.summary or "", "Skills: " + ", ".join(ctx.skills)]
        for e in p.experience or []:
            parts.append(" ".join(str(x) for x in (e.get("title"), e.get("company"), *(e.get("bullets") or [])) if x))
        for pr in p.projects or []:
            parts.append(
                " ".join(
                    str(x)
                    for x in (
                        pr.get("name"),
                        pr.get("description"),
                        *(pr.get("technologies") or []),
                        *(pr.get("bullets") or []),
                    )
                    if x
                )
            )
        ctx.resume_text = "\n".join(x for x in parts if x.strip())
    return ctx
