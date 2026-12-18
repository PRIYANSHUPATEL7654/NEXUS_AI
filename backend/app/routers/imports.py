from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..import_schemas import ExtractedTextResponse, ImportJobCreate, ImportJobResponse
from ..models import ImportJob, MoneyImportBatch, StoredFile, User, WorkPlanImport
from ..security import get_current_active_user
from ..services.import_processing import is_stalled, queue_import, reset_import_job


router = APIRouter(prefix="/imports", tags=["Imports"])


def get_owned_import_job(import_job_id: int, user_id: int, db: Session) -> ImportJob:
    job = db.scalar(
        select(ImportJob).where(
            ImportJob.id == import_job_id,
            ImportJob.user_id == user_id,
        )
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import job not found")
    return job


def release_previous_import(job: ImportJob, db: Session) -> bool:
    """Detach a cancelled review from its job. Return False if records were created."""
    if job.target_module == "knowledge":
        return job.knowledge_document is None
    model = MoneyImportBatch if job.target_module == "money" else WorkPlanImport
    previous = db.scalar(select(model).where(model.import_job_id == job.id))
    if previous is None:
        return True
    if previous.status != "cancelled":
        return False
    previous.import_job_id = None
    return True


def resume_import_job(job: ImportJob, db: Session) -> ImportJob:
    """Continue, restart or refuse an import that already exists for this file and module."""
    if job.status == "awaiting_review":
        return job
    if job.status == "completed" and not release_previous_import(job, db):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This file has already been imported into this module",
        )
    if job.status in {"completed", "failed"} or is_stalled(db, job):
        reset_import_job(job)
        queue_import(db, job)
    return job


@router.post("", response_model=ImportJobResponse, status_code=status.HTTP_202_ACCEPTED)
def create_import_job(
    payload: ImportJobCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    stored_file = db.scalar(
        select(StoredFile).where(
            StoredFile.id == payload.file_id,
            StoredFile.user_id == current_user.id,
        )
    )
    if stored_file is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

    existing = db.scalar(
        select(ImportJob).where(
            ImportJob.file_id == stored_file.id,
            ImportJob.target_module == payload.target_module,
        ).with_for_update()
    )
    if existing is not None:
        return resume_import_job(existing, db)

    job = ImportJob(
        user_id=current_user.id,
        file_id=stored_file.id,
        target_module=payload.target_module,
        status="uploaded",
    )
    stored_file.processing_status = "uploaded"
    stored_file.failure_reason = None
    db.add(job)
    try:
        queue_import(db, job)
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This file is already being imported into this module",
        ) from error

    return job


@router.get("", response_model=list[ImportJobResponse])
def list_import_jobs(
    target_module: Literal["knowledge", "money", "work"] | None = None,
    import_status: Literal[
        "uploaded", "extracting", "parsing", "awaiting_review", "completed", "failed"
    ] | None = Query(default=None, alias="status"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    statement = select(ImportJob).where(ImportJob.user_id == current_user.id)
    if target_module is not None:
        statement = statement.where(ImportJob.target_module == target_module)
    if import_status is not None:
        statement = statement.where(ImportJob.status == import_status)
    statement = statement.order_by(ImportJob.created_at.desc()).offset(skip).limit(limit)
    return list(db.scalars(statement).all())


@router.get("/{import_job_id}", response_model=ImportJobResponse)
def read_import_job(
    import_job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return get_owned_import_job(import_job_id, current_user.id, db)


@router.get("/{import_job_id}/text", response_model=ExtractedTextResponse)
def read_extracted_text(
    import_job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    job = get_owned_import_job(import_job_id, current_user.id, db)
    if job.status not in {"awaiting_review", "completed"} or not job.extracted_text:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Extracted text is not ready",
        )
    return ExtractedTextResponse(
        import_job_id=job.id,
        text=job.extracted_text,
        character_count=len(job.extracted_text),
    )


@router.post("/{import_job_id}/retry", response_model=ImportJobResponse, status_code=status.HTTP_202_ACCEPTED)
def retry_import_job(
    import_job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    job = get_owned_import_job(import_job_id, current_user.id, db)
    if job.status != "failed" and not is_stalled(db, job):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only failed or interrupted import jobs can be retried",
        )
    reset_import_job(job)
    queue_import(db, job)
    return job
