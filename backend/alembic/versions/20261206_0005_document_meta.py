"""career documents: generation metadata (sources used, integrity checks)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("career_documents", sa.Column("meta", JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False))
    op.add_column(
        "career_documents",
        sa.Column("application_id", sa.UUID(), sa.ForeignKey("applications.id", ondelete="SET NULL"), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("career_documents", "application_id")
    op.drop_column("career_documents", "meta")
