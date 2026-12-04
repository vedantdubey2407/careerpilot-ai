from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.enums import EmploymentType, ExperienceLevel, FeedbackType, IngestionStatus, WorkMode
from app.services.jobs.query_parser import SearchCriteria


class Salary(BaseModel):
    min: float | None
    max: float | None
    currency: str | None
    period: str | None
    is_estimated: bool


class SkillOverlap(BaseModel):
    """Compared against *your* skills. 'not_in_profile' means not on your resume/profile, not 'you lack it'."""

    required_matched: list[str]
    required_not_in_profile: list[str]
    preferred_matched: list[str]
    preferred_not_in_profile: list[str]


class JobCard(BaseModel):
    id: uuid.UUID
    title: str
    company: str
    location: str | None
    country: str | None
    work_mode: WorkMode
    employment_type: EmploymentType
    experience_level: ExperienceLevel
    min_years: float | None
    max_years: float | None
    salary: Salary | None
    posted_at: datetime | None
    retrieved_at: datetime
    source: str
    attribution: str
    url: str
    is_demo: bool
    description_is_snippet: bool
    required_skills: list[str]
    preferred_skills: list[str]
    mentioned_skills: list[str]
    overlap: SkillOverlap | None = None
    match_score: float | None = None  # from your latest generated recommendations, if this job is in them
    feedback: FeedbackType | None = None  # your latest feedback on this job


class SearchExplanation(BaseModel):
    score: float
    keyword_rank: int | None
    semantic_rank: int | None
    similarity: float | None
    matched_terms: list[str]
    keyword_contribution: float
    semantic_contribution: float


class SearchHit(BaseModel):
    job: JobCard
    explanation: SearchExplanation


class SearchRequest(BaseModel):
    query: str = Field("", max_length=500)
    criteria: SearchCriteria | None = Field(
        None, description="Explicit criteria. When given, the query is not re-parsed (UI chip edits)."
    )
    mode: Literal["hybrid", "keyword", "semantic"] = "hybrid"
    page: int = Field(1, ge=1, le=50)
    page_size: int = Field(20, ge=1, le=50)


class SearchResponse(BaseModel):
    query: str
    criteria: SearchCriteria
    interpretation: list[str]
    mode_used: Literal["hybrid", "keyword", "semantic"]
    semantic_available: bool
    embedding_model: str | None
    weights: dict[str, float]
    notes: list[str]
    total: int
    page: int
    page_size: int
    hits: list[SearchHit]


class JobDetail(JobCard):
    description: str
    category: str | None
    expires_at: datetime | None
    is_active: bool
    similar: list[tuple[JobCard, float]] = []


class IngestRequest(BaseModel):
    providers: list[str] | None = None
    force: bool = False


class IngestionRunOut(BaseModel):
    source: str
    scope: str | None
    status: IngestionStatus
    started_at: datetime
    finished_at: datetime | None
    fetched: int
    created: int
    updated: int
    unchanged: int
    expired: int
    duplicates: int
    embedded: int
    error: str | None

    model_config = {"from_attributes": True}


class SourceStatus(BaseModel):
    source: str
    attribution: str
    enabled: bool
    scopes: list[str]
    active_jobs: int
    last_run: IngestionRunOut | None
    terms: str
