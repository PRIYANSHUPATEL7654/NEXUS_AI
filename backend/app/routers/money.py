import csv
import io
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models import ImportJob, MoneyImportBatch, MoneyMerchant, MoneyTransaction, MoneyTransactionDraft, StoredFile, User
from ..money_schemas import (
    ManualTransactionCreate, MerchantRuleResponse, MoneyAnalyticsResponse, MoneyBatchApprovalResponse,
    MoneyBatchApprove, MoneyBatchDetail, MoneyBatchResponse, MoneyDraftResponse,
    MoneyDraftUpdate, MoneyFileImportCreate, MoneyTransactionResponse,
    MoneyTransactionUpdate, PastedTransactionImportCreate,
)
from ..security import get_current_active_user
from ..services.file_storage import resolve_storage_path
from ..services.money_duplicates import mark_duplicates, transaction_fingerprint
from ..services.money_file_parser import parse_money_file
from ..services.money_merchants import Merchants, apply_rules, remember
from ..services.money_totals import add_up, spending, totals_by_month
from ..services.transaction_parser import parse_transaction_text
from ..services.user_time import user_today
from ..services.written_money import LARGE_AMOUNT


router = APIRouter(prefix="/money", tags=["Money"])


def owned_batch(batch_id: int, user_id: int, db: Session, with_drafts: bool = False, lock: bool = False) -> MoneyImportBatch:
    statement = select(MoneyImportBatch).where(MoneyImportBatch.id == batch_id, MoneyImportBatch.user_id == user_id)
    if with_drafts:
        statement = statement.options(selectinload(MoneyImportBatch.drafts))
    if lock:
        # Serialize approval and cancellation so one batch cannot be applied twice.
        statement = statement.with_for_update()
    batch = db.scalar(statement)
    if batch is None:
        raise HTTPException(status_code=404, detail="Money import batch not found")
    return batch


def owned_draft(draft_id: int, user_id: int, db: Session) -> MoneyTransactionDraft:
    draft = db.scalar(select(MoneyTransactionDraft).where(MoneyTransactionDraft.id == draft_id, MoneyTransactionDraft.user_id == user_id))
    if draft is None:
        raise HTTPException(status_code=404, detail="Transaction draft not found")
    return draft


def batch_detail(batch: MoneyImportBatch, drafts: list[MoneyTransactionDraft]) -> dict:
    return {
        "id": batch.id,
        "user_id": batch.user_id,
        "file_id": batch.file_id,
        "import_job_id": batch.import_job_id,
        "source_type": batch.source_type,
        "status": batch.status,
        "extraction_method": batch.extraction_method,
        "default_currency": batch.default_currency,
        "warnings": batch.warnings,
        "approved_at": batch.approved_at,
        "created_at": batch.created_at,
        "raw_text_retained": batch.raw_text is not None,
        "drafts": drafts,
    }


def owned_transaction(transaction_id: int, user_id: int, db: Session) -> MoneyTransaction:
    transaction = db.scalar(select(MoneyTransaction).where(MoneyTransaction.id == transaction_id, MoneyTransaction.user_id == user_id))
    if transaction is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return transaction


def new_drafts(db: Session, batch: MoneyImportBatch, items: list, place=None) -> list[MoneyTransactionDraft]:
    """Turn parsed entries into drafts with the owner's categories and duplicate warnings."""
    drafts = [MoneyTransactionDraft(
        user_id=batch.user_id, batch_id=batch.id, transaction_date=item.transaction_date, description=item.description,
        amount=item.amount, transaction_type=item.transaction_type, category=item.category, confidence=item.confidence,
        warnings=list(item.warnings), source_location=f"Pasted entry {number}" if place is None else place(item),
    ) for number, item in enumerate(items, start=1)]
    apply_rules(Merchants(db, batch.user_id), drafts)
    mark_duplicates(db, batch.user_id, drafts)
    db.add_all(drafts)
    return drafts


def ordered_drafts(batch: MoneyImportBatch) -> list[MoneyTransactionDraft]:
    return sorted(batch.drafts, key=lambda draft: draft.id)


@router.post("/transactions", response_model=MoneyTransactionResponse, status_code=status.HTTP_201_CREATED)
def create_manual_transaction(payload: ManualTransactionCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    values = payload.model_dump()
    transaction = MoneyTransaction(
        user_id=current_user.id,
        source="manual",
        category_source="user",
        fingerprint=transaction_fingerprint(
            values["transaction_date"], values["amount"], values["transaction_type"], values["description"]
        ),
        **values,
    )
    db.add(transaction)
    db.commit()
    db.refresh(transaction)
    return transaction


@router.get("/transactions/export.csv")
def export_transactions_csv(
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    statement = select(MoneyTransaction).where(MoneyTransaction.user_id == current_user.id)
    if date_from:
        statement = statement.where(MoneyTransaction.transaction_date >= date_from)
    if date_to:
        statement = statement.where(MoneyTransaction.transaction_date <= date_to)
    transactions = db.scalars(statement.order_by(MoneyTransaction.transaction_date, MoneyTransaction.id)).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["date", "description", "amount", "type", "category", "currency", "source"])
    for item in transactions:
        writer.writerow([
            item.transaction_date.isoformat(), item.description, item.amount,
            item.transaction_type, item.category, item.currency, item.source,
        ])
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=nexus-money-transactions.csv"},
    )


@router.get("/transactions", response_model=list[MoneyTransactionResponse])
def list_transactions(
    transaction_type: str | None = None,
    category: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    q: str = Query(default="", max_length=100),
    to_check: bool = False,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    statement = select(MoneyTransaction).where(MoneyTransaction.user_id == current_user.id)
    if transaction_type:
        if transaction_type not in {"expense", "income"}:
            raise HTTPException(status_code=422, detail="Invalid transaction type")
        statement = statement.where(MoneyTransaction.transaction_type == transaction_type)
    if category:
        statement = statement.where(MoneyTransaction.category == category)
    if date_from:
        statement = statement.where(MoneyTransaction.transaction_date >= date_from)
    if date_to:
        statement = statement.where(MoneyTransaction.transaction_date <= date_to)
    if q.strip():
        statement = statement.where(or_(
            MoneyTransaction.description.icontains(q.strip(), autoescape=True), MoneyTransaction.merchant.icontains(q.strip(), autoescape=True),
        ))
    if to_check:
        # Earlier imports could read a wrong date or amount. These two kinds can still be recognised.
        statement = statement.where(or_(MoneyTransaction.transaction_date > user_today(current_user), MoneyTransaction.amount >= LARGE_AMOUNT))
    return list(db.scalars(statement.order_by(MoneyTransaction.transaction_date.desc(), MoneyTransaction.id.desc()).offset(skip).limit(limit)).all())


@router.patch("/transactions/{transaction_id}", response_model=MoneyTransactionResponse)
def update_transaction(
    transaction_id: int, payload: MoneyTransactionUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    transaction = owned_transaction(transaction_id, current_user.id, db)
    changed = {field: value for field, value in payload.model_dump(exclude_unset=True).items() if getattr(transaction, field) != value}
    for field, value in changed.items():
        setattr(transaction, field, value)
    if changed:
        transaction.fingerprint = transaction_fingerprint(
            transaction.transaction_date, transaction.amount, transaction.transaction_type, transaction.description,
        )
        transaction.updated_at = datetime.now(timezone.utc)
    if "category" in changed:
        transaction.category_source = "user"
        remember(db, current_user.id, transaction.merchant, transaction.description, category=transaction.category)
    db.commit()
    db.refresh(transaction)
    return transaction


@router.delete("/transactions/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(transaction_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    db.delete(owned_transaction(transaction_id, current_user.id, db))
    db.commit()
    return Response(status_code=204)


@router.get("/merchants", response_model=list[MerchantRuleResponse])
def list_merchants(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    return list(db.scalars(select(MoneyMerchant).where(MoneyMerchant.user_id == current_user.id).order_by(MoneyMerchant.name, MoneyMerchant.id)))


@router.delete("/merchants/{merchant_id}", status_code=status.HTTP_204_NO_CONTENT)
def forget_merchant(merchant_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    merchant = db.scalar(select(MoneyMerchant).where(MoneyMerchant.id == merchant_id, MoneyMerchant.user_id == current_user.id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="Merchant not found")
    db.delete(merchant)
    db.commit()
    return Response(status_code=204)


@router.post("/imports/pasted-text", response_model=MoneyBatchDetail, status_code=status.HTTP_201_CREATED)
def import_pasted_text(payload: PastedTransactionImportCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    try:
        parsed = parse_transaction_text(payload.text, user_today(current_user), payload.default_currency)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    batch = MoneyImportBatch(
        user_id=current_user.id, source_type="pasted_text", status="awaiting_review",
        raw_text=payload.text, extraction_method="local_text_rules_v1",
        default_currency=payload.default_currency, warnings=parsed.warnings,
    )
    db.add(batch)
    db.flush()
    drafts = new_drafts(db, batch, parsed.transactions)
    db.commit()
    db.refresh(batch)
    for draft in drafts:
        db.refresh(draft)
    return batch_detail(batch, drafts)


@router.post("/imports/from-job/{import_job_id}", response_model=MoneyBatchDetail, status_code=status.HTTP_201_CREATED)
def import_money_file(
    import_job_id: int,
    payload: MoneyFileImportCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    job = db.scalar(select(ImportJob).where(ImportJob.id == import_job_id, ImportJob.user_id == current_user.id))
    if job is None:
        raise HTTPException(status_code=404, detail="Import job not found")
    if job.target_module != "money":
        raise HTTPException(status_code=409, detail="Import job does not target Nexus Money")
    if job.status != "awaiting_review":
        raise HTTPException(status_code=409, detail="File extraction must be awaiting review")
    existing_batch = db.scalar(select(MoneyImportBatch).where(MoneyImportBatch.import_job_id == job.id))
    if existing_batch is not None and existing_batch.status == "awaiting_review":
        return batch_detail(existing_batch, ordered_drafts(existing_batch))
    if existing_batch is not None:
        raise HTTPException(status_code=409, detail=f"Money batch already exists. Batch ID: {existing_batch.id}")
    stored_file = db.scalar(select(StoredFile).where(StoredFile.id == job.file_id, StoredFile.user_id == current_user.id))
    if stored_file is None:
        raise HTTPException(status_code=404, detail="Source file not found")
    try:
        parsed = parse_money_file(resolve_storage_path(stored_file.storage_path), stored_file.extension, user_today(current_user), payload.default_currency)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    batch = MoneyImportBatch(
        user_id=current_user.id, file_id=stored_file.id, import_job_id=job.id,
        source_type="file", status="awaiting_review", extraction_method=parsed.extraction_method,
        default_currency=payload.default_currency, warnings=job.warnings + parsed.warnings,
    )
    db.add(batch)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail="This file is already being imported") from error
    drafts = new_drafts(db, batch, parsed.transactions, lambda item: item.source_location)
    db.commit()
    db.refresh(batch)
    for draft in drafts:
        db.refresh(draft)
    return batch_detail(batch, drafts)


@router.get("/imports", response_model=list[MoneyBatchResponse])
def list_money_imports(batch_status: str | None = Query(default=None, alias="status"), db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    statement = select(MoneyImportBatch).where(MoneyImportBatch.user_id == current_user.id)
    if batch_status:
        if batch_status not in {"awaiting_review", "approved", "cancelled"}:
            raise HTTPException(status_code=422, detail="Invalid batch status")
        statement = statement.where(MoneyImportBatch.status == batch_status)
    return list(db.scalars(statement.order_by(MoneyImportBatch.created_at.desc())).all())


@router.get("/imports/{batch_id}", response_model=MoneyBatchDetail)
def read_money_import(batch_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    batch = owned_batch(batch_id, current_user.id, db, with_drafts=True)
    return batch_detail(batch, ordered_drafts(batch))


@router.patch("/imports/drafts/{draft_id}", response_model=MoneyDraftResponse)
def update_draft(draft_id: int, payload: MoneyDraftUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    draft = owned_draft(draft_id, current_user.id, db)
    if draft.batch.status != "awaiting_review":
        raise HTTPException(status_code=409, detail="Only awaiting-review drafts can be changed")
    changed = {field: value for field, value in payload.model_dump(exclude_unset=True).items() if getattr(draft, field) != value}
    for field, value in changed.items():
        setattr(draft, field, value)
    if "category" in changed:
        draft.category_source = "user"
        remember(db, current_user.id, draft.merchant, draft.description, category=draft.category)
    draft.confidence = Decimal("1.000")
    # The owner has read the other warnings. Duplicates are looked for again, because a change can end or start one.
    draft.warnings = []
    mark_duplicates(db, current_user.id, ordered_drafts(draft.batch))
    db.commit()
    db.refresh(draft)
    return draft


@router.delete("/imports/drafts/{draft_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(draft_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    draft = owned_draft(draft_id, current_user.id, db)
    if draft.batch.status != "awaiting_review":
        raise HTTPException(status_code=409, detail="Only awaiting-review drafts can be deleted")
    batch = draft.batch
    batch.drafts.remove(draft)
    mark_duplicates(db, current_user.id, ordered_drafts(batch))
    db.commit()
    return Response(status_code=204)


@router.post("/imports/{batch_id}/approve", response_model=MoneyBatchApprovalResponse)
def approve_batch(batch_id: int, payload: MoneyBatchApprove, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    batch = owned_batch(batch_id, current_user.id, db, with_drafts=True, lock=True)
    if batch.status != "awaiting_review":
        raise HTTPException(status_code=409, detail="Only awaiting-review batches can be approved")
    if not batch.drafts:
        raise HTTPException(status_code=409, detail="At least one reviewed draft is required")
    duplicate_count = sum(1 for draft in batch.drafts if draft.possible_duplicate)
    if duplicate_count and not payload.confirm_possible_duplicates:
        raise HTTPException(
            status_code=409,
            detail=f"Batch contains {duplicate_count} possible duplicate(s). Delete/correct them or explicitly confirm possible duplicates.",
        )
    transactions = [MoneyTransaction(
        user_id=current_user.id, batch_id=batch.id,
        transaction_date=draft.transaction_date, description=draft.description,
        amount=draft.amount, transaction_type=draft.transaction_type,
        category=draft.category, currency=batch.default_currency, source=batch.source_type,
        fingerprint=transaction_fingerprint(
            draft.transaction_date, draft.amount, draft.transaction_type, draft.description
        ),
        merchant=draft.merchant, category_source=draft.category_source,
    ) for draft in ordered_drafts(batch)]
    db.add_all(transactions)
    batch.status = "approved"
    batch.approved_at = datetime.now(timezone.utc)
    if payload.delete_raw_text:
        batch.raw_text = None
    if batch.import_job_id:
        job = db.get(ImportJob, batch.import_job_id)
        if job:
            job.status = "completed"
            job.completed_at = datetime.now(timezone.utc)
            if job.file:
                job.file.processing_status = "completed"
    db.commit()
    return MoneyBatchApprovalResponse(
        batch_id=batch.id, status="approved", transactions_created=len(transactions),
        possible_duplicates_imported=duplicate_count, raw_text_deleted=batch.raw_text is None,
    )


@router.post("/imports/{batch_id}/cancel", response_model=MoneyBatchResponse)
def cancel_batch(batch_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    batch = owned_batch(batch_id, current_user.id, db, with_drafts=True, lock=True)
    if batch.status != "awaiting_review":
        raise HTTPException(status_code=409, detail="Only awaiting-review batches can be cancelled")
    for draft in list(batch.drafts):
        db.delete(draft)
    batch.raw_text = None
    batch.status = "cancelled"
    if batch.import_job_id:
        job = db.get(ImportJob, batch.import_job_id)
        if job:
            job.status = "completed"
            job.completed_at = datetime.now(timezone.utc)
            if job.file:
                job.file.processing_status = "completed"
    db.commit()
    db.refresh(batch)
    return batch


@router.get("/analytics/summary", response_model=MoneyAnalyticsResponse)
def money_analytics(
    date_from: date | None = None,
    date_to: date | None = None,
    currency: str = Query(default="INR", min_length=3, max_length=3),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    currency = currency.upper()
    months = totals_by_month(db, current_user.id, currency, date_from, date_to)
    whole = add_up(months)
    largest = db.scalars(select(MoneyTransaction).where(*spending(current_user.id, currency, date_from, date_to)).order_by(
        MoneyTransaction.amount.desc(), MoneyTransaction.id,
    ).limit(5)).all()
    return {
        "date_from": date_from, "date_to": date_to, "currency": currency,
        "income_total": whole.income, "expense_total": whole.expenses, "net_total": whole.net,
        "transfers_in": whole.transfers_in, "transfers_out": whole.transfers_out, "transaction_count": whole.count,
        "category_breakdown": [
            {"category": category, "total": amount, "transaction_count": whole.category_counts[category]}
            for category, amount in sorted(whole.categories.items(), key=lambda pair: (-pair[1], pair[0]))
        ],
        "monthly_trend": [
            {"month": month, "income": part.income, "expenses": part.expenses, "net": part.net} for month, part in months.items()
        ],
        "largest_expenses": largest,
    }
