"""career intelligence: skill self-assessment and editable roadmaps

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Skills the user says they don't have. Kept apart from candidate_skills so "lacks X" is never read as "has X".
    op.add_column(
        "user_profiles", sa.Column("lacking_skills", JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False)
    )
    op.add_column("learning_roadmaps", sa.Column("weekly_hours", sa.Float(), nullable=True))
    op.add_column(
        "learning_roadmaps",
        sa.Column("generated_by", sa.String(20), server_default="template", nullable=False),
    )
    op.add_column(
        "learning_milestones", sa.Column("skills", JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False)
    )
    op.add_column("learning_milestones", sa.Column("target_date", sa.Date(), nullable=True))
    op.add_column("learning_milestones", sa.Column("notes", sa.Text(), nullable=True))
    op.add_column(
        "learning_milestones",
        sa.Column("user_edited", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_index("ix_learning_progress_milestone", "learning_progress", ["milestone_id"])


def downgrade() -> None:
    op.drop_index("ix_learning_progress_milestone", table_name="learning_progress")
    for col in ("user_edited", "notes", "target_date", "skills"):
        op.drop_column("learning_milestones", col)
    op.drop_column("learning_roadmaps", "generated_by")
    op.drop_column("learning_roadmaps", "weekly_hours")
    op.drop_column("user_profiles", "lacking_skills")
