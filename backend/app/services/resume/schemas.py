"""Structured resume schema. Used for LLM structured output, storage (resume_versions.parsed_data)
and the API. Every field is optional: missing information stays missing; it is never invented."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _clean_list(v: list[str] | None) -> list[str]:
    out: list[str] = []
    for x in v or []:
        x = (x or "").strip().lstrip("•-* ").strip()
        if x and x not in out:
            out.append(x)
    return out


class _Base(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class EducationItem(_Base):
    institution: str | None = Field(None, max_length=300)
    degree: str | None = Field(None, max_length=200)
    field_of_study: str | None = Field(None, max_length=200)
    start_year: int | None = Field(None, ge=1950, le=2100)
    graduation_year: int | None = Field(None, ge=1950, le=2100)
    grade: str | None = Field(None, max_length=60, description="CGPA/GPA/percentage exactly as written")
    location: str | None = Field(None, max_length=200)


class ExperienceItem(_Base):
    company: str | None = Field(None, max_length=200)
    title: str | None = Field(None, max_length=200)
    kind: Literal["job", "internship", "other"] = "other"
    start: str | None = Field(None, max_length=40, description="as written, e.g. 'Jun 2025'")
    end: str | None = Field(None, max_length=40, description="as written, e.g. 'Present'")
    location: str | None = Field(None, max_length=200)
    bullets: list[str] = Field(default_factory=list, max_length=30)

    _c = field_validator("bullets", mode="before")(_clean_list)


class ProjectItem(_Base):
    name: str | None = Field(None, max_length=200)
    description: str | None = Field(None, max_length=1500)
    technologies: list[str] = Field(default_factory=list, max_length=40)
    bullets: list[str] = Field(default_factory=list, max_length=30)
    link: str | None = Field(None, max_length=500)

    _c = field_validator("technologies", "bullets", mode="before")(_clean_list)


class CertificationItem(_Base):
    name: str | None = Field(None, max_length=300)
    issuer: str | None = Field(None, max_length=200)
    year: int | None = Field(None, ge=1950, le=2100)


class ParsedResume(_Base):
    full_name: str | None = Field(None, max_length=200)
    email: str | None = Field(None, max_length=320)
    phone: str | None = Field(None, max_length=50)
    location: str | None = Field(None, max_length=200)
    links: list[str] = Field(default_factory=list, max_length=20)
    summary: str | None = Field(None, max_length=3000)
    education: list[EducationItem] = Field(default_factory=list, max_length=20)
    experience: list[ExperienceItem] = Field(default_factory=list, max_length=30)
    projects: list[ProjectItem] = Field(default_factory=list, max_length=30)
    certifications: list[CertificationItem] = Field(default_factory=list, max_length=40)
    achievements: list[str] = Field(default_factory=list, max_length=40)
    skills: list[str] = Field(default_factory=list, max_length=150, description="skills exactly as listed")

    _c = field_validator("links", "achievements", "skills", mode="before")(_clean_list)


class FieldConfidence(BaseModel):
    confidence: float = Field(ge=0, le=1)
    source: Literal["rules", "llm", "rules+llm", "user"]


class SkillEvidence(BaseModel):
    skill: str  # canonical name
    display: str
    category: str | None
    evidence: list[dict] = Field(default_factory=list)  # [{"section": "projects", "item": "CareerPilot"}]


class ParseResult(BaseModel):
    """What the pipeline stores in resume_versions.parsed_data."""

    resume: ParsedResume
    skills: list[SkillEvidence]
    confidence: dict[str, FieldConfidence]
    missing_fields: list[str]
    warnings: list[str]
    method: Literal["rules", "rules+llm"]
    llm_model: str | None = None
    dropped_ungrounded: list[str] = Field(default_factory=list)
    extraction: dict = Field(default_factory=dict)  # {"method": "...", "page_count": n}
    taxonomy_version: str
