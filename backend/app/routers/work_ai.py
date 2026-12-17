"""Today's plan, risks, blockers and the week from code, and AI requests that only ever produce drafts."""

import hashlib

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai import gateway, work_plans  # noqa: F401  Registers the AI job handlers.
from ..database import get_db
from ..models import ImportJob, KnowledgeDocument, User, WorkProject, WorkTask
from ..security import get_current_active_user
from ..services.user_time import user_today
from ..services.work_insights import Workload, progress
from ..work_schemas import WorkInsights, WorkPlanRequest, WorkQuestionRequest
from .ai import AIJobResponse
from .work import owned_project, owned_task


router = APIRouter(tags=["Work"])


@router.get("/work/insights", response_model=WorkInsights)
def work_insights(
    minutes_per_day: int = Query(default=240, ge=15, le=960),
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    tasks = list(db.scalars(select(WorkTask).where(WorkTask.user_id == current_user.id).order_by(WorkTask.id)))
    work = Workload(tasks, user_today(current_user), minutes_per_day)
    chosen, used = work.today_plan()
    projects = list(db.scalars(select(WorkProject).where(WorkProject.user_id == current_user.id).order_by(WorkProject.id)))
    return {
        "minutes_per_day": minutes_per_day, "today_minutes": used,
        "today": [{
            "task_id": item.task.id, "title": item.task.title, "project_id": item.task.project_id, "due_date": item.task.due_date,
            "minutes": item.minutes, "reasons": item.reasons,
        } for item in chosen],
        "risks": work.risks(), "blockers": work.blockers(), "week": work.week(), "load": work.load(), "delay_factor": work.factor,
        "projects": [
            {"project_id": project.id, "title": project.title, **progress([task for task in tasks if task.project_id == project.id])}
            for project in projects if project.status != "cancelled"
        ],
    }


@router.post("/ai/work/plan", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def plan_work(payload: WorkPlanRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """Ask local AI for a draft plan from a goal or a document. Nothing is saved as a task until the owner approves."""
    if payload.project_id is not None:
        owned_project(payload.project_id, current_user.id, db)
    if payload.document_id is not None and db.scalar(select(KnowledgeDocument.id).where(
        KnowledgeDocument.id == payload.document_id, KnowledgeDocument.user_id == current_user.id,
    )) is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if payload.import_job_id is not None:
        job = db.scalar(select(ImportJob).where(ImportJob.id == payload.import_job_id, ImportJob.user_id == current_user.id))
        if job is None:
            raise HTTPException(status_code=404, detail="Import job not found")
        if job.target_module != "work" or not job.extracted_text:
            raise HTTPException(status_code=409, detail="This import has no Work text to plan from")
    source = payload.objective or f"{payload.document_id}:{payload.import_job_id}"
    digest = hashlib.sha256(f"{source}|{payload.project_id}|{payload.target_date}|{payload.minutes_per_day}".encode()).hexdigest()[:16]
    return gateway.submit(
        db, current_user, "work_plan", payload.model_dump(mode="json") | {"today": user_today(current_user).isoformat()},
        f"work_plan:{current_user.id}:{digest}",
    )


@router.post("/ai/work/tasks/{task_id}/steps", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def split_task(task_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """Ask local AI to split one open task into steps, as a draft that becomes subtasks only after approval."""
    task = owned_task(task_id, current_user.id, db)
    if task.status in {"completed", "cancelled"}:
        raise HTTPException(status_code=409, detail="Only open tasks can be split")
    return gateway.submit(db, current_user, "work_steps", {"task_id": task.id}, f"work_steps:{current_user.id}:{task.id}")


@router.post("/ai/work/ask", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def ask_about_work(payload: WorkQuestionRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    digest = hashlib.sha256(payload.question.encode()).hexdigest()[:16]
    return gateway.submit(
        db, current_user, "work_question", payload.model_dump() | {"today": user_today(current_user).isoformat()},
        f"work_question:{current_user.id}:{payload.minutes_per_day}:{digest}",
    )
