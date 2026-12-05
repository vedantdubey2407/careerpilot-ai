from __future__ import annotations

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.config import get_settings
from app.database.base import Base, Timestamps, UUIDPk
from app.models.enums import MemoryCategory, MessageRole, TraceStatus

EMBED_DIM = get_settings().EMBEDDING_DIM


class Conversation(UUIDPk, Timestamps, Base):
    """A chat thread. `thread_id` is the LangGraph checkpointer thread identifier."""

    __tablename__ = "conversations"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str | None] = mapped_column(String(300))
    thread_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)


class ConversationMessage(UUIDPk, Timestamps, Base):
    __tablename__ = "conversation_messages"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role: Mapped[MessageRole] = mapped_column(Enum(MessageRole, name="message_role"), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Structured result cards, tool-execution summaries, source references. Never chain-of-thought.
    meta: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)


class AgentMemory(UUIDPk, Timestamps, Base):
    """Long-term semantic memory. Distinct from LangGraph conversation checkpoints."""

    __tablename__ = "agent_memories"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    category: Mapped[MemoryCategory] = mapped_column(Enum(MemoryCategory, name="memory_category"), nullable=False)
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    structured: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    # Provenance: where this memory came from (message id, resume version, user edit).
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_ref: Mapped[str | None] = mapped_column(String(200))
    confidence: Mapped[float] = mapped_column(Float, default=0.7, nullable=False)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_memories.id", ondelete="SET NULL")
    )
    user_edited: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBED_DIM))

    __table_args__ = (
        Index("ix_agent_memories_user_cat_active", "user_id", "category", "is_active"),
        Index("ix_agent_memories_user_cat_key", "user_id", "category", "key"),
    )


class DocumentChunk(UUIDPk, Timestamps, Base):
    """RAG chunk store. user_id is NULL only for shared, non-personal knowledge (e.g. learning resources)."""

    __tablename__ = "document_chunks"

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)  # resume|job|career_doc|learning|interview
    source_id: Mapped[str] = mapped_column(String(100), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBED_DIM), nullable=False)

    __table_args__ = (
        Index("ix_document_chunks_source", "source_type", "source_id"),
        Index("ix_document_chunks_user_source", "user_id", "source_type", "source_id"),
        Index("ix_document_chunks_fts", text("to_tsvector('english', content)"), postgresql_using="gin"),
        Index(
            "ix_document_chunks_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class AgentTrace(UUIDPk, Timestamps, Base):
    """Observability record per agent step / tool call. Never stores resume content or secrets."""

    __tablename__ = "agent_traces"

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    run_id: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    thread_id: Mapped[str | None] = mapped_column(String(100), index=True)
    workflow: Mapped[str] = mapped_column(String(80), nullable=False)
    node: Mapped[str | None] = mapped_column(String(80))
    tool: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[TraceStatus] = mapped_column(Enum(TraceStatus, name="trace_status"), nullable=False)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    model: Mapped[str | None] = mapped_column(String(200))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[float | None] = mapped_column(Float)
    error: Mapped[str | None] = mapped_column(Text)
