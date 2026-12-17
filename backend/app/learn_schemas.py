from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .schema_validation import reject_null_fields


GoalStatus = Literal["active", "paused", "completed"]
TopicStatus = Literal["not_started", "in_progress", "mastered"]
QuestionKind = Literal["multiple_choice", "true_false", "short_answer", "scenario", "coding"]
Difficulty = Literal["easy", "medium", "hard"]


class LearningGoalCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    target_date: date | None = None
    priority: int = Field(default=3, ge=1, le=5)


class LearningGoalUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    target_date: date | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    status: GoalStatus | None = None

    @model_validator(mode="after")
    def reject_empty_update(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        reject_null_fields(self, "title", "status", "priority")
        return self


class LearningGoalResponse(BaseModel):
    id: int
    user_id: int
    title: str
    description: str | None
    target_date: date | None
    status: GoalStatus
    priority: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LearningTopicCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    source_document_id: int | None = Field(default=None, ge=1)
    parent_topic_id: int | None = Field(default=None, ge=1)
    current_level: int = Field(default=0, ge=0, le=100)
    target_level: int = Field(default=80, ge=1, le=100)


class LearningTopicUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    source_document_id: int | None = Field(default=None, ge=1)
    parent_topic_id: int | None = Field(default=None, ge=1)
    target_level: int | None = Field(default=None, ge=1, le=100)
    status: TopicStatus | None = None

    @model_validator(mode="after")
    def reject_empty_update(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        reject_null_fields(self, "title", "status", "target_level")
        return self


class LearningTopicResponse(BaseModel):
    id: int
    user_id: int
    goal_id: int
    parent_topic_id: int | None
    source_document_id: int | None
    title: str
    description: str | None
    current_level: int
    target_level: int
    status: TopicStatus
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LearningProgressCreate(BaseModel):
    progress_percent: int = Field(ge=0, le=100)
    study_minutes: int = Field(default=0, ge=0, le=1440)
    notes: str | None = Field(default=None, max_length=2000)


class LearningProgressResponse(BaseModel):
    id: int
    user_id: int
    topic_id: int
    progress_percent: int
    study_minutes: int
    notes: str | None
    recorded_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SkillGapResponse(BaseModel):
    topic_id: int
    topic_title: str
    current_level: int
    target_level: int
    gap: int
    recommended_action: str


class QuizGenerateRequest(BaseModel):
    question_count: int = Field(default=5, ge=1, le=10)


class QuizAnswerCreate(BaseModel):
    """An option for most questions, or words for short answers and code."""

    selected_option_index: int | None = Field(default=None, ge=0, le=3)
    answer_text: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def one_answer(self):
        if self.answer_text is not None:
            self.answer_text = self.answer_text.strip() or None
        if (self.selected_option_index is None) == (self.answer_text is None):
            raise ValueError("Give either an option or an answer in words")
        return self


class QuizMark(BaseModel):
    is_correct: bool


class QuizAnswerResponse(BaseModel):
    """What is shown only after an answer was given."""

    attempt_id: int
    question_id: int
    selected_option_index: int | None
    answer_text: str | None
    correct_option_index: int | None
    right_answer: str | None
    # Empty while the learner still has to compare the answers and mark it.
    is_correct: bool | None
    self_marked: bool
    # Only the first answer to a question counts towards the score.
    counts: bool
    explanation: str
    quote: str | None
    document_id: int | None
    page_number: int | None
    section: str | None
    attempted_at: datetime


class QuizQuestionResponse(BaseModel):
    id: int
    topic_id: int
    kind: QuestionKind
    difficulty: Difficulty | None
    question: str
    options: list[str]
    generation_method: str
    created_at: datetime
    last_answer: QuizAnswerResponse | None = None

    model_config = ConfigDict(from_attributes=True)


class PlaceToRead(BaseModel):
    question_id: int
    document_id: int
    quote: str
    page_number: int | None
    section: str | None


class TopicResult(BaseModel):
    topic_id: int
    topic_title: str
    document_id: int | None
    answered: int
    correct: int
    score_percent: float
    recent_percent: float
    standing: Literal["weak", "good", "too_few"]
    next_difficulty: Difficulty
    to_read: list[PlaceToRead]


class WeekOfLearning(BaseModel):
    week: date
    answered: int
    correct: int
    study_minutes: int


class GoalResults(BaseModel):
    topics: list[TopicResult]
    weeks: list[WeekOfLearning]


class QuizScoreResponse(BaseModel):
    topic_id: int
    attempts: int
    correct_answers: int
    score_percent: float


class QuizReadyDocumentResponse(BaseModel):
    document_id: int
    title: str
    character_count: int
    sentence_count: int
    keyword_count: int
    quiz_ready: bool
    reason: str


class TopicQuizReadinessResponse(QuizReadyDocumentResponse):
    topic_id: int
    topic_title: str
