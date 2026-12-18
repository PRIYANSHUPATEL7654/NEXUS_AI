"""add question types, tutor messages and study plans

Revision ID: 20261213_16
Revises: 20261213_15
Create Date: 2026-12-13 20:00:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "20261213_16"
down_revision: str | Sequence[str] | None = "20261213_15"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("learning_topics", sa.Column("parent_topic_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "learning_topics_parent_topic_id_fkey", "learning_topics", "learning_topics", ["parent_topic_id"], ["id"], ondelete="SET NULL",
    )
    op.create_check_constraint("ck_learning_topics_parent", "learning_topics", "parent_topic_id <> id")
    op.create_index(op.f("ix_learning_topics_parent_topic_id"), "learning_topics", ["parent_topic_id"], unique=False)

    op.alter_column("quiz_questions", "correct_option_index", existing_type=sa.Integer(), nullable=True)
    op.add_column("quiz_questions", sa.Column("kind", sa.String(length=20), server_default="multiple_choice", nullable=False))
    op.add_column("quiz_questions", sa.Column("difficulty", sa.String(length=10), nullable=True))
    op.add_column("quiz_questions", sa.Column("answer_text", sa.Text(), nullable=True))
    op.add_column("quiz_questions", sa.Column("source_document_id", sa.Integer(), nullable=True))
    op.add_column("quiz_questions", sa.Column("quote", sa.Text(), nullable=True))
    op.add_column("quiz_questions", sa.Column("page_number", sa.Integer(), nullable=True))
    op.add_column("quiz_questions", sa.Column("section", sa.String(length=255), nullable=True))
    op.add_column("quiz_questions", sa.Column("fingerprint", sa.String(length=64), nullable=True))
    op.create_foreign_key(
        "quiz_questions_source_document_id_fkey", "quiz_questions", "knowledge_documents", ["source_document_id"], ["id"], ondelete="SET NULL",
    )
    op.create_check_constraint(
        "ck_quiz_questions_kind", "quiz_questions",
        "kind IN ('multiple_choice', 'true_false', 'short_answer', 'scenario', 'coding')",
    )
    op.create_check_constraint("ck_quiz_questions_difficulty", "quiz_questions", "difficulty IN ('easy', 'medium', 'hard')")
    op.create_check_constraint(
        "ck_quiz_questions_answer", "quiz_questions", "correct_option_index IS NOT NULL OR answer_text IS NOT NULL",
    )
    op.create_unique_constraint("uq_quiz_questions_fingerprint", "quiz_questions", ["topic_id", "fingerprint"])

    op.alter_column("quiz_attempts", "selected_option_index", existing_type=sa.Integer(), nullable=True)
    op.alter_column("quiz_attempts", "is_correct", existing_type=sa.Boolean(), nullable=True)
    op.add_column("quiz_attempts", sa.Column("answer_text", sa.Text(), nullable=True))
    op.add_column("quiz_attempts", sa.Column("self_marked", sa.Boolean(), server_default="false", nullable=False))

    op.create_table(
        "tutor_messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("topic_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=10), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("role IN ('learner', 'tutor')", name="ck_tutor_messages_role"),
        sa.ForeignKeyConstraint(["topic_id"], ["learning_topics.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_tutor_messages_user_id"), "tutor_messages", ["user_id"], unique=False)
    op.create_index(op.f("ix_tutor_messages_topic_id"), "tutor_messages", ["topic_id"], unique=False)

    op.create_table(
        "study_plans",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("goal_id", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("minutes_per_day", sa.Integer(), nullable=False),
        sa.Column("weekdays", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("end_date >= start_date", name="ck_study_plans_dates"),
        sa.CheckConstraint("minutes_per_day BETWEEN 15 AND 600", name="ck_study_plans_minutes"),
        sa.ForeignKeyConstraint(["goal_id"], ["learning_goals.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("goal_id"),
    )
    op.create_index(op.f("ix_study_plans_user_id"), "study_plans", ["user_id"], unique=False)

    op.create_table(
        "study_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("plan_id", sa.Integer(), nullable=False),
        sa.Column("topic_id", sa.Integer(), nullable=True),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="planned", nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('study', 'practice', 'quiz', 'revision', 'checkpoint')", name="ck_study_sessions_kind"),
        sa.CheckConstraint("status IN ('planned', 'done', 'skipped')", name="ck_study_sessions_status"),
        sa.CheckConstraint("minutes > 0", name="ck_study_sessions_minutes"),
        sa.ForeignKeyConstraint(["plan_id"], ["study_plans.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["topic_id"], ["learning_topics.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_study_sessions_plan_day", "study_sessions", ["plan_id", "day", "position"], unique=False)
    op.create_index(op.f("ix_study_sessions_user_id"), "study_sessions", ["user_id"], unique=False)
    op.create_index(op.f("ix_study_sessions_topic_id"), "study_sessions", ["topic_id"], unique=False)


def downgrade() -> None:
    # The older tables cannot hold these records, and losing them silently would be worse than stopping.
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM quiz_questions WHERE correct_option_index IS NULL OR kind <> 'multiple_choice')
                OR EXISTS (SELECT 1 FROM quiz_attempts WHERE selected_option_index IS NULL OR is_correct IS NULL)
                OR EXISTS (SELECT 1 FROM learning_topics WHERE parent_topic_id IS NOT NULL)
                OR EXISTS (SELECT 1 FROM tutor_messages) OR EXISTS (SELECT 1 FROM study_plans)
            THEN RAISE EXCEPTION 'Phase 4 learning records exist. Back them up and remove them before downgrading.';
            END IF;
        END $$
    """)
    op.drop_table("study_sessions")
    op.drop_table("study_plans")
    op.drop_table("tutor_messages")

    op.drop_column("quiz_attempts", "self_marked")
    op.drop_column("quiz_attempts", "answer_text")
    op.alter_column("quiz_attempts", "is_correct", existing_type=sa.Boolean(), nullable=False)
    op.alter_column("quiz_attempts", "selected_option_index", existing_type=sa.Integer(), nullable=False)

    op.drop_constraint("uq_quiz_questions_fingerprint", "quiz_questions", type_="unique")
    op.drop_constraint("ck_quiz_questions_answer", "quiz_questions", type_="check")
    op.drop_constraint("ck_quiz_questions_difficulty", "quiz_questions", type_="check")
    op.drop_constraint("ck_quiz_questions_kind", "quiz_questions", type_="check")
    op.drop_constraint("quiz_questions_source_document_id_fkey", "quiz_questions", type_="foreignkey")
    for column in ("fingerprint", "section", "page_number", "quote", "source_document_id", "answer_text", "difficulty", "kind"):
        op.drop_column("quiz_questions", column)
    op.alter_column("quiz_questions", "correct_option_index", existing_type=sa.Integer(), nullable=False)

    op.drop_index(op.f("ix_learning_topics_parent_topic_id"), table_name="learning_topics")
    op.drop_constraint("ck_learning_topics_parent", "learning_topics", type_="check")
    op.drop_constraint("learning_topics_parent_topic_id_fkey", "learning_topics", type_="foreignkey")
    op.drop_column("learning_topics", "parent_topic_id")
