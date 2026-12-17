import hashlib
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import MoneyTransaction, MoneyTransactionDraft
from .money_merchants import merchant_key
from .passages import LETTER


WORD = re.compile(rf"(?:{LETTER}|\d)+")
_WARNING = "Possible duplicate"


def normalize_description(value: str) -> str:
    return " ".join(WORD.findall(value.lower()))


def transaction_fingerprint(
    transaction_date: date,
    amount: Decimal,
    transaction_type: str,
    description: str,
) -> str:
    normalized = "|".join(
        [
            transaction_date.isoformat(),
            f"{Decimal(amount):.2f}",
            transaction_type,
            normalize_description(description),
        ]
    )
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _same(first: str, second: str) -> bool:
    """Compare two descriptions of entries with the same day, amount and direction."""
    name = merchant_key(first)
    if name and name == merchant_key(second):
        return True
    first, second = normalize_description(first), normalize_description(second)
    return first == second or SequenceMatcher(None, first, second).ratio() >= 0.80


def mark_duplicates(db: Session, user_id: int, drafts: list[MoneyTransactionDraft]) -> None:
    """Flag drafts that repeat a saved transaction or an earlier draft. Nothing is removed."""
    if not drafts:
        return
    days = [draft.transaction_date for draft in drafts]
    saved: dict[tuple, list[tuple[int, str]]] = defaultdict(list)
    for row in db.execute(select(
        MoneyTransaction.id, MoneyTransaction.transaction_date, MoneyTransaction.amount, MoneyTransaction.transaction_type, MoneyTransaction.description,
    ).where(
        MoneyTransaction.user_id == user_id, MoneyTransaction.transaction_date.between(min(days), max(days)),
    ).order_by(MoneyTransaction.id)):
        saved[row.transaction_date, row.amount, row.transaction_type].append((row.id, row.description))

    seen: set[str] = set()
    for draft in drafts:
        warnings = [warning for warning in draft.warnings if not warning.startswith(_WARNING)]
        fingerprint = transaction_fingerprint(draft.transaction_date, draft.amount, draft.transaction_type, draft.description)
        existing = next((
            number for number, description in saved[draft.transaction_date, draft.amount, draft.transaction_type] if _same(draft.description, description)
        ), None)
        if fingerprint in seen:
            warnings.append(f"{_WARNING} inside this import")
        if existing is not None:
            warnings.append(f"{_WARNING} of existing transaction ID {existing}")
        draft.possible_duplicate = existing is not None or fingerprint in seen
        draft.duplicate_transaction_id = existing
        draft.warnings = warnings
        seen.add(fingerprint)
