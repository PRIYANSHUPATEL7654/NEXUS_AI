from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .schema_validation import reject_null_fields


ProjectStatus = Literal["planned", "in_progress", "blocked", "completed", "cancelled"]
TaskStatus = Literal["backlog", "planned", "in_progress", "blocked", "completed", "cancelled"]


class WorkProjectCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    client_name: str | None = Field(default=None, max_length=200)
    status: ProjectStatus = "planned"
    due_date: date | None = None


class WorkProjectUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    client_name: str | None = Field(default=None, max_length=200)
    status: ProjectStatus | None = None
    due_date: date | None = None

    @model_validator(mode="after")
    def reject_empty(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one project field")
        reject_null_fields(self, "title", "status")
        return self


class WorkProjectResponse(BaseModel):
    id: int
    user_id: int
    title: str
    description: str | None
    client_name: str | None
    status: ProjectStatus
    due_date: date | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WorkTaskCreate(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    parent_task_id: int | None = None
    status: TaskStatus = "planned"
    priority: int = Field(default=3, ge=1, le=5)
    complexity: int = Field(default=3, ge=1, le=5)
    due_date: date | None = None
    estimated_minutes_low: int = Field(gt=0, le=100_000)
    estimated_minutes_high: int = Field(gt=0, le=100_000)
    dependencies: list[int] = Field(default_factory=list, max_length=50)
    milestone: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def validate_range(self):
        if self.estimated_minutes_high < self.estimated_minutes_low:
            raise ValueError("estimated_minutes_high must be at least estimated_minutes_low")
        return self


class WorkTaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    status: TaskStatus | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    complexity: int | None = Field(default=None, ge=1, le=5)
    due_date: date | None = None
    estimated_minutes_low: int | None = Field(default=None, gt=0, le=100_000)
    estimated_minutes_high: int | None = Field(default=None, gt=0, le=100_000)
    actual_minutes: int | None = Field(default=None, ge=0, le=100_000)
    dependencies: list[int] | None = Field(default=None, max_length=50)
    milestone: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def reject_empty(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one task field")
        reject_null_fields(
            self, "title", "status", "priority", "complexity",
            "estimated_minutes_low", "estimated_minutes_high", "dependencies",
        )
        if self.estimated_minutes_low is not None and self.estimated_minutes_high is not None:
            if self.estimated_minutes_high < self.estimated_minutes_low:
                raise ValueError("estimated_minutes_high must be at least estimated_minutes_low")
        return self


class WorkTaskResponse(BaseModel):
    id: int
    user_id: int
    project_id: int
    parent_task_id: int | None
    source_plan_id: int | None
    title: str
    description: str | None
    status: TaskStatus
    priority: int
    complexity: int
    due_date: date | None
    estimated_minutes_low: int
    estimated_minutes_high: int
    actual_minutes: int | None
    dependencies: list[int]
    milestone: str | None = None
    notes: str | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WorkTaskDraftResponse(BaseModel):
    id: int
    user_id: int
    plan_import_id: int
    title: str
    description: str | None
    priority: int
    complexity: int
    due_date: date | None
    estimated_minutes_low: int
    estimated_minutes_high: int
    confidence: Decimal
    source_location: str | None
    warnings: list[str]
    position: int = 0
    milestone: str | None = None
    depends_on: list[int] = []
    source_quote: str | None = None
    due_date_source: Literal["document", "schedule"] | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WorkTaskDraftUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    priority: int | None = Field(default=None, ge=1, le=5)
    complexity: int | None = Field(default=None, ge=1, le=5)
    due_date: date | None = None
    estimated_minutes_low: int | None = Field(default=None, gt=0, le=100_000)
    estimated_minutes_high: int | None = Field(default=None, gt=0, le=100_000)
    milestone: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def reject_empty(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one draft field")
        reject_null_fields(
            self, "title", "priority", "complexity",
            "estimated_minutes_low", "estimated_minutes_high",
        )
        return self


class WorkPlanImportCreate(BaseModel):
    project_id: int | None = None
    fallback_project_title: str = Field(default="Imported work plan", min_length=2, max_length=200)


class WorkPlanImportResponse(BaseModel):
    id: int
    user_id: int
    project_id: int | None
    file_id: int | None
    import_job_id: int | None
    status: Literal["awaiting_review", "approved", "cancelled"]
    proposed_project_title: str
    extraction_method: str | None
    estimated_minutes_low: int
    estimated_minutes_high: int
    estimate_confidence: Literal["low", "medium", "high"]
    assumptions: list[str]
    warnings: list[str]
    source: Literal["document", "ai_goal", "ai_document", "ai_steps"] = "document"
    objective: str | None = None
    risks: list[str] = []
    parent_task_id: int | None = None
    approved_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WorkPlanImportDetail(WorkPlanImportResponse):
    drafts: list[WorkTaskDraftResponse]


class WorkPlanApprove(BaseModel):
    create_project_if_missing: bool = True


class WorkPlanApprovalResponse(BaseModel):
    plan_import_id: int
    status: Literal["approved"]
    project_id: int
    tasks_created: int
    estimated_minutes_low: int
    estimated_minutes_high: int


class WorkProjectEstimateResponse(BaseModel):
    project_id: int
    pending_task_count: int
    estimated_minutes_low: int
    estimated_minutes_high: int
    completed_actual_minutes: int
    assumptions: list[str]


class WorkDashboardResponse(BaseModel):
    total_projects: int
    active_projects: int
    pending_tasks: int
    blocked_tasks: int
    completed_tasks: int
    overdue_tasks: int
    estimated_remaining_minutes_low: int
    estimated_remaining_minutes_high: int


MinutesPerDay = Field(default=240, ge=15, le=960, description="Minutes of work a day, Monday to Friday")


class WorkPlanRequest(BaseModel):
    objective: str | None = Field(default=None, min_length=10, max_length=2000)
    document_id: int | None = None
    import_job_id: int | None = None
    project_id: int | None = None
    target_date: date | None = None
    minutes_per_day: int = MinutesPerDay

    @model_validator(mode="after")
    def one_source(self):
        given = [value for value in (self.objective and self.objective.strip(), self.document_id, self.import_job_id) if value]
        if len(given) != 1:
            raise ValueError("Give either a goal or one document")
        return self


class WorkQuestionRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    minutes_per_day: int = MinutesPerDay

    @model_validator(mode="after")
    def words(self):
        if not self.question.strip():
            raise ValueError("Ask a question")
        return self


class RankedTask(BaseModel):
    task_id: int
    title: str
    project_id: int
    due_date: date | None
    minutes: int
    reasons: list[str]


class WorkRisk(BaseModel):
    task_id: int
    title: str
    due_date: date | None
    kind: Literal["overdue", "too_little_time", "waits_for_later_task", "blocked"]
    reason: str


class WorkBlocker(BaseModel):
    task_id: int
    title: str
    status: str
    waiting: list[str]
    reason: str


class WorkWeek(BaseModel):
    first_day: date
    last_day: date
    completed: int
    completed_titles: list[str]
    recorded_minutes: int
    estimated_minutes_of_timed: int
    overdue: int
    due_next_7_days: int
    minutes_due_next_7_days: int
    in_progress: int


class WorkLoad(BaseModel):
    remaining_minutes: int
    due_this_week_minutes: int
    capacity_this_week_minutes: int
    open_tasks: int
    without_due_date: int


class ProjectProgress(BaseModel):
    project_id: int
    title: str
    tasks: int
    completed: int
    percent: int


class WorkInsights(BaseModel):
    minutes_per_day: int
    today: list[RankedTask]
    today_minutes: int
    risks: list[WorkRisk]
    blockers: list[WorkBlocker]
    week: WorkWeek
    load: WorkLoad
    delay_factor: float | None
    projects: list[ProjectProgress]
