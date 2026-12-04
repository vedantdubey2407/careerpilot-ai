from __future__ import annotations

import enum

StrEnum = enum.StrEnum


class ResumeStatus(StrEnum):
    uploaded = "uploaded"
    processing = "processing"
    parsed = "parsed"
    failed = "failed"


class SkillImportance(StrEnum):
    required = "required"  # in a requirements section or stated as a must
    preferred = "preferred"  # in a nice-to-have / bonus section
    mentioned = "mentioned"  # elsewhere in the posting; weakest signal


class SkillLevel(StrEnum):
    strong = "strong"
    intermediate = "intermediate"
    needs_improvement = "needs_improvement"
    missing = "missing"
    not_assessed = "not_assessed"


class WorkMode(StrEnum):
    remote = "remote"
    hybrid = "hybrid"
    onsite = "onsite"
    unknown = "unknown"


class EmploymentType(StrEnum):
    full_time = "full_time"
    part_time = "part_time"
    internship = "internship"
    contract = "contract"
    temporary = "temporary"
    unknown = "unknown"


class ExperienceLevel(StrEnum):
    internship = "internship"
    entry = "entry"
    mid = "mid"
    senior = "senior"
    lead = "lead"
    unknown = "unknown"


class FeedbackType(StrEnum):
    saved = "saved"
    dismissed = "dismissed"
    applied = "applied"
    interested = "interested"
    not_relevant = "not_relevant"


class ApplicationStatus(StrEnum):
    saved = "saved"
    interested = "interested"
    applied = "applied"
    assessment = "assessment"
    interview = "interview"
    offer = "offer"
    rejected = "rejected"
    withdrawn = "withdrawn"


class MemoryCategory(StrEnum):
    profile = "profile"
    skills = "skills"
    career_goal = "career_goal"
    job_preference = "job_preference"
    interaction = "interaction"
    learning_progress = "learning_progress"
    application_context = "application_context"


class MilestoneStatus(StrEnum):
    not_started = "not_started"
    in_progress = "in_progress"
    completed = "completed"
    skipped = "skipped"


class InterviewStatus(StrEnum):
    active = "active"
    completed = "completed"
    abandoned = "abandoned"


class QuestionCategory(StrEnum):
    technical = "technical"
    hr = "hr"
    behavioral = "behavioral"
    resume = "resume"
    project = "project"
    job_specific = "job_specific"


class DocumentKind(StrEnum):
    resume = "resume"
    cover_letter = "cover_letter"
    professional_summary = "professional_summary"
    linkedin_summary = "linkedin_summary"
    recruiter_outreach = "recruiter_outreach"
    project_description = "project_description"
    interview_introduction = "interview_introduction"
    followup = "followup"


class MessageRole(StrEnum):
    user = "user"
    assistant = "assistant"
    tool = "tool"
    system = "system"


class TraceStatus(StrEnum):
    started = "started"
    succeeded = "succeeded"
    failed = "failed"
    interrupted = "interrupted"


class IngestionStatus(StrEnum):
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    skipped = "skipped"  # cooldown / not configured
