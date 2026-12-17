"""add assistant actions: changes the assistant proposes and the owner approves

Revision ID: 20261218_20
Revises: 20261218_19
Create Date: 2026-12-18 12:00:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "20261218_20"
down_revision: str | Sequence[str] | None = "20261218_19"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "assistant_actions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=True),
        sa.Column("tool", sa.String(length=60), nullable=False),
        sa.Column("access", sa.String(length=20), nullable=False),
        sa.Column("arguments", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("before", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("summary", sa.String(length=300), nullable=False),
        sa.Column("changes", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="proposed", nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('proposed', 'done', 'rejected', 'failed', 'expired')", name="ck_assistant_actions_status"),
        sa.CheckConstraint("access IN ('write', 'delete')", name="ck_assistant_actions_access"),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_assistant_actions_user_id"), "assistant_actions", ["user_id"], unique=False)
    op.create_index(op.f("ix_assistant_actions_conversation_id"), "assistant_actions", ["conversation_id"], unique=False)


def downgrade() -> None:
    # The table is the record of what the assistant changed, so it is not dropped silently.
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM assistant_actions)
            THEN RAISE EXCEPTION 'Assistant actions exist. Back them up and remove them before downgrading.';
            END IF;
        END $$
    """)
    op.drop_index(op.f("ix_assistant_actions_conversation_id"), table_name="assistant_actions")
    op.drop_index(op.f("ix_assistant_actions_user_id"), table_name="assistant_actions")
    op.drop_table("assistant_actions")
