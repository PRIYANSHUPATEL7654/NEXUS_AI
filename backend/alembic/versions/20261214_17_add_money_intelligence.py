"""add money merchants, budgets and savings goals

Revision ID: 20261214_17
Revises: 20261213_16
Create Date: 2026-12-14 23:30:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20261214_17"
down_revision: str | Sequence[str] | None = "20261213_16"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SOURCES = "category_source IN ('user', 'rule', 'word', 'ai')"


def upgrade() -> None:
    for table, name in (("money_transactions", "ck_money_transactions_category_source"), ("money_transaction_drafts", "ck_money_drafts_category_source")):
        op.add_column(table, sa.Column("merchant", sa.String(length=120), nullable=True))
        op.add_column(table, sa.Column("category_source", sa.String(length=10), nullable=True))
        op.create_check_constraint(name, table, SOURCES)
    op.add_column("money_transactions", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "money_merchants",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=True),
        sa.Column("repeats", sa.Boolean(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("category IS NOT NULL OR repeats IS NOT NULL", name="ck_money_merchants_decision"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "key", name="uq_money_merchants_user_key"),
    )
    op.create_table(
        "money_budgets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_money_budgets_positive_amount"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "currency", "category", name="uq_money_budgets_user_currency_category"),
    )
    op.create_table(
        "savings_goals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("target_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("saved_amount", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False),
        sa.Column("target_date", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("saved_amount >= 0", name="ck_savings_goals_saved"),
        sa.CheckConstraint("target_amount > 0", name="ck_savings_goals_target"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_savings_goals_user_id"), "savings_goals", ["user_id"], unique=False)


def downgrade() -> None:
    # Losing budgets, goals and corrections silently would be worse than stopping.
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM money_merchants) OR EXISTS (SELECT 1 FROM money_budgets) OR EXISTS (SELECT 1 FROM savings_goals)
            THEN RAISE EXCEPTION 'Phase 5 money records exist. Back them up and remove them before downgrading.';
            END IF;
        END $$
    """)
    op.drop_index(op.f("ix_savings_goals_user_id"), table_name="savings_goals")
    for table in ("savings_goals", "money_budgets", "money_merchants"):
        op.drop_table(table)
    op.drop_column("money_transactions", "updated_at")
    for table, name in (("money_transaction_drafts", "ck_money_drafts_category_source"), ("money_transactions", "ck_money_transactions_category_source")):
        op.drop_constraint(name, table, type_="check")
        op.drop_column(table, "category_source")
        op.drop_column(table, "merchant")
