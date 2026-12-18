"""add work planning: plan sources, milestones, draft order, dependencies and quotes

Revision ID: 20261217_18
Revises: 20261214_17
Create Date: 2026-12-17 12:00:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "20261217_18"
down_revision: str | Sequence[str] | None = "20261214_17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMPTY_LIST = sa.text("'[]'::jsonb")


def upgrade() -> None:
    op.add_column("work_plan_imports", sa.Column("source", sa.String(length=20), server_default="document", nullable=False))
    op.create_check_constraint("ck_work_plan_imports_source", "work_plan_imports", "source IN ('document', 'ai_goal', 'ai_document', 'ai_steps')")
    op.add_column("work_plan_imports", sa.Column("objective", sa.Text(), nullable=True))
    op.add_column("work_plan_imports", sa.Column("risks", postgresql.JSONB(astext_type=sa.Text()), server_default=EMPTY_LIST, nullable=False))
    op.add_column("work_plan_imports", sa.Column("parent_task_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_work_plan_imports_parent_task", "work_plan_imports", "work_tasks", ["parent_task_id"], ["id"], ondelete="CASCADE")

    op.add_column("work_task_drafts", sa.Column("position", sa.Integer(), server_default="0", nullable=False))
    op.add_column("work_task_drafts", sa.Column("milestone", sa.String(length=200), nullable=True))
    op.add_column("work_task_drafts", sa.Column("depends_on", postgresql.JSONB(astext_type=sa.Text()), server_default=EMPTY_LIST, nullable=False))
    op.add_column("work_task_drafts", sa.Column("source_quote", sa.Text(), nullable=True))
    op.add_column("work_task_drafts", sa.Column("due_date_source", sa.String(length=20), nullable=True))
    op.create_check_constraint("ck_work_task_drafts_due_source", "work_task_drafts", "due_date_source IN ('document', 'schedule')")

    op.add_column("work_tasks", sa.Column("milestone", sa.String(length=200), nullable=True))


def downgrade() -> None:
    # Plans made by AI need the new columns, so they would be broken without them.
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM work_plan_imports WHERE source <> 'document') OR EXISTS (SELECT 1 FROM work_tasks WHERE milestone IS NOT NULL)
            THEN RAISE EXCEPTION 'Phase 6 work plans exist. Back them up and remove them before downgrading.';
            END IF;
        END $$
    """)
    op.drop_column("work_tasks", "milestone")
    op.drop_constraint("ck_work_task_drafts_due_source", "work_task_drafts", type_="check")
    for column in ("due_date_source", "source_quote", "depends_on", "milestone", "position"):
        op.drop_column("work_task_drafts", column)
    op.drop_constraint("fk_work_plan_imports_parent_task", "work_plan_imports", type_="foreignkey")
    op.drop_constraint("ck_work_plan_imports_source", "work_plan_imports", type_="check")
    for column in ("parent_task_id", "risks", "objective", "source"):
        op.drop_column("work_plan_imports", column)
