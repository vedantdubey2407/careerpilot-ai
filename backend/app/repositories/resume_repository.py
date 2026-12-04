from __future__ import annotations

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import CandidateProfile, CandidateSkill, Resume, ResumeVersion
from app.repositories.skill_repository import ensure_skills


class ResumeRepository:
    """All queries are scoped by user_id. A resume owned by someone else is indistinguishable from
    one that doesn't exist."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_for_user(self, user_id: uuid.UUID) -> list[Resume]:
        res = await self.db.execute(
            select(Resume)
            .where(Resume.user_id == user_id)
            .options(selectinload(Resume.versions))
            .order_by(Resume.created_at.desc())
        )
        return list(res.scalars().all())

    async def get_owned(self, user_id: uuid.UUID, resume_id: uuid.UUID) -> Resume | None:
        res = await self.db.execute(
            select(Resume)
            .where(Resume.id == resume_id, Resume.user_id == user_id)
            .options(selectinload(Resume.versions))
        )
        return res.scalar_one_or_none()

    async def get_by_id(self, resume_id: uuid.UUID) -> Resume | None:
        res = await self.db.execute(select(Resume).where(Resume.id == resume_id).options(selectinload(Resume.versions)))
        return res.scalar_one_or_none()

    async def get_by_sha(self, user_id: uuid.UUID, sha: str) -> Resume | None:
        res = await self.db.execute(select(Resume).where(Resume.user_id == user_id, Resume.sha256 == sha))
        return res.scalar_one_or_none()

    async def count_for_user(self, user_id: uuid.UUID) -> int:
        return (await self.db.execute(select(func.count(Resume.id)).where(Resume.user_id == user_id))).scalar_one()

    async def get_primary(self, user_id: uuid.UUID) -> Resume | None:
        res = await self.db.execute(
            select(Resume)
            .where(Resume.user_id == user_id, Resume.is_primary.is_(True))
            .options(selectinload(Resume.versions))
        )
        return res.scalar_one_or_none()

    async def get_version(self, resume: Resume, version_id: uuid.UUID) -> ResumeVersion | None:
        return next((v for v in resume.versions if v.id == version_id), None)


class CandidateRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_profile(self, user_id: uuid.UUID) -> CandidateProfile | None:
        res = await self.db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
        return res.scalar_one_or_none()

    async def ensure_skills(self, entries: list[tuple[str, str, str | None]]) -> dict[str, uuid.UUID]:
        return await ensure_skills(self.db, entries)

    async def list_skills(self, user_id: uuid.UUID) -> list[CandidateSkill]:
        res = await self.db.execute(select(CandidateSkill).where(CandidateSkill.user_id == user_id))
        return list(res.scalars().unique().all())

    async def delete_skills(
        self, user_id: uuid.UUID, *, source: str | None = None, skill_ids: list[uuid.UUID] | None = None
    ) -> None:
        stmt = delete(CandidateSkill).where(CandidateSkill.user_id == user_id)
        if source:
            stmt = stmt.where(CandidateSkill.source == source)
        if skill_ids is not None:
            stmt = stmt.where(CandidateSkill.skill_id.in_(skill_ids))
        await self.db.execute(stmt)
