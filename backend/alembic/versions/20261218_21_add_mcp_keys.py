"""add mcp keys: scoped keys for outside apps, and which key proposed an action

Revision ID: 20261218_21
Revises: 20261218_20
Create Date: 2026-12-18 18:00:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20261218_21"
down_revision: str | Sequence[str] | None = "20261218_20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mcp_keys",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("prefix", sa.String(length=16), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("scope", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("scope IN ('read', 'propose')", name="ck_mcp_keys_scope"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(op.f("ix_mcp_keys_user_id"), "mcp_keys", ["user_id"], unique=False)
    op.add_column("assistant_actions", sa.Column("mcp_key_id", sa.Integer(), nullable=True))
    op.create_index(op.f("ix_assistant_actions_mcp_key_id"), "assistant_actions", ["mcp_key_id"], unique=False)
    op.create_foreign_key(
        "assistant_actions_mcp_key_id_fkey", "assistant_actions", "mcp_keys", ["mcp_key_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    # Keys are how outside apps reach the owner's records, so they are not dropped silently.
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM mcp_keys)
            THEN RAISE EXCEPTION 'MCP keys exist. Revoke and remove them before downgrading.';
            END IF;
        END $$
    """)
    op.drop_constraint("assistant_actions_mcp_key_id_fkey", "assistant_actions", type_="foreignkey")
    op.drop_index(op.f("ix_assistant_actions_mcp_key_id"), table_name="assistant_actions")
    op.drop_column("assistant_actions", "mcp_key_id")
    op.drop_index(op.f("ix_mcp_keys_user_id"), table_name="mcp_keys")
    op.drop_table("mcp_keys")
