"""add document details, collections, saved answers and summary sources

Revision ID: 20261213_15
Revises: 20261212_14
Create Date: 2026-12-13 10:00:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "20261213_15"
down_revision: str | Sequence[str] | None = "20261212_14"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("knowledge_summaries", sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.create_table(
        "document_details",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("value", sa.String(length=300), nullable=False),
        sa.Column("about", sa.String(length=300), server_default="", nullable=False),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("section", sa.String(length=255), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="suggested", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "kind IN ('person', 'organisation', 'amount', 'date', 'deadline', 'tag')", name="ck_document_details_kind",
        ),
        sa.CheckConstraint("status IN ('suggested', 'accepted', 'dismissed')", name="ck_document_details_status"),
        sa.ForeignKeyConstraint(["document_id"], ["knowledge_documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", "kind", "value", "about", name="uq_document_details_value"),
    )
    op.create_index(op.f("ix_document_details_user_id"), "document_details", ["user_id"], unique=False)
    op.create_table(
        "document_collections",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "name", name="uq_document_collections_name"),
    )
    op.create_table(
        "collection_documents",
        sa.Column("collection_id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["collection_id"], ["document_collections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["knowledge_documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("collection_id", "document_id"),
    )
    op.create_index(op.f("ix_collection_documents_document_id"), "collection_documents", ["document_id"], unique=False)
    op.create_table(
        "saved_answers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("question", sa.String(length=500), nullable=False),
        sa.Column("points", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_saved_answers_user_id"), "saved_answers", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_saved_answers_user_id"), table_name="saved_answers")
    op.drop_table("saved_answers")
    op.drop_index(op.f("ix_collection_documents_document_id"), table_name="collection_documents")
    op.drop_table("collection_documents")
    op.drop_table("document_collections")
    op.drop_index(op.f("ix_document_details_user_id"), table_name="document_details")
    op.drop_table("document_details")
    op.drop_column("knowledge_summaries", "details")
