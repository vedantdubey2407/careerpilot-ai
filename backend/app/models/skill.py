from __future__ import annotations

import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import Enum, Float, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import get_settings
from app.database.base import Base, Timestamps, UUIDPk
from app.models.enums import SkillImportance, SkillLevel

EMBED_DIM = get_settings().EMBEDDING_DIM


class Skill(UUIDPk, Timestamps, Base):
    """Canonical skill taxonomy entry. `name` is the normalized lowercase key."""

    __tablename__ = "skills"

    name: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str | None] = mapped_column(String(60), index=True)
    aliases: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBED_DIM))
    embedding_model: Mapped[str | None] = mapped_column(String(200))


class CandidateSkill(UUIDPk, Timestamps, Base):
    __tablename__ = "candidate_skills"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("skills.id", ondelete="CASCADE"), index=True, nullable=False
    )
    level: Mapped[SkillLevel] = mapped_column(
        Enum(SkillLevel, name="skill_level"), default=SkillLevel.not_assessed, nullable=False
    )
    # Evidence: where in the resume this skill is demonstrated (project names, roles).
    evidence: Mapped[list[dict]] = mapped_column(JSONB, default=list, nullable=False)
    source: Mapped[str] = mapped_column(String(40), default="resume", nullable=False)  # resume|user|assessment
    confidence: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)

    skill: Mapped[Skill] = relationship(lazy="joined")

    __table_args__ = (UniqueConstraint("user_id", "skill_id", name="uq_candidate_skills_user_skill"),)


class JobSkill(UUIDPk, Base):
    __tablename__ = "job_skills"

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("skills.id", ondelete="CASCADE"), index=True, nullable=False
    )
    importance: Mapped[SkillImportance] = mapped_column(Enum(SkillImportance, name="skill_importance"), nullable=False)

    skill: Mapped[Skill] = relationship(lazy="joined")

    __table_args__ = (UniqueConstraint("job_id", "skill_id", name="uq_job_skills_job_skill"),)
