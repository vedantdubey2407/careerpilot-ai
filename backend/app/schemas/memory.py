from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import MemoryCategory


class MemoryOut(BaseModel):
    id: uuid.UUID
    category: MemoryCategory
    key: str
    value: str
    items: list[str]
    evidence: str | None  # the user's words it came from, or "(edited by you)"
    source_type: str  # chat | user_edit
    source_ref: str | None
    confidence: float
    valid_from: datetime
    valid_until: datetime | None
    is_active: bool
    user_edited: bool


class MemoryList(BaseModel):
    items: list[MemoryOut]
    consent: bool  # memory is only extracted and used when this is on
    categories: dict[str, list[str]]  # allowed keys per category


class MemoryEdit(BaseModel):
    value: str = Field(default="", max_length=300)
    items: list[str] | None = Field(default=None, max_length=12)
