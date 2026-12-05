from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import MessageRole


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: uuid.UUID | None = None


class ApprovalRequest(BaseModel):
    approved: bool


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    id: uuid.UUID
    role: MessageRole
    content: str
    meta: dict  # cards, sources, citations, agents, pending approval; never chain-of-thought
    created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]
    pending_approval: dict | None
