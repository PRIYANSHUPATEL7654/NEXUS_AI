from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Computed, Date, DateTime, ForeignKey, Index, Integer,
    Numeric, String, Text, UniqueConstraint, false, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    age: Mapped[int] = mapped_column(nullable=False)
    hashed_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=false(), nullable=False)

    profile: Mapped["UserProfile"] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True, uselist=False)
    files: Mapped[list["StoredFile"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    import_jobs: Mapped[list["ImportJob"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    knowledge_documents: Mapped[list["KnowledgeDocument"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    knowledge_summaries: Mapped[list["KnowledgeSummary"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    learning_goals: Mapped[list["LearningGoal"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    learning_topics: Mapped[list["LearningTopic"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    learning_progress_entries: Mapped[list["LearningProgressEntry"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    quiz_questions: Mapped[list["QuizQuestion"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    quiz_attempts: Mapped[list["QuizAttempt"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    money_import_batches: Mapped[list["MoneyImportBatch"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    money_transaction_drafts: Mapped[list["MoneyTransactionDraft"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    money_transactions: Mapped[list["MoneyTransaction"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    money_merchants: Mapped[list["MoneyMerchant"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    money_budgets: Mapped[list["MoneyBudget"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    savings_goals: Mapped[list["SavingsGoal"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    work_projects: Mapped[list["WorkProject"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    work_tasks: Mapped[list["WorkTask"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    work_plan_imports: Mapped[list["WorkPlanImport"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    work_task_drafts: Mapped[list["WorkTaskDraft"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    intelligence_runs: Mapped[list["IntelligenceRun"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    conversations: Mapped[list["Conversation"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    memory_entries: Mapped[list["MemoryEntry"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    assistant_actions: Mapped[list["AssistantAction"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    mcp_keys: Mapped[list["McpKey"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    notifications: Mapped[list["Notification"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    background_jobs: Mapped[list["BackgroundJob"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    ai_usage_events: Mapped[list["AIUsageEvent"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    timezone: Mapped[str] = mapped_column(String(50), default="UTC", server_default="UTC", nullable=False)
    preferred_currency: Mapped[str] = mapped_column(String(3), default="INR", server_default="INR", nullable=False)
    learning_goals: Mapped[str | None] = mapped_column(Text, nullable=True)
    work_preferences: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False)
    privacy_preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False)
    notification_preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False)
    ai_consent_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ai_consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="profile")


class StoredFile(Base):
    __tablename__ = "files"
    __table_args__ = (
        CheckConstraint("processing_status IN ('uploaded', 'extracting', 'parsing', 'awaiting_review', 'completed', 'failed')", name="ck_files_processing_status"),
        UniqueConstraint("user_id", "sha256_hash", name="uq_files_user_hash"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    extension: Mapped[str] = mapped_column(String(20), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    processing_status: Mapped[str] = mapped_column(String(30), default="uploaded", server_default="uploaded", nullable=False, index=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="files")
    import_jobs: Mapped[list["ImportJob"]] = relationship(back_populates="file", cascade="all, delete-orphan", passive_deletes=True)
    knowledge_document: Mapped["KnowledgeDocument | None"] = relationship(back_populates="file", uselist=False)


class ImportJob(Base):
    __tablename__ = "import_jobs"
    __table_args__ = (
        CheckConstraint("target_module IN ('knowledge', 'money', 'work')", name="ck_import_jobs_target_module"),
        CheckConstraint("status IN ('uploaded', 'extracting', 'parsing', 'awaiting_review', 'completed', 'failed')", name="ck_import_jobs_status"),
        UniqueConstraint("file_id", "target_module", name="uq_import_jobs_file_module"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    file_id: Mapped[int] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"), nullable=False, index=True)
    target_module: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="uploaded", server_default="uploaded", nullable=False, index=True)
    extraction_method: Mapped[str | None] = mapped_column(String(50), nullable=True)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_item_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    warnings: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="import_jobs")
    file: Mapped[StoredFile] = relationship(back_populates="import_jobs")
    knowledge_document: Mapped["KnowledgeDocument | None"] = relationship(back_populates="import_job", uselist=False)


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("files.id", ondelete="SET NULL"), unique=True, nullable=True)
    import_job_id: Mapped[int | None] = mapped_column(ForeignKey("import_jobs.id", ondelete="SET NULL"), unique=True, nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False)
    extracted_text: Mapped[str] = mapped_column(Text, nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(50), nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="knowledge_documents")
    file: Mapped[StoredFile | None] = relationship(back_populates="knowledge_document")
    import_job: Mapped[ImportJob | None] = relationship(back_populates="knowledge_document")
    summaries: Mapped[list["KnowledgeSummary"]] = relationship(back_populates="document", cascade="all, delete-orphan", passive_deletes=True)
    learning_topics: Mapped[list["LearningTopic"]] = relationship(back_populates="source_document")


class DocumentChunk(Base):
    """One searchable passage. The vector is empty until local AI prepares it."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        CheckConstraint("(embedding IS NULL) = (embedding_model IS NULL)", name="ck_document_chunks_embedding_model"),
        UniqueConstraint("document_id", "position", name="uq_document_chunks_position"),
        Index("ix_document_chunks_search_text", "search_text", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section: Mapped[str | None] = mapped_column(String(255), nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    search_text: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english'::regconfig, text)", persisted=True), nullable=False, deferred=True,
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(1024), nullable=True, deferred=True)
    embedding_model: Mapped[str | None] = mapped_column(String(100), nullable=True)


class KnowledgeSummary(Base):
    __tablename__ = "knowledge_summaries"
    __table_args__ = (CheckConstraint("summary_type IN ('short', 'detailed', 'revision_notes', 'key_insights')", name="ck_knowledge_summaries_type"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    summary_type: Mapped[str] = mapped_column(String(30), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    generation_method: Mapped[str] = mapped_column(String(50), default="local_extractive_v1", server_default="local_extractive_v1", nullable=False)
    # Sources and coverage of an AI summary. Empty for basic summaries.
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="knowledge_summaries")
    document: Mapped[KnowledgeDocument] = relationship(back_populates="summaries")


class DocumentDetail(Base):
    """Something AI found in a document. It stays a suggestion until the owner accepts it."""

    __tablename__ = "document_details"
    __table_args__ = (
        CheckConstraint("kind IN ('person', 'organisation', 'amount', 'date', 'deadline', 'tag')", name="ck_document_details_kind"),
        CheckConstraint("status IN ('suggested', 'accepted', 'dismissed')", name="ck_document_details_status"),
        UniqueConstraint("document_id", "kind", "value", "about", name="uq_document_details_value"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    value: Mapped[str] = mapped_column(String(300), nullable=False)
    about: Mapped[str] = mapped_column(String(300), default="", server_default="", nullable=False)
    quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section: Mapped[str | None] = mapped_column(String(255), nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="suggested", server_default="suggested", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DocumentCollection(Base):
    __tablename__ = "document_collections"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_document_collections_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class CollectionDocument(Base):
    __tablename__ = "collection_documents"

    collection_id: Mapped[int] = mapped_column(ForeignKey("document_collections.id", ondelete="CASCADE"), primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), primary_key=True, index=True)


class SavedAnswer(Base):
    """An answer its owner chose to keep. Its points carry the quotes and sources."""

    __tablename__ = "saved_answers"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    question: Mapped[str] = mapped_column(String(500), nullable=False)
    points: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LearningGoal(Base):
    __tablename__ = "learning_goals"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'paused', 'completed')", name="ck_learning_goals_status"),
        CheckConstraint("priority BETWEEN 1 AND 5", name="ck_learning_goals_priority"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active", nullable=False, index=True)
    priority: Mapped[int] = mapped_column(Integer, default=3, server_default="3", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="learning_goals")
    topics: Mapped[list["LearningTopic"]] = relationship(back_populates="goal", cascade="all, delete-orphan", passive_deletes=True)


class LearningTopic(Base):
    __tablename__ = "learning_topics"
    __table_args__ = (
        CheckConstraint("current_level BETWEEN 0 AND 100", name="ck_learning_topics_current_level"),
        CheckConstraint("target_level BETWEEN 1 AND 100", name="ck_learning_topics_target_level"),
        CheckConstraint("status IN ('not_started', 'in_progress', 'mastered')", name="ck_learning_topics_status"),
        UniqueConstraint("goal_id", "title", name="uq_learning_topics_goal_title"),
        CheckConstraint("parent_topic_id <> id", name="ck_learning_topics_parent"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    goal_id: Mapped[int] = mapped_column(ForeignKey("learning_goals.id", ondelete="CASCADE"), nullable=False, index=True)
    parent_topic_id: Mapped[int | None] = mapped_column(ForeignKey("learning_topics.id", ondelete="SET NULL"), nullable=True, index=True)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    current_level: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    target_level: Mapped[int] = mapped_column(Integer, default=80, server_default="80", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="not_started", server_default="not_started", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="learning_topics")
    goal: Mapped[LearningGoal] = relationship(back_populates="topics")
    source_document: Mapped[KnowledgeDocument | None] = relationship(back_populates="learning_topics")
    progress_entries: Mapped[list["LearningProgressEntry"]] = relationship(back_populates="topic", cascade="all, delete-orphan", passive_deletes=True)
    quiz_questions: Mapped[list["QuizQuestion"]] = relationship(back_populates="topic", cascade="all, delete-orphan", passive_deletes=True)


class LearningProgressEntry(Base):
    __tablename__ = "learning_progress_entries"
    __table_args__ = (
        CheckConstraint("progress_percent BETWEEN 0 AND 100", name="ck_learning_progress_percent"),
        CheckConstraint("study_minutes BETWEEN 0 AND 1440", name="ck_learning_progress_study_minutes"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("learning_topics.id", ondelete="CASCADE"), nullable=False, index=True)
    progress_percent: Mapped[int] = mapped_column(Integer, nullable=False)
    study_minutes: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="learning_progress_entries")
    topic: Mapped[LearningTopic] = relationship(back_populates="progress_entries")


class QuizQuestion(Base):
    __tablename__ = "quiz_questions"
    __table_args__ = (
        CheckConstraint("correct_option_index BETWEEN 0 AND 3", name="ck_quiz_questions_correct_index"),
        CheckConstraint(
            "kind IN ('multiple_choice', 'true_false', 'short_answer', 'scenario', 'coding')", name="ck_quiz_questions_kind",
        ),
        CheckConstraint("difficulty IN ('easy', 'medium', 'hard')", name="ck_quiz_questions_difficulty"),
        CheckConstraint("correct_option_index IS NOT NULL OR answer_text IS NOT NULL", name="ck_quiz_questions_answer"),
        UniqueConstraint("topic_id", "fingerprint", name="uq_quiz_questions_fingerprint"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("learning_topics.id", ondelete="CASCADE"), nullable=False, index=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    # Empty for questions answered in words. Those have an answer_text instead.
    correct_option_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), default="multiple_choice", server_default="multiple_choice", nullable=False)
    difficulty: Mapped[str | None] = mapped_column(String(10), nullable=True)
    answer_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="SET NULL"), nullable=True)
    quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Empty for questions made before repeats were prevented.
    fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    generation_method: Mapped[str] = mapped_column(String(50), default="local_cloze_v1", server_default="local_cloze_v1", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="quiz_questions")
    topic: Mapped[LearningTopic] = relationship(back_populates="quiz_questions")
    attempts: Mapped[list["QuizAttempt"]] = relationship(back_populates="question", cascade="all, delete-orphan", passive_deletes=True)


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"
    __table_args__ = (CheckConstraint("selected_option_index BETWEEN 0 AND 3", name="ck_quiz_attempts_selected_index"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("quiz_questions.id", ondelete="CASCADE"), nullable=False, index=True)
    selected_option_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    answer_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Empty while an answer in words waits for the learner to mark it.
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    self_marked: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="quiz_attempts")
    question: Mapped[QuizQuestion] = relationship(back_populates="attempts")


class TutorMessage(Base):
    """One message between a learner and the tutor, kept until the learner deletes it."""

    __tablename__ = "tutor_messages"
    __table_args__ = (CheckConstraint("role IN ('learner', 'tutor')", name="ck_tutor_messages_role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("learning_topics.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(10), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # A reply keeps the statements it took from documents apart from what the model only remembers.
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class StudyPlan(Base):
    """The calendar of one goal."""

    __tablename__ = "study_plans"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ck_study_plans_dates"),
        CheckConstraint("minutes_per_day BETWEEN 15 AND 600", name="ck_study_plans_minutes"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    goal_id: Mapped[int] = mapped_column(ForeignKey("learning_goals.id", ondelete="CASCADE"), nullable=False, unique=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    minutes_per_day: Mapped[int] = mapped_column(Integer, nullable=False)
    # Monday is 0.
    weekdays: Mapped[list[int]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class StudySession(Base):
    __tablename__ = "study_sessions"
    __table_args__ = (
        CheckConstraint("kind IN ('study', 'practice', 'quiz', 'revision', 'checkpoint')", name="ck_study_sessions_kind"),
        CheckConstraint("status IN ('planned', 'done', 'skipped')", name="ck_study_sessions_status"),
        CheckConstraint("minutes > 0", name="ck_study_sessions_minutes"),
        Index("ix_study_sessions_plan_day", "plan_id", "day", "position"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("study_plans.id", ondelete="CASCADE"), nullable=False)
    # A checkpoint covers the whole week, so it has no single topic.
    topic_id: Mapped[int | None] = mapped_column(ForeignKey("learning_topics.id", ondelete="CASCADE"), nullable=True, index=True)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="planned", server_default="planned", nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MoneyImportBatch(Base):
    __tablename__ = "money_import_batches"
    __table_args__ = (
        CheckConstraint("source_type IN ('pasted_text', 'file')", name="ck_money_import_batches_source"),
        CheckConstraint("status IN ('awaiting_review', 'approved', 'cancelled')", name="ck_money_import_batches_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("files.id", ondelete="SET NULL"), nullable=True, index=True)
    import_job_id: Mapped[int | None] = mapped_column(ForeignKey("import_jobs.id", ondelete="SET NULL"), unique=True, nullable=True)
    source_type: Mapped[str] = mapped_column(String(20), default="pasted_text", server_default="pasted_text", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="awaiting_review", server_default="awaiting_review", nullable=False, index=True)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_method: Mapped[str | None] = mapped_column(String(50), nullable=True)
    default_currency: Mapped[str] = mapped_column(String(3), default="INR", server_default="INR", nullable=False)
    warnings: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="money_import_batches")
    drafts: Mapped[list["MoneyTransactionDraft"]] = relationship(back_populates="batch", cascade="all, delete-orphan", passive_deletes=True)
    transactions: Mapped[list["MoneyTransaction"]] = relationship(back_populates="batch")


class MoneyTransactionDraft(Base):
    __tablename__ = "money_transaction_drafts"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_money_drafts_positive_amount"),
        CheckConstraint("transaction_type IN ('expense', 'income')", name="ck_money_drafts_type"),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="ck_money_drafts_confidence"),
        CheckConstraint("category_source IN ('user', 'rule', 'word', 'ai')", name="ck_money_drafts_category_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("money_import_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    transaction_type: Mapped[str] = mapped_column(String(10), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    warnings: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False)
    source_location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    possible_duplicate: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    merchant: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Who proposed the category. Empty means that nothing matched.
    category_source: Mapped[str | None] = mapped_column(String(10), nullable=True)
    duplicate_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("money_transactions.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="money_transaction_drafts")
    batch: Mapped[MoneyImportBatch] = relationship(back_populates="drafts")


class MoneyTransaction(Base):
    __tablename__ = "money_transactions"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_money_transactions_positive_amount"),
        CheckConstraint("transaction_type IN ('expense', 'income')", name="ck_money_transactions_type"),
        CheckConstraint("source IN ('manual', 'pasted_text', 'file')", name="ck_money_transactions_source"),
        CheckConstraint("category_source IN ('user', 'rule', 'word', 'ai')", name="ck_money_transactions_category_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("money_import_batches.id", ondelete="SET NULL"), nullable=True)
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    transaction_type: Mapped[str] = mapped_column(String(10), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), default="INR", server_default="INR", nullable=False)
    source: Mapped[str] = mapped_column(String(20), default="manual", server_default="manual", nullable=False)
    fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    merchant: Mapped[str | None] = mapped_column(String(120), nullable=True)
    category_source: Mapped[str | None] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # Empty until the owner corrects the record.
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="money_transactions")
    batch: Mapped[MoneyImportBatch | None] = relationship(back_populates="transactions")


class MoneyMerchant(Base):
    """What the owner decided about one shop or person: its category, and whether its payments repeat."""

    __tablename__ = "money_merchants"
    __table_args__ = (
        UniqueConstraint("user_id", "key", name="uq_money_merchants_user_key"),
        CheckConstraint("category IS NOT NULL OR repeats IS NOT NULL", name="ck_money_merchants_decision"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str | None] = mapped_column(String(30), nullable=True)
    repeats: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="money_merchants")


class MoneyBudget(Base):
    """A monthly limit. The category "All" covers all spending."""

    __tablename__ = "money_budgets"
    __table_args__ = (
        UniqueConstraint("user_id", "currency", "category", name="uq_money_budgets_user_currency_category"),
        CheckConstraint("amount > 0", name="ck_money_budgets_positive_amount"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="money_budgets")


class SavingsGoal(Base):
    """Something to save for. The owner writes down what is saved; Nexus moves no money."""

    __tablename__ = "savings_goals"
    __table_args__ = (
        CheckConstraint("target_amount > 0", name="ck_savings_goals_target"),
        CheckConstraint("saved_amount >= 0", name="ck_savings_goals_saved"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    target_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    saved_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), server_default="0", nullable=False)
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="savings_goals")


class WorkProject(Base):
    __tablename__ = "work_projects"
    __table_args__ = (
        CheckConstraint(
            "status IN ('planned', 'in_progress', 'blocked', 'completed', 'cancelled')",
            name="ck_work_projects_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="planned", server_default="planned", nullable=False, index=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="work_projects")
    tasks: Mapped[list["WorkTask"]] = relationship(back_populates="project", cascade="all, delete-orphan", passive_deletes=True)
    plan_imports: Mapped[list["WorkPlanImport"]] = relationship(back_populates="project")


class WorkPlanImport(Base):
    __tablename__ = "work_plan_imports"
    __table_args__ = (
        CheckConstraint("status IN ('awaiting_review', 'approved', 'cancelled')", name="ck_work_plan_imports_status"),
        CheckConstraint("estimate_confidence IN ('low', 'medium', 'high')", name="ck_work_plan_imports_confidence"),
        CheckConstraint("source IN ('document', 'ai_goal', 'ai_document', 'ai_steps')", name="ck_work_plan_imports_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("work_projects.id", ondelete="SET NULL"), nullable=True, index=True)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("files.id", ondelete="SET NULL"), nullable=True, index=True)
    import_job_id: Mapped[int | None] = mapped_column(ForeignKey("import_jobs.id", ondelete="SET NULL"), unique=True, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="awaiting_review", server_default="awaiting_review", nullable=False, index=True)
    proposed_project_title: Mapped[str] = mapped_column(String(200), nullable=False)
    extraction_method: Mapped[str | None] = mapped_column(String(50), nullable=True)
    estimated_minutes_low: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_minutes_high: Mapped[int] = mapped_column(Integer, nullable=False)
    estimate_confidence: Mapped[str] = mapped_column(String(10), nullable=False)
    assumptions: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False)
    warnings: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False)
    # Where the plan came from: a document read by rules, or AI from a goal, a document, or one task split into steps.
    source: Mapped[str] = mapped_column(String(20), default="document", server_default="document", nullable=False)
    objective: Mapped[str | None] = mapped_column(Text, nullable=True)
    risks: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False)
    parent_task_id: Mapped[int | None] = mapped_column(
        ForeignKey("work_tasks.id", ondelete="CASCADE", name="fk_work_plan_imports_parent_task"), nullable=True,
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="work_plan_imports")
    project: Mapped[WorkProject | None] = relationship(back_populates="plan_imports")
    drafts: Mapped[list["WorkTaskDraft"]] = relationship(
        back_populates="plan_import", cascade="all, delete-orphan", passive_deletes=True, order_by="(WorkTaskDraft.position, WorkTaskDraft.id)",
    )
    tasks: Mapped[list["WorkTask"]] = relationship(back_populates="source_plan", foreign_keys="WorkTask.source_plan_id")


class WorkTask(Base):
    __tablename__ = "work_tasks"
    __table_args__ = (
        CheckConstraint(
            "status IN ('backlog', 'planned', 'in_progress', 'blocked', 'completed', 'cancelled')",
            name="ck_work_tasks_status",
        ),
        CheckConstraint("priority BETWEEN 1 AND 5", name="ck_work_tasks_priority"),
        CheckConstraint("complexity BETWEEN 1 AND 5", name="ck_work_tasks_complexity"),
        CheckConstraint("estimated_minutes_low > 0", name="ck_work_tasks_estimate_low"),
        CheckConstraint("estimated_minutes_high >= estimated_minutes_low", name="ck_work_tasks_estimate_range"),
        CheckConstraint("actual_minutes IS NULL OR actual_minutes >= 0", name="ck_work_tasks_actual_minutes"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("work_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    parent_task_id: Mapped[int | None] = mapped_column(ForeignKey("work_tasks.id", ondelete="SET NULL"), nullable=True)
    source_plan_id: Mapped[int | None] = mapped_column(ForeignKey("work_plan_imports.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="planned", server_default="planned", nullable=False, index=True)
    priority: Mapped[int] = mapped_column(Integer, default=3, server_default="3", nullable=False)
    complexity: Mapped[int] = mapped_column(Integer, default=3, server_default="3", nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    estimated_minutes_low: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_minutes_high: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dependencies: Mapped[list[int]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False)
    milestone: Mapped[str | None] = mapped_column(String(200), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="work_tasks")
    project: Mapped[WorkProject] = relationship(back_populates="tasks")
    source_plan: Mapped[WorkPlanImport | None] = relationship(back_populates="tasks", foreign_keys=[source_plan_id])
    parent: Mapped["WorkTask | None"] = relationship(remote_side="WorkTask.id", back_populates="subtasks")
    subtasks: Mapped[list["WorkTask"]] = relationship(back_populates="parent")


class WorkTaskDraft(Base):
    __tablename__ = "work_task_drafts"
    __table_args__ = (
        CheckConstraint("priority BETWEEN 1 AND 5", name="ck_work_task_drafts_priority"),
        CheckConstraint("complexity BETWEEN 1 AND 5", name="ck_work_task_drafts_complexity"),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="ck_work_task_drafts_confidence"),
        CheckConstraint("estimated_minutes_low > 0", name="ck_work_task_drafts_estimate_low"),
        CheckConstraint("estimated_minutes_high >= estimated_minutes_low", name="ck_work_task_drafts_estimate_range"),
        CheckConstraint("due_date_source IN ('document', 'schedule')", name="ck_work_task_drafts_due_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    plan_import_id: Mapped[int] = mapped_column(ForeignKey("work_plan_imports.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, default=3, server_default="3", nullable=False)
    complexity: Mapped[int] = mapped_column(Integer, default=3, server_default="3", nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    estimated_minutes_low: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_minutes_high: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    source_location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    warnings: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False)
    # Order in the plan. A draft may depend only on drafts with a lower position, so a plan can never wait on itself.
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    milestone: Mapped[str | None] = mapped_column(String(200), nullable=True)
    depends_on: Mapped[list[int]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False)
    source_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_date_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="work_task_drafts")
    plan_import: Mapped[WorkPlanImport] = relationship(back_populates="drafts")


class IntelligenceRun(Base):
    __tablename__ = "intelligence_runs"
    __table_args__ = (
        CheckConstraint("status IN ('completed', 'failed')", name="ck_intelligence_runs_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    operation: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    tool_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    request_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False)
    result_summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="intelligence_runs")


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="conversations")
    messages: Mapped[list["ConversationMessage"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", passive_deletes=True, order_by="ConversationMessage.id",
    )


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    __table_args__ = (CheckConstraint("role IN ('user', 'assistant')", name="ck_conversation_messages_role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # For an answer: which part of NEXUS answered, the question it understood, and the result that code made.
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class MemoryEntry(Base):
    """Something the owner wants the assistant to keep in mind. The owner sees, changes and deletes every entry."""

    __tablename__ = "memory_entries"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'suggested')", name="ck_memory_entries_status"),
        CheckConstraint("source IN ('user', 'assistant')", name="ck_memory_entries_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    text: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="memory_entries")


class AssistantAction(Base):
    """A change the assistant proposed. Code carries it out only after the owner approves it, and records what happened."""

    __tablename__ = "assistant_actions"
    __table_args__ = (
        CheckConstraint("status IN ('proposed', 'done', 'rejected', 'failed', 'expired')", name="ck_assistant_actions_status"),
        CheckConstraint("access IN ('write', 'delete')", name="ck_assistant_actions_access"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True)
    # Set when an outside app proposed the change through an MCP key. The owner still approves it in NEXUS.
    mcp_key_id: Mapped[int | None] = mapped_column(ForeignKey("mcp_keys.id", ondelete="SET NULL"), nullable=True, index=True)
    tool: Mapped[str] = mapped_column(String(60), nullable=False)
    access: Mapped[str] = mapped_column(String(20), nullable=False)
    # Ids found by code from the owner's records, never from the model, and the values the change starts from.
    arguments: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False)
    before: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False)
    summary: Mapped[str] = mapped_column(String(300), nullable=False)
    changes: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="proposed", server_default="proposed", nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="assistant_actions")


class McpKey(Base):
    """A key an outside app uses to reach NEXUS's tools. Only its hash is kept. It reads, or reads and proposes changes."""

    __tablename__ = "mcp_keys"
    __table_args__ = (
        CheckConstraint("scope IN ('read', 'propose')", name="ck_mcp_keys_scope"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    scope: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="mcp_keys")


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "module IN ('knowledge', 'learn', 'money', 'work', 'system')",
            name="ck_notifications_module",
        ),
        CheckConstraint(
            "severity IN ('info', 'success', 'warning', 'urgent')",
            name="ck_notifications_severity",
        ),
        UniqueConstraint("user_id", "dedupe_key", name="uq_notifications_user_dedupe"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    module: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(20), default="info", server_default="info", nullable=False)
    route: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False, index=True)
    dedupe_key: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="notifications")


class BackgroundJob(Base):
    """Work that outlives a request. A running job is owned until its lease ends."""

    __tablename__ = "background_jobs"
    __table_args__ = (
        CheckConstraint("lane IN ('imports', 'ai')", name="ck_background_jobs_lane"),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_background_jobs_status",
        ),
        Index("ix_background_jobs_claim", "lane", "status", "run_after"),
        Index(
            "uq_background_jobs_active_key", "dedupe_key", unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    lane: Mapped[str] = mapped_column(String(20), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="queued", server_default="queued", nullable=False)
    dedupe_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=2, server_default="2", nullable=False)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    lease_token: Mapped[str | None] = mapped_column(String(32), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="background_jobs")


class AIUsageEvent(Base):
    """One AI request. It never stores prompts, documents or answers."""

    __tablename__ = "ai_usage_events"
    __table_args__ = (
        CheckConstraint("status IN ('succeeded', 'failed')", name="ck_ai_usage_events_status"),
        Index("ix_ai_usage_events_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    feature: Mapped[str] = mapped_column(String(40), nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="ai_usage_events")


class RateLimitCounter(Base):
    """Attempts inside one time window. Identities are stored only as keyed hashes."""

    __tablename__ = "rate_limit_counters"

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
