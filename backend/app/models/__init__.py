"""Import every model so Alembic autogenerate and relationship resolution see them."""

from app.models.career import (
    Application,
    CareerDocument,
    InterviewAnswer,
    InterviewQuestion,
    InterviewSession,
    LearningMilestone,
    LearningProgress,
    LearningRoadmap,
)
from app.models.conversation import AgentMemory, AgentTrace, Conversation, ConversationMessage, DocumentChunk
from app.models.job import IngestionRun, Job, JobEmbedding
from app.models.observability import LLMCall, RecommendationRun
from app.models.recommendation import Recommendation, RecommendationFeedback
from app.models.resume import CandidateProfile, Resume, ResumeVersion
from app.models.skill import CandidateSkill, JobSkill, Skill
from app.models.user import NotificationPreference, RefreshToken, User, UserProfile

__all__ = [
    "LLMCall",
    "RecommendationRun",
    "AgentMemory",
    "AgentTrace",
    "Application",
    "CandidateProfile",
    "CandidateSkill",
    "CareerDocument",
    "Conversation",
    "ConversationMessage",
    "DocumentChunk",
    "IngestionRun",
    "InterviewAnswer",
    "InterviewQuestion",
    "InterviewSession",
    "Job",
    "JobEmbedding",
    "JobSkill",
    "LearningMilestone",
    "LearningProgress",
    "LearningRoadmap",
    "NotificationPreference",
    "Recommendation",
    "RecommendationFeedback",
    "RefreshToken",
    "Resume",
    "ResumeVersion",
    "Skill",
    "User",
    "UserProfile",
]
