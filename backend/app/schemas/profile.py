from __future__ import annotations

from pydantic import BaseModel, Field

from app.models.enums import EmploymentType, ExperienceLevel, WorkMode
from app.schemas.auth import UserOut
from app.schemas.common import ORMModel


class UserProfileOut(ORMModel):
    headline: str | None
    location: str | None
    career_goal: str | None
    target_roles: list[str]
    preferred_locations: list[str]
    work_modes: list[WorkMode]
    employment_types: list[EmploymentType]
    experience_level: ExperienceLevel
    onboarding_completed: bool
    memory_consent: bool


class ProfileResponse(BaseModel):
    user: UserOut
    profile: UserProfileOut


class ProfileUpdate(BaseModel):
    full_name: str | None = Field(None, max_length=200)
    headline: str | None = Field(None, max_length=300)
    location: str | None = Field(None, max_length=200)
    career_goal: str | None = Field(None, max_length=4000)
    onboarding_completed: bool | None = None
    memory_consent: bool | None = None


class PreferencesUpdate(BaseModel):
    target_roles: list[str] | None = Field(None, max_length=20)
    preferred_locations: list[str] | None = Field(None, max_length=20)
    work_modes: list[WorkMode] | None = None
    employment_types: list[EmploymentType] | None = None
    experience_level: ExperienceLevel | None = None
