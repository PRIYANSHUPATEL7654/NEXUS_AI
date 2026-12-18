"""Suggests a category for transactions that no rule and no known word could place. Nothing becomes a record without the owner."""

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, create_model
from sqlalchemy import select

from ..database import SessionLocal
from ..models import BackgroundJob, MoneyImportBatch, MoneyTransaction, MoneyTransactionDraft
from ..services import jobs
from ..services.money_merchants import Merchants, merchant_key, words_of
from ..services.transaction_parser import NO_CATEGORY
from .documents import contains
from .gateway import run_structured
from .planted import tells_a_program
from .provider import AIError
from .reading import PART_FAILURES, job_settings


PER_REQUEST = 10
# A few minutes on the owner's computer. The rest waits for the next request.
MAX_REQUESTS = 12
LONGEST_DESCRIPTION = 160
Suggested = Literal["Food", "Transport", "Shopping", "Bills", "Health", "Education", "Entertainment", "Housing", "Salary", "Transfer", "unsure"]
# Account, card and phone numbers say nothing about a category.
_LONG_NUMBER = re.compile(r"(?<![^\W\d_])[Xx*]*\d[\dXx*-]{3,}")
# Transfer leaves a payment out of spending, so it needs words that say the money stayed with the owner.
_OWN_ACCOUNT = re.compile(
    r"\b(?:self|own|savings?|transfer\w*|deposit|fd|rd|wallet|account|a/?c|sweep)\b|(?<!\w)(?:खाते|खाता|बचत|जमा)(?!\w)", re.IGNORECASE,
)


class Placed(BaseModel):
    merchant: str = Field(max_length=60, description="The shop, company or person as written in the line, or empty")
    category: Suggested


def masked(description: str) -> str:
    """Hide long numbers, so account and phone numbers never reach the model."""
    return " ".join(_LONG_NUMBER.sub("…", description).split())[:LONGEST_DESCRIPTION]


def _waiting(db, model, *conditions) -> list:
    return list(db.scalars(select(model).where(
        model.category == "Other", model.category_source.is_(None), *conditions,
    ).order_by(model.id)))


def _usable(item: Placed, description: str, kind: str) -> tuple[str, str | None] | None:
    if item.category == "unsure" or item.category == "Salary" and kind != "income" or item.category == "Transfer" and not _OWN_ACCOUNT.search(description):
        return None
    name = " ".join(item.merchant.split())
    return item.category, name if len(name) > 1 and contains(name, description) and merchant_key(name) else None


def _ask(job: BackgroundJob, lines: list[tuple[str, str]]) -> dict[int, tuple[str, str | None]]:
    """Return the usable suggestions of one request by the place of the line."""
    names = [f"line_{number:02}" for number in range(1, len(lines) + 1)]
    schema = create_model("Categories", **dict.fromkeys(names, (Placed, ...)))
    reply = run_structured(
        job.user_id, "money_categories",
        "You sort lines from a person's bank statement by what the money was for. "
        "Food: meals, groceries, food delivery. Transport: travel, taxi, fuel. Shopping: goods. Bills: electricity, phone, internet, insurance. "
        "Health: doctors, medicine, fitness. Education: courses, books, schools. Entertainment: films, games, music, events. Housing: rent, home repairs and workers such as a plumber, furniture. "
        "Salary: pay from an employer. Transfer: moving money between the person's own accounts, never a payment to another person. "
        "Choose unsure when the line does not show what the money was for, for example when it holds only a person's name or a code. Do not guess.",
        "\n".join(f"{name}. {'Money in' if kind == 'income' else 'Money out'}: {text}" for name, (text, kind) in zip(names, lines)),
        schema, "Give every line its merchant and its category.",
    )
    found: dict[int, tuple[str, str | None]] = {}
    for place, name in enumerate(names):
        usable = _usable(getattr(reply, name), *lines[place])
        if usable:
            found[place] = usable
    return found


def _run(job: BackgroundJob) -> dict[str, Any]:
    job_settings()
    batch_id = job.payload.get("batch_id")
    with SessionLocal() as db:
        if batch_id:
            rows = _waiting(db, MoneyTransactionDraft, MoneyTransactionDraft.user_id == job.user_id, MoneyTransactionDraft.batch_id == batch_id)
        else:
            rows = _waiting(db, MoneyTransaction, MoneyTransaction.user_id == job.user_id)
        # One answer is enough for entries that say the same.
        groups: dict[tuple[str, str], list[int]] = {}
        descriptions = {row.id: row.description for row in rows}
        for row in rows:
            if words_of(row.description) and not tells_a_program(row.description):
                groups.setdefault((masked(row.description), row.transaction_type), []).append(row.id)
    lines = list(groups)
    read = lines[:PER_REQUEST * MAX_REQUESTS]
    requests = [read[start:start + PER_REQUEST] for start in range(0, len(read), PER_REQUEST)]
    suggestions: dict[int, tuple[str, str | None]] = {}
    failed = 0
    for number, part in enumerate(requests):
        jobs.report_progress(job, number, len(requests))
        try:
            placed = _ask(job, part)
        except AIError as error:
            if error.code not in PART_FAILURES:
                raise jobs.JobError(str(error)) from error
            failed += 1
            continue
        for place, value in placed.items():
            suggestions.update(dict.fromkeys(groups[part[place]], value))
    if requests and failed == len(requests):
        raise jobs.JobError("Local AI could not suggest categories. Try again later.")

    outcome = {"looked_at": len(rows), "suggested": len(suggestions), "left": sum(len(groups[line]) for line in lines[len(read):])}
    if batch_id:
        return outcome | {"suggested": _fill_drafts(job, batch_id, suggestions)}
    return outcome | {"items": [
        {"transaction_id": number, "description": descriptions[number], "category": category, "merchant": merchant}
        for number, (category, merchant) in suggestions.items()
    ]}


def _fill_drafts(job: BackgroundJob, batch_id: int, suggestions: dict[int, tuple[str, str | None]]) -> int:
    """Drafts are proposals already, so the suggestion is written there. The owner still approves the import."""
    with SessionLocal() as db:
        jobs.hold(db, job)
        batch = db.scalar(select(MoneyImportBatch).where(
            MoneyImportBatch.id == batch_id, MoneyImportBatch.user_id == job.user_id,
        ).with_for_update())
        if batch is None or batch.status != "awaiting_review":
            raise jobs.JobError("This import is no longer waiting for review.")
        merchants, filled = Merchants(db, job.user_id), 0
        for draft in _waiting(db, MoneyTransactionDraft, MoneyTransactionDraft.batch_id == batch_id, MoneyTransactionDraft.id.in_(suggestions)):
            # The owner may have decided about this name while the model was working.
            rule = merchants.find(draft.description, "category")
            draft.category, draft.merchant = (rule.category, rule.name) if rule else suggestions[draft.id]
            draft.category_source = "rule" if rule else "ai"
            draft.warnings = [warning for warning in draft.warnings if warning != NO_CATEGORY]
            filled += not rule
        db.commit()
    return filled


jobs.HANDLERS["money_categories"] = jobs.JobHandler("ai", _run)
