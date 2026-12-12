from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models import BackgroundJob, ImportJob, StoredFile
from . import jobs
from .document_extraction import DocumentExtractionError, extract_document
from .file_storage import resolve_storage_path


ACTIVE_STATUSES = ("uploaded", "extracting", "parsing")
INTERRUPTED_MESSAGE = "The server restarted while this import was running. Start the import again."


def import_key(import_job_id: int) -> str:
    return f"import:{import_job_id}"


def is_stalled(db: Session, job: ImportJob) -> bool:
    """An import that is still in progress but that no worker will continue."""
    return job.status in ACTIVE_STATUSES and jobs.find_active(db, import_key(job.id)) is None


def queue_import(db: Session, job: ImportJob) -> None:
    """Save the import together with its queued work, then start it."""
    db.flush()
    jobs.enqueue(db, job.user_id, "import", {"import_job_id": job.id}, import_key(job.id))
    db.commit()
    db.refresh(job)
    jobs.wake("imports")


def reset_import_job(job: ImportJob) -> None:
    """Return a job to its starting state so extraction can run again."""
    job.status = "uploaded"
    job.failure_reason = None
    job.started_at = None
    job.completed_at = None
    job.file.processing_status = "uploaded"
    job.file.failure_reason = None


def _mark_failed(db: Session, job: ImportJob, reason: str) -> None:
    job.status = "failed"
    job.failure_reason = reason[:2000]
    job.completed_at = datetime.now(timezone.utc)
    stored_file = db.get(StoredFile, job.file_id)
    if stored_file is not None:
        stored_file.processing_status = "failed"
        stored_file.failure_reason = job.failure_reason


def fail_interrupted_imports(db: Session) -> int:
    """Release imports left behind by versions that had no job queue."""
    active = db.scalars(select(ImportJob).where(ImportJob.status.in_(ACTIVE_STATUSES))).all()
    stalled = [job for job in active if is_stalled(db, job)]
    for job in stalled:
        _mark_failed(db, job, INTERRUPTED_MESSAGE)
    db.commit()
    return len(stalled)


def _set_status(
    db: Session,
    job: ImportJob,
    stored_file: StoredFile,
    new_status: str,
) -> None:
    job.status = new_status
    stored_file.processing_status = new_status
    db.commit()


def process_import_job(import_job_id: int) -> None:
    """Run extraction after the API response using a fresh DB session."""
    db = SessionLocal()

    try:
        job = db.get(ImportJob, import_job_id)
        if job is None:
            return

        stored_file = db.get(StoredFile, job.file_id)
        if stored_file is None:
            raise DocumentExtractionError("The source file record no longer exists")

        now = datetime.now(timezone.utc)
        job.started_at = now
        job.completed_at = None
        job.failure_reason = None
        job.warnings = []
        _set_status(db, job, stored_file, "extracting")

        file_path = resolve_storage_path(stored_file.storage_path)
        if not file_path.is_file():
            raise DocumentExtractionError("The stored file content is missing")

        result = extract_document(file_path, stored_file.extension)

        _set_status(db, job, stored_file, "parsing")
        job.extracted_text = result.text
        job.extraction_method = result.extraction_method
        job.extracted_item_count = result.item_count
        job.page_count = result.page_count
        job.warnings = result.warnings
        job.completed_at = datetime.now(timezone.utc)
        _set_status(db, job, stored_file, "awaiting_review")
    except Exception as error:
        db.rollback()
        job = db.get(ImportJob, import_job_id)
        if job is not None:
            _mark_failed(db, job, str(error))
            db.commit()
    finally:
        db.close()


def _run_import(job: BackgroundJob) -> None:
    process_import_job(int(job.payload["import_job_id"]))


def _import_failed(db: Session, job: BackgroundJob, message: str) -> None:
    import_job = db.get(ImportJob, int(job.payload["import_job_id"]))
    if import_job is not None and import_job.status in ACTIVE_STATUSES:
        _mark_failed(db, import_job, message)


jobs.HANDLERS["import"] = jobs.JobHandler("imports", _run_import, _import_failed)
