import hashlib
from datetime import datetime, time, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..ai import features, reading  # noqa: F401  Registers the AI job handlers.
from ..ai import gateway
from ..ai.documents import queue_embeddings
from ..database import get_db
from ..knowledge_schemas import KnowledgeSummaryCreate
from ..models import AIUsageEvent, BackgroundJob, DocumentChunk, KnowledgeDocument, User
from ..security import get_current_active_user
from ..services import jobs
from ..services.user_time import user_timezone, user_today
from .knowledge import get_owned_document


router = APIRouter(prefix="/ai", tags=["Local AI"])


class AIStatusResponse(BaseModel):
    code: str
    available: bool
    message: str
    model: str | None
    consented: bool
    consent_version: str


class ConsentRequest(BaseModel):
    version: str


class DocumentQuestion(BaseModel):
    question: str = Field(min_length=3, max_length=500)

    @field_validator("question")
    @classmethod
    def tidy(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 3:
            raise ValueError("Write a longer question")
        return cleaned


class DocumentPair(BaseModel):
    first_id: int
    second_id: int


class DocumentIndexResponse(BaseModel):
    documents: int
    passages: int
    prepared_passages: int


class AIJobResponse(BaseModel):
    id: int
    kind: str
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    result: dict[str, Any] | None
    error: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AIUsageSummary(BaseModel):
    requests: int
    failed: int
    input_tokens: int
    output_tokens: int
    seconds: float


class AIUsageResponse(BaseModel):
    today: AIUsageSummary
    last_seven_days: AIUsageSummary


def owned_ai_job(job_id: int, user_id: int, db: Session, lock: bool = False) -> BackgroundJob:
    statement = select(BackgroundJob).where(
        BackgroundJob.id == job_id, BackgroundJob.user_id == user_id, BackgroundJob.lane == "ai",
    )
    job = db.scalar(statement.with_for_update() if lock else statement)
    if job is None:
        raise HTTPException(status_code=404, detail="AI request not found")
    return job


@router.get("/status", response_model=AIStatusResponse)
def read_status(current_user: User = Depends(get_current_active_user)):
    current = gateway.current_status()
    return AIStatusResponse(
        code=current.code, available=current.available, message=current.message, model=current.model,
        consented=gateway.has_consent(current_user), consent_version=gateway.CONSENT_VERSION,
    )


@router.put("/consent", status_code=status.HTTP_204_NO_CONTENT)
def give_consent(
    payload: ConsentRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    if payload.version != gateway.CONSENT_VERSION:
        raise HTTPException(status_code=409, detail="The AI information has changed. Reload the page and read it again.")
    gateway.give_consent(db, current_user)
    queue_embeddings(db, current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/consent", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_consent(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    gateway.withdraw_consent(db, current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/check", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def start_check(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    return gateway.submit(db, current_user, "ai_check", {}, f"ai_check:{current_user.id}")


@router.get("/documents", response_model=DocumentIndexResponse)
def read_document_index(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    documents = db.scalar(select(func.count(KnowledgeDocument.id)).where(KnowledgeDocument.user_id == current_user.id))
    passages, prepared = db.execute(select(
        func.count(DocumentChunk.id), func.count(DocumentChunk.embedding_model),
    ).where(DocumentChunk.user_id == current_user.id)).one()
    return DocumentIndexResponse(documents=documents, passages=passages, prepared_passages=prepared)


@router.post("/documents/ask", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def ask_documents(
    payload: DocumentQuestion,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    digest = hashlib.sha256(payload.question.encode()).hexdigest()[:16]
    job = gateway.submit(
        db, current_user, "document_question", {"question": payload.question}, f"question:{current_user.id}:{digest}",
    )
    # Queued after the question, so the question is answered first.
    queue_embeddings(db, current_user)
    return job


@router.post("/documents/compare", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def compare_documents(
    payload: DocumentPair, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    if payload.first_id == payload.second_id:
        raise HTTPException(status_code=422, detail="Choose two different documents")
    for document_id in (payload.first_id, payload.second_id):
        get_owned_document(document_id, current_user.id, db)
    return gateway.submit(
        db, current_user, "document_compare", payload.model_dump(),
        f"compare:{current_user.id}:{payload.first_id}:{payload.second_id}",
    )


@router.post("/documents/{document_id}/summary", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def summarise_document(
    document_id: int, payload: KnowledgeSummaryCreate,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    document = get_owned_document(document_id, current_user.id, db)
    return gateway.submit(
        db, current_user, "document_summary", {"document_id": document.id, "summary_type": payload.summary_type},
        f"summary:{document.id}:{payload.summary_type}",
    )


@router.post("/documents/{document_id}/details", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def find_details(
    document_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    document = get_owned_document(document_id, current_user.id, db)
    return gateway.submit(db, current_user, "document_details", {"document_id": document.id}, f"details:{document.id}")


@router.get("/jobs/{job_id}", response_model=AIJobResponse)
def read_job(job_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    job = owned_ai_job(job_id, current_user.id, db, lock=True)
    response = AIJobResponse.model_validate(job)
    if job.status not in jobs.ACTIVE and current_user.profile.privacy_preferences.get("minimal_retention", True):
        # The question and answer are handed over once and not kept.
        job.result, job.payload = None, {}
    db.commit()
    return response


@router.post("/jobs/{job_id}/cancel", response_model=AIJobResponse)
def cancel_job(job_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    job = owned_ai_job(job_id, current_user.id, db)
    if jobs.cancel(db, current_user.id, job_id, "ai", running=True) == 0:
        raise HTTPException(status_code=409, detail="This request has already finished")
    db.refresh(job)
    return job


@router.get("/usage", response_model=AIUsageResponse)
def read_usage(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    midnight = datetime.combine(user_today(current_user), time.min, user_timezone(current_user)[0])

    def summary(since: datetime) -> AIUsageSummary:
        row = db.execute(select(
            func.count(AIUsageEvent.id),
            func.count(AIUsageEvent.id).filter(AIUsageEvent.status == "failed"),
            func.coalesce(func.sum(AIUsageEvent.input_tokens), 0),
            func.coalesce(func.sum(AIUsageEvent.output_tokens), 0),
            func.coalesce(func.sum(AIUsageEvent.duration_ms), 0),
        ).where(AIUsageEvent.user_id == current_user.id, AIUsageEvent.created_at >= since)).one()
        return AIUsageSummary(
            requests=row[0], failed=row[1], input_tokens=row[2], output_tokens=row[3], seconds=round(row[4] / 1000, 1),
        )

    return AIUsageResponse(today=summary(midnight), last_seven_days=summary(midnight - timedelta(days=6)))
