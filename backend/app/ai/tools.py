"""The registry of what the assistant may do, and nothing else.

Every tool has an input schema, a module and an access level. Read tools run when asked and are logged. A tool that writes
never runs from a model reply: it becomes a proposal that says what will change, and code carries it out only after the
owner approves, through the same code that the screens use. Deleting asks the owner to type the record's title.
There is no tool for money movement, messages, SQL, files or shell commands, and the model never supplies a record id:
code finds records by name among the owner's own.
"""

import calendar
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..learn_schemas import LearningGoalCreate
from ..models import AssistantAction, IntelligenceRun, LearningGoal, User, WorkProject, WorkTask
from ..services import intelligence
from ..services.written_dates import MONTHS, read_date
from ..work_schemas import WorkProjectCreate, WorkTaskCreate, WorkTaskUpdate


Access = Literal["read", "write", "delete"]
PROPOSAL_HOURS = 24
STATUSES = ("backlog", "planned", "in_progress", "blocked", "completed", "cancelled")
PRIORITIES = {"low": 2, "medium": 3, "high": 4, "urgent": 5}
DEFAULT_MINUTES = 60


class ToolError(Exception):
    """A request that cannot be carried out, with a message for the owner."""


@dataclass(frozen=True)
class Tool:
    name: str
    module: str
    access: Access
    description: str
    schema: type[BaseModel]
    run: Callable[[Session, User, Any], dict[str, Any]]


class Limit(BaseModel):
    limit: int = Field(default=10, ge=1, le=50)


class Search(BaseModel):
    query: str = Field(min_length=2, max_length=200)
    limit: int = Field(default=10, ge=1, le=50)


class Month(BaseModel):
    year: int | None = Field(default=None, ge=2000, le=2100)
    month: int | None = Field(default=None, ge=1, le=12)


class ProjectName(BaseModel):
    project: str = Field(min_length=2, max_length=200)


class NewProject(BaseModel):
    title: str = Field(min_length=2, max_length=200)


class NewTask(BaseModel):
    project: str = Field(min_length=2, max_length=200)
    title: str = Field(min_length=2, max_length=300)
    due_date: date | None = None
    priority: int = Field(default=3, ge=1, le=5)


class TaskChange(BaseModel):
    task: str = Field(min_length=2, max_length=300)
    status: Literal[STATUSES] | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    due_date: date | None = None


class TaskName(BaseModel):
    task: str = Field(min_length=2, max_length=300)


class NewGoal(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    target_date: date | None = None


def _project(db: Session, user: User, name: str) -> WorkProject:
    return _one(db.scalars(select(WorkProject).where(WorkProject.user_id == user.id)), name, "project")


def _task(db: Session, user: User, name: str) -> WorkTask:
    return _one(db.scalars(select(WorkTask).where(WorkTask.user_id == user.id)), name, "task")


def _one(rows, name: str, kind: str):
    """The owner's record with this name: the exact title, or else the only title that contains it or is contained in it."""
    wanted = " ".join(name.lower().split())
    rows = list(rows)
    exact = [row for row in rows if " ".join(row.title.lower().split()) == wanted]
    if len(exact) == 1:
        return exact[0]
    near = exact or [row for row in rows if len(wanted) >= 3 and (wanted in row.title.lower() or row.title.lower() in wanted)]
    if len(near) == 1:
        return near[0]
    if not near:
        raise ToolError(f"I could not find a {kind} called “{name}”.")
    raise ToolError(f"Several {kind}s match “{name}”: " + ", ".join(f"“{row.title}”" for row in near[:5]) + ". Please name one exactly.")


def _read(tool_name: str):
    def run(db: Session, user: User, values: BaseModel) -> dict[str, Any]:
        return intelligence.run_tool(db, user, tool_name, values.model_dump(exclude_none=True))
    return run


def _project_progress(db: Session, user: User, values: ProjectName) -> dict[str, Any]:
    return intelligence.project_progress(db, user.id, _project(db, user, values.project).id)


REGISTRY: dict[str, Tool] = {tool.name: tool for tool in (
    Tool("search_documents", "knowledge", "read", "Find the owner's documents that contain these words.", Search, _read("search_user_documents")),
    Tool("learning_progress", "learn", "read", "Goals, topics, levels and skill gaps.", Limit, _read("get_learning_progress")),
    Tool("revision_queue", "learn", "read", "Topics with the largest gap to their target level.", Limit, _read("get_revision_queue")),
    Tool("money_summary", "money", "read", "Income, spending and net for one month, calculated by code.", Month, _read("get_money_summary")),
    Tool("pending_tasks", "work", "read", "Open tasks ordered by due date.", Limit, _read("get_pending_tasks")),
    Tool("project_progress", "work", "read", "Progress and remaining estimate of one project, found by name.", ProjectName, _project_progress),
    Tool("create_project", "work", "write", "Create a Work project.", NewProject, lambda db, user, values: _create_project(db, user, values)),
    Tool("create_task", "work", "write", "Create a task in a project, found by name.", NewTask, lambda db, user, values: _create_task(db, user, values)),
    Tool("update_task", "work", "write", "Change a task's status, priority or due date.", TaskChange, lambda db, user, values: _update_task(db, user, values)),
    Tool("complete_task", "work", "write", "Mark a task as completed.", TaskName, lambda db, user, values: _update_task(db, user, TaskChange(task=values.task, status="completed"))),
    Tool("delete_task", "work", "delete", "Delete a task. The owner must type its title to confirm.", TaskName, lambda db, user, values: _delete_task(db, user, values)),
    Tool("create_learning_goal", "learn", "write", "Create a learning goal.", NewGoal, lambda db, user, values: _create_goal(db, user, values)),
)}
WRITE_TOOLS = tuple(name for name, tool in REGISTRY.items() if tool.access != "read")


def describe() -> list[dict[str, Any]]:
    return [{
        "name": tool.name, "module": tool.module, "access": tool.access, "description": tool.description,
        "input_schema": tool.schema.model_json_schema(),
    } for tool in REGISTRY.values()]


def log(db: Session, user_id: int, operation: str, tool: str, ok: bool, request: dict[str, Any], result: dict[str, Any]) -> None:
    db.add(IntelligenceRun(
        user_id=user_id, operation=operation, tool_name=tool, status="completed" if ok else "failed",
        request_payload=jsonable_encoder(request), result_summary=jsonable_encoder(result),
    ))


def run_read(db: Session, user: User, name: str, values: dict[str, Any], operation: str = "tool", extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run a read tool for its owner and log it. Write tools are refused here: they must go through a proposal.

    operation and extra say who asked, for example an MCP key, so the log shows it.
    """
    extra = extra or {}
    tool = REGISTRY.get(name)
    if tool is None or tool.access != "read":
        # Logged too: running a tool that writes without a proposal is an attempt to skip approval.
        log(db, user.id, operation, name[:80], False, {"keys": sorted(values), **extra}, {"error": "not a read tool"})
        db.commit()
        raise ToolError("Unknown tool, or one that changes records and needs a proposal.")
    try:
        result = tool.run(db, user, tool.schema.model_validate(values))
    except (ValidationError, ToolError, LookupError, ValueError) as error:
        log(db, user.id, operation, name, False, {"keys": sorted(values), **extra}, {"error": str(error)[:300]})
        db.commit()
        raise ToolError(str(error) if isinstance(error, ToolError) else "The tool's input is not valid.") from error
    log(db, user.id, operation, name, True, {"keys": sorted(values), **extra}, {"result_keys": sorted(result)})
    db.commit()
    return result


# Reading a date from the person's words. The model never sets a date.
_WEEKDAYS = {name.lower(): number for number, name in enumerate(calendar.day_name)}
_IN_DAYS = re.compile(r"\bin\s+(\d{1,2})\s+days?\b", re.IGNORECASE)
_DAY_MONTH = (
    re.compile(r"\b(?P<day>\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<month>[a-z]+)\b"),
    re.compile(r"\b(?P<month>[a-z]+)\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?\b"),
)


def date_in(text: str, today: date) -> date | None:
    """A date written in the message: a full date, today, tomorrow, a weekday, "in 3 days", or a day and month (the next one)."""
    lowered = text.lower()
    full = read_date(text)
    if full:
        return full
    if re.search(r"\bday after tomorrow\b|परसों", lowered):
        return today + timedelta(days=2)
    if re.search(r"\btomorrow\b|(?<!\w)कल(?!\w)", lowered):
        return today + timedelta(days=1)
    if re.search(r"\btoday\b|(?<!\w)आज(?!\w)", lowered):
        return today
    if found := _IN_DAYS.search(lowered):
        return today + timedelta(days=int(found[1]))
    # "Friday", "on Friday" and "next Friday" all give the coming Friday. The proposal shows the date before anything changes.
    for name, number in _WEEKDAYS.items():
        if re.search(rf"\b{name}\b", lowered):
            return today + timedelta(days=(number - today.weekday()) % 7 or 7)
    for found in (match for pattern in _DAY_MONTH for match in pattern.finditer(lowered)):
        day, month = found["day"], found["month"]
        if month in MONTHS:
            for year in (today.year, today.year + 1):
                try:
                    candidate = date(year, MONTHS[month], int(day))
                except ValueError:
                    break
                if candidate >= today:
                    return candidate
    return None


class Proposal(BaseModel):
    tool: str
    access: Access
    arguments: dict[str, Any]
    before: dict[str, Any] = {}
    summary: str
    changes: list[str]


def _when(value: date | None) -> str:
    return value.strftime("%a %d %b %Y") if value else "none"


def propose(db: Session, user: User, name: str, values: dict[str, Any]) -> Proposal:
    """Check a write request against the owner's records and say exactly what would change. Nothing is changed here."""
    tool = REGISTRY.get(name)
    if tool is None or tool.access == "read":
        raise ToolError("That is not something NEXUS can change.")
    try:
        checked = tool.schema.model_validate(values)
    except ValidationError as error:
        raise ToolError("Something needed for this change is missing or not valid.") from error
    if isinstance(checked, NewProject):
        return Proposal(tool=name, access=tool.access, arguments={"title": checked.title},
                        summary=f"Create the project “{checked.title}”", changes=["A new Work project"])
    if isinstance(checked, NewTask):
        project = _project(db, user, checked.project)
        return Proposal(tool=name, access=tool.access, arguments={
            "project_id": project.id, "title": checked.title, "due_date": checked.due_date, "priority": checked.priority,
        }, summary=f"Create the task “{checked.title}” in “{project.title}”", changes=[
            f"Due: {_when(checked.due_date)}", f"Priority: {checked.priority} of 5",
            f"Estimate: {DEFAULT_MINUTES} min, which you can change on the Work page",
        ])
    if isinstance(checked, NewGoal):
        return Proposal(tool=name, access=tool.access, arguments={"title": checked.title, "target_date": checked.target_date},
                        summary=f"Create the learning goal “{checked.title}”", changes=[f"Target date: {_when(checked.target_date)}"])
    task = _task(db, user, checked.task)
    before = {"title": task.title, "status": task.status, "priority": task.priority, "due_date": task.due_date}
    if name == "delete_task":
        return Proposal(tool=name, access=tool.access, arguments={"task_id": task.id}, before=before,
                        summary=f"Delete the task “{task.title}”", changes=["The task and its time records are removed. This cannot be undone."])
    if name == "complete_task":
        checked = TaskChange(task=checked.task, status="completed")
    changes, new = [], {}
    if checked.status and checked.status != task.status:
        changes.append(f"Status: {task.status.replace('_', ' ')} → {checked.status.replace('_', ' ')}")
        new["status"] = checked.status
    if checked.priority and checked.priority != task.priority:
        changes.append(f"Priority: {task.priority} → {checked.priority} of 5")
        new["priority"] = checked.priority
    if checked.due_date and checked.due_date != task.due_date:
        changes.append(f"Due: {_when(task.due_date)} → {_when(checked.due_date)}")
        new["due_date"] = checked.due_date
    if not changes:
        raise ToolError(f"“{task.title}” already looks like that, so there is nothing to change.")
    return Proposal(tool=name, access=tool.access, arguments={"task_id": task.id, **new}, before=before,
                    summary=f"Change the task “{task.title}”", changes=changes)


def save_proposal(db: Session, user_id: int, conversation_id: int | None, proposal: Proposal, mcp_key_id: int | None = None) -> AssistantAction:
    action = AssistantAction(
        user_id=user_id, conversation_id=conversation_id, mcp_key_id=mcp_key_id, tool=proposal.tool, access=proposal.access,
        arguments=jsonable_encoder(proposal.arguments), before=jsonable_encoder(proposal.before),
        summary=proposal.summary[:300], changes=proposal.changes,
    )
    db.add(action)
    db.flush()
    return action


def _call(function, *arguments) -> Any:
    try:
        return function(*arguments)
    except HTTPException as error:
        raise ToolError(str(error.detail)) from error


def _create_project(db: Session, user: User, values: dict[str, Any]) -> dict[str, Any]:
    from ..routers.work import create_project
    project = _call(create_project, WorkProjectCreate(title=values["title"]), db, user)
    return {"project_id": project.id, "title": project.title}


def _create_task(db: Session, user: User, values: dict[str, Any]) -> dict[str, Any]:
    from ..routers.work import create_task
    payload = WorkTaskCreate(
        title=values["title"], due_date=values.get("due_date"), priority=values.get("priority", 3),
        estimated_minutes_low=DEFAULT_MINUTES, estimated_minutes_high=DEFAULT_MINUTES,
    )
    task = _call(create_task, values["project_id"], payload, db, user)
    return {"task_id": task.id, "title": task.title}


def _update_task(db: Session, user: User, values: dict[str, Any]) -> dict[str, Any]:
    from ..routers.work import update_task
    changes = {key: values[key] for key in ("status", "priority", "due_date") if key in values}
    task = _call(update_task, values["task_id"], WorkTaskUpdate(**changes), db, user)
    return {"task_id": task.id, "title": task.title, "status": task.status}


def _delete_task(db: Session, user: User, values: dict[str, Any]) -> dict[str, Any]:
    from ..routers.work import delete_task
    _call(delete_task, values["task_id"], db, user)
    return {"deleted_task_id": values["task_id"]}


def _create_goal(db: Session, user: User, values: dict[str, Any]) -> dict[str, Any]:
    goal = LearningGoal(user_id=user.id, **LearningGoalCreate(title=values["title"], target_date=values.get("target_date")).model_dump())
    db.add(goal)
    db.commit()
    return {"goal_id": goal.id, "title": goal.title}


_EXECUTE = {
    "create_project": _create_project, "create_task": _create_task, "update_task": _update_task,
    "complete_task": _update_task, "delete_task": _delete_task, "create_learning_goal": _create_goal,
}


def _changed_since(db: Session, user: User, action: AssistantAction) -> bool:
    if "task_id" not in action.arguments:
        return False
    task = db.scalar(select(WorkTask).where(WorkTask.id == action.arguments["task_id"], WorkTask.user_id == user.id))
    if task is None:
        return True
    now = jsonable_encoder({"title": task.title, "status": task.status, "priority": task.priority, "due_date": task.due_date})
    return now != action.before


def approve(db: Session, user: User, action: AssistantAction, confirm: str | None) -> AssistantAction:
    """Carry out one proposal of this owner, after checking that it is still fresh and the record has not changed."""
    if action.status != "proposed":
        raise ToolError("This proposal was already decided.")
    if action.created_at < datetime.now(timezone.utc) - timedelta(hours=PROPOSAL_HOURS):
        action.status, action.decided_at = "expired", datetime.now(timezone.utc)
        db.commit()
        raise ToolError(f"Proposals expire after {PROPOSAL_HOURS} hours. Ask again.")
    if action.access == "delete" and " ".join((confirm or "").lower().split()) != " ".join(str(action.before.get("title", "")).lower().split()):
        raise ToolError("To delete, type the task's title exactly.")
    if _changed_since(db, user, action):
        action.status, action.decided_at, action.result = "failed", datetime.now(timezone.utc), {"error": "The task changed or was removed after this was proposed."}
        log(db, user.id, "action", action.tool, False, {"action_id": action.id}, action.result)
        db.commit()
        raise ToolError("The task changed or was removed after this was proposed, so nothing was done. Ask again.")
    action_id, tool, arguments = action.id, action.tool, dict(action.arguments)
    try:
        result = _EXECUTE[tool](db, user, arguments)
    except (ToolError, ValidationError) as error:
        db.rollback()
        action = db.get(AssistantAction, action_id)
        action.status, action.decided_at, action.result = "failed", datetime.now(timezone.utc), {"error": str(error)[:300]}
        log(db, user.id, "action", tool, False, {"action_id": action_id}, action.result)
        db.commit()
        raise ToolError(f"Nothing was changed: {error}") from error
    action = db.get(AssistantAction, action_id)
    action.status, action.decided_at, action.result = "done", datetime.now(timezone.utc), jsonable_encoder(result)
    log(db, user.id, "action", tool, True, {"action_id": action_id}, action.result)
    db.commit()
    return action


def reject(db: Session, user: User, action: AssistantAction) -> AssistantAction:
    if action.status != "proposed":
        raise ToolError("This proposal was already decided.")
    action.status, action.decided_at = "rejected", datetime.now(timezone.utc)
    log(db, user.id, "action", action.tool, True, {"action_id": action.id}, {"rejected": True})
    db.commit()
    return action

