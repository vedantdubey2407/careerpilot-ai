from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.enums import FeedbackType
from app.schemas.jobs import JobCard

Status = Literal["active", "new", "all", "saved", "interested", "applied", "dismissed", "not_relevant"]


class ComponentScore(BaseModel):
    score: float | None  # 0–100; None = unavailable for this posting
    weight: float  # configured weight
    effective_weight: float  # after redistributing unavailable components
    contribution: float  # effective_weight * score


class MatchExplanation(BaseModel):
    summary: str
    positives: list[str]
    concerns: list[str]
    skills_matched: list[str]
    skills_missing_required: list[str]
    skills_missing_preferred: list[str]


class ScoreCap(BaseModel):
    rule: str  # outside_your_country | seniority_gap
    cap: float
    reason: str


class RecommendationOut(BaseModel):
    id: uuid.UUID
    score: float  # final score, after any cap
    weighted_score: float  # sum of the weighted components before caps
    caps_applied: list[ScoreCap]
    job: JobCard
    components: dict[str, ComponentScore]
    explanation: MatchExplanation
    feedback: FeedbackType | None
    scoring_version: str
    updated_at: datetime


class RecommendationDetail(RecommendationOut):
    breakdown: dict  # full inputs and sub-scores per component
    weights: dict[str, float]


class RecommendationList(BaseModel):
    items: list[RecommendationOut]
    total: int
    page: int
    page_size: int
    generated_at: datetime | None
    weights: dict[str, float]
    scoring_version: str


class GenerateResponse(BaseModel):
    generated: int
    scored: int
    pool: int
    excluded_by_feedback: int
    semantic_available: bool
    embedding_model: str | None
    notes: list[str]
    generated_at: datetime
    timings_ms: dict[str, float] = {}


class FeedbackRequest(BaseModel):
    job_id: uuid.UUID
    feedback: FeedbackType
    rating: float | None = Field(None, ge=1, le=5)


class FeedbackOut(BaseModel):
    job_id: uuid.UUID
    feedback: FeedbackType
    rating: float | None
    created_at: datetime
