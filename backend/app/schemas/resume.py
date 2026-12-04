from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.enums import ResumeStatus
from app.schemas.common import ORMModel
from app.services.resume.schemas import (
    CertificationItem,
    EducationItem,
    ExperienceItem,
    ProjectItem,
)


class VersionSummary(ORMModel):
    id: uuid.UUID
    version_number: int
    label: str | None
    target_role: str | None
    is_optimized: bool
    created_at: datetime
    overall_score: int | None = None


class ResumeOut(ORMModel):
    id: uuid.UUID
    original_filename: str
    content_type: str
    size_bytes: int
    status: ResumeStatus
    error: str | None
    is_primary: bool
    created_at: datetime
    versions: list[VersionSummary] = []


class UploadResponse(BaseModel):
    resume: ResumeOut
    processing: Literal["inline", "queued"]


class VersionDetail(VersionSummary):
    parsed: dict
    analysis: dict | None


class AnalyzeRequest(BaseModel):
    resume_id: uuid.UUID
    version_id: uuid.UUID | None = None
    target_role: str | None = Field(None, max_length=200)


class ImproveRequest(BaseModel):
    resume_id: uuid.UUID
    kind: Literal["bullet", "summary", "project_description"] = "bullet"
    text: str = Field("", max_length=1500)
    target_role: str | None = Field(None, max_length=200)


class OptimizeRequest(BaseModel):
    resume_id: uuid.UUID
    target_role: str = Field(min_length=2, max_length=200)


class CandidateProfileOut(ORMModel):
    full_name: str | None
    email: str | None
    phone: str | None
    location: str | None
    summary: str | None
    education: list[dict]
    experience: list[dict]
    projects: list[dict]
    certifications: list[dict]
    achievements: list[str]
    extraction_confidence: dict
    missing_fields: list[str]
    user_corrected: bool
    resume_version_id: uuid.UUID | None


class CandidateProfileUpdate(BaseModel):
    full_name: str | None = Field(None, max_length=200)
    email: str | None = Field(None, max_length=320)
    phone: str | None = Field(None, max_length=50)
    location: str | None = Field(None, max_length=200)
    summary: str | None = Field(None, max_length=3000)
    education: list[EducationItem] | None = Field(None, max_length=20)
    experience: list[ExperienceItem] | None = Field(None, max_length=30)
    projects: list[ProjectItem] | None = Field(None, max_length=30)
    certifications: list[CertificationItem] | None = Field(None, max_length=40)
    achievements: list[str] | None = Field(None, max_length=40)
    skills: list[str] | None = Field(
        None, max_length=150, description="The complete skill list. Skills not included are removed."
    )
