"""A small PostgreSQL job queue that runs inside the API process.

Each lane has one worker thread, so one import and one AI request run at a time.
A worker holds a job through a lease that it keeps renewing. If the process dies
the lease ends and the job is picked up again. Workers sleep until a job is
added or due, because steady polling would keep a free database awake.
"""

import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models import BackgroundJob


logger = logging.getLogger(__name__)

LANES = ("imports", "ai")
ACTIVE = ("queued", "running")
LEASE = timedelta(minutes=3)
HEARTBEAT_SECONDS = 60
RETRY_DELAY = timedelta(seconds=30)
KEEP_FINISHED = timedelta(days=7)
DATABASE_RETRY_SECONDS = 60
INTERRUPTED_MESSAGE = "This stopped more than once while it was running. Start it again."


class JobError(RuntimeError):
    """A failure with a message for the user that trying again would not fix."""


class JobStopped(JobError):
    """The job was cancelled or given to another worker while it ran."""


@dataclass(frozen=True)
class JobHandler:
    lane: str
    run: Callable[[BackgroundJob], dict[str, Any] | None]
    on_failure: Callable[[Session, BackgroundJob, str], None] | None = None


HANDLERS: dict[str, JobHandler] = {}
_wake = {lane: threading.Event() for lane in LANES}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def find_active(db: Session, dedupe_key: str) -> BackgroundJob | None:
    return db.scalar(select(BackgroundJob).where(
        BackgroundJob.dedupe_key == dedupe_key, BackgroundJob.status.in_(ACTIVE),
    ))


def enqueue(
    db: Session, user_id: int, kind: str, payload: dict[str, Any],
    dedupe_key: str | None = None, max_attempts: int = 2,
) -> BackgroundJob:
    """Add a job to the caller's transaction, or return the one already active.

    Call wake() after committing.
    """
    job = BackgroundJob(
        user_id=user_id, lane=HANDLERS[kind].lane, kind=kind, payload=payload,
        dedupe_key=dedupe_key, max_attempts=max_attempts,
    )
    try:
        with db.begin_nested():
            db.add(job)
    except IntegrityError:
        existing = find_active(db, dedupe_key) if dedupe_key else None
        if existing is None:
            raise
        return existing
    return job


def wake(lane: str) -> None:
    _wake[lane].set()


def cancel(
    db: Session, user_id: int, job_id: int | None = None, lane: str | None = None, running: bool = False,
) -> int:
    """Cancel waiting jobs. With running, also stop started ones, whose result is then ignored."""
    conditions = [BackgroundJob.user_id == user_id, BackgroundJob.status.in_(ACTIVE if running else ("queued",))]
    if job_id is not None:
        conditions.append(BackgroundJob.id == job_id)
    if lane is not None:
        conditions.append(BackgroundJob.lane == lane)
    result = db.execute(update(BackgroundJob).where(*conditions).values(
        status="cancelled", finished_at=_now(), payload={}, result=None, lease_token=None, lease_expires_at=None,
    ))
    db.commit()
    return result.rowcount


def _fail(db: Session, job: BackgroundJob, message: str) -> None:
    job.status, job.error, job.finished_at, job.result = "failed", message[:2000], _now(), None
    job.lease_token = job.lease_expires_at = None
    handler = HANDLERS.get(job.kind)
    if handler and handler.on_failure:
        handler.on_failure(db, job, job.error)


def claim(db: Session, lane: str) -> BackgroundJob | None:
    """Take the oldest job that is due or whose previous worker disappeared."""
    while True:
        now = _now()
        job = db.scalar(select(BackgroundJob).where(
            BackgroundJob.lane == lane,
            or_(
                and_(BackgroundJob.status == "queued", BackgroundJob.run_after <= now),
                and_(BackgroundJob.status == "running", BackgroundJob.lease_expires_at < now),
            ),
        ).order_by(BackgroundJob.id).limit(1).with_for_update(skip_locked=True))
        if job is None:
            db.commit()
            return None
        if job.attempts >= job.max_attempts:
            _fail(db, job, INTERRUPTED_MESSAGE)
            db.commit()
            continue
        job.status = "running"
        job.attempts += 1
        job.lease_token = uuid4().hex
        job.lease_expires_at = now + LEASE
        db.commit()
        return job


def _owned(db: Session, job: BackgroundJob) -> BackgroundJob | None:
    """Lock the job if this worker still holds it, so a late result is ignored."""
    return db.scalar(select(BackgroundJob).where(
        BackgroundJob.id == job.id, BackgroundJob.status == "running",
        BackgroundJob.lease_token == job.lease_token,
    ).with_for_update())


def hold(db: Session, job: BackgroundJob) -> BackgroundJob:
    """Lock a running job before saving its work, or stop if it was cancelled."""
    current = _owned(db, job)
    if current is None:
        raise JobStopped("This was cancelled.")
    return current


def report_progress(job: BackgroundJob, done: int, total: int) -> None:
    """Show how far a long job is, and stop here if it was cancelled."""
    with SessionLocal() as db:
        hold(db, job).result = {"done": done, "total": total}
        db.commit()


def _renew_lease(job_id: int, token: str, stop: threading.Event) -> None:
    while not stop.wait(HEARTBEAT_SECONDS):
        try:
            with SessionLocal() as db:
                db.execute(update(BackgroundJob).where(
                    BackgroundJob.id == job_id, BackgroundJob.lease_token == token,
                ).values(lease_expires_at=_now() + LEASE))
                db.commit()
        except SQLAlchemyError:
            logger.exception("Could not renew job %s", job_id)


def run_next(lane: str) -> bool:
    """Run one due job. Return False when nothing is due."""
    with SessionLocal() as db:
        job = claim(db, lane)
    if job is None:
        return False

    # No session is open while the handler works, which can take minutes.
    stop = threading.Event()
    heartbeat = threading.Thread(target=_renew_lease, args=(job.id, job.lease_token, stop), daemon=True)
    heartbeat.start()
    result, failure, retry = None, None, False
    try:
        result = HANDLERS[job.kind].run(job)
    except JobError as error:
        failure = str(error)
    except Exception:
        logger.exception("Job %s (%s) failed", job.id, job.kind)
        failure, retry = "Something went wrong while processing this. Try again.", True
    finally:
        stop.set()
        heartbeat.join()

    with SessionLocal() as db:
        current = _owned(db, job)
        if current is not None:
            if failure is None:
                current.status, current.result, current.finished_at = "succeeded", result, _now()
                current.lease_token = current.lease_expires_at = None
            elif retry and current.attempts < current.max_attempts:
                current.status, current.run_after, current.result = "queued", _now() + RETRY_DELAY, None
                current.lease_token = current.lease_expires_at = None
            else:
                _fail(db, current, failure)
            db.execute(delete(BackgroundJob).where(
                BackgroundJob.user_id == job.user_id, BackgroundJob.finished_at < _now() - KEEP_FINISHED,
            ))
        db.commit()
    return True


def seconds_until_due(lane: str) -> float | None:
    """Return the wait for the next retry or expiring lease, or None if idle."""
    with SessionLocal() as db:
        rows = db.execute(select(
            BackgroundJob.status, BackgroundJob.run_after, BackgroundJob.lease_expires_at,
        ).where(BackgroundJob.lane == lane, BackgroundJob.status.in_(ACTIVE))).all()
    due = [row.run_after if row.status == "queued" else row.lease_expires_at for row in rows]
    return max(0.5, (min(due) - _now()).total_seconds()) if due else None


class JobWorkers:
    def __init__(self) -> None:
        self._stopping = threading.Event()
        self._threads = [
            threading.Thread(target=self._loop, args=(lane,), name=f"jobs-{lane}", daemon=True) for lane in LANES
        ]

    def start(self) -> None:
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        # A job still running after this is recovered when its lease ends.
        self._stopping.set()
        for lane in LANES:
            wake(lane)
        for thread in self._threads:
            thread.join(timeout=5)

    def _loop(self, lane: str) -> None:
        while not self._stopping.is_set():
            # Cleared before looking, so a job added meanwhile is never missed.
            _wake[lane].clear()
            try:
                while not self._stopping.is_set() and run_next(lane):
                    pass
                delay = seconds_until_due(lane)
            except Exception:
                logger.exception("The %s worker could not reach its queue", lane)
                delay = DATABASE_RETRY_SECONDS
            if not self._stopping.is_set():
                _wake[lane].wait(delay)


def workers_enabled() -> bool:
    return os.getenv("JOB_WORKERS_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}
