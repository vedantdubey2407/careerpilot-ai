"""rag and memory indexes

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Keyword leg of hybrid RAG retrieval.
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_document_chunks_fts ON document_chunks "
        "USING gin (to_tsvector('english', content))"
    )
    op.create_index("ix_document_chunks_user_source", "document_chunks", ["user_id", "source_type", "source_id"])
    # Conflict resolution looks up the active memory for (user, category, key).
    op.create_index("ix_agent_memories_user_cat_key", "agent_memories", ["user_id", "category", "key"])


def downgrade() -> None:
    op.drop_index("ix_agent_memories_user_cat_key", table_name="agent_memories")
    op.drop_index("ix_document_chunks_user_source", table_name="document_chunks")
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_fts")
