"""Recognises who was paid, and remembers the category the owner chose for that name."""

import re

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..models import MoneyMerchant, MoneyTransactionDraft
from .passages import LETTER
from .transaction_parser import NO_CATEGORY, known_category
from .written_money import without_numbers


MAX_KEY_WORDS = 4
WORD = re.compile(LETTER + "{2,}")
# Words about the payment itself. They are the same for every shop.
_PAYMENT_WORDS = set(
    "upi imps neft rtgs pos ach nach ecom vpa txn utr ref refno dr cr debit debited credit credited paid pay payment payments sent send received receive spent spend "
    "bought buy purchase purchased transaction transfer transferred money amount rs inr usd eur rupees rupee card acct account bank avl avbl bal balance available "
    "on at to from for of by in via the an and my your is was with using towards no id number ending today yesterday expense income "
    "ybl okaxis oksbi okicici okhdfcbank ibl axl apl ptaxis ptyes paytmqr com www http https order bill invoice receipt "
    "को से में का की के पर और ने दिए दिया दी मिले मिला रुपये रुपए रुपया आज कल खर्च भुगतान".split()
)


def words_of(description: str) -> list[str]:
    """Return the words that say who or what was paid, without dates, amounts and reference numbers."""
    found = [word for word in WORD.findall(without_numbers(description).lower()) if word not in _PAYMENT_WORDS]
    return list(dict.fromkeys(found))


def merchant_key(name: str) -> str:
    return " ".join(words_of(name)[:MAX_KEY_WORDS])[:120].strip()


class Merchants:
    """The owner's decisions, loaded once and used for many descriptions."""

    def __init__(self, db: Session, user_id: int):
        rows = db.scalars(select(MoneyMerchant).where(MoneyMerchant.user_id == user_id)).all()
        # The most exact decision wins: "amazon pay later" before "amazon".
        self.rules = sorted(((frozenset(row.key.split()), row) for row in rows), key=lambda rule: -len(rule[0]))

    def find(self, description: str, wanted: str) -> MoneyMerchant | None:
        """Return the decision about a description that holds the wanted field."""
        words = set(words_of(description)) if self.rules else set()
        return next((row for key, row in self.rules if key <= words and getattr(row, wanted) is not None), None)

    def category(self, description: str, proposed: str = "Other") -> tuple[str, str | None, str | None]:
        """Return the category, who proposed it, and the name of the merchant."""
        rule = self.find(description, "category")
        if rule:
            return rule.category, "rule", rule.name
        if proposed != "Other":
            return proposed, "word", None
        category, known = known_category(description)
        return category, "word" if known else None, None


def remember(db: Session, user_id: int, merchant: str | None, description: str, **decision) -> bool:
    """Save a category or a decision about repeated payments. An entry without any word is not remembered."""
    key = merchant_key(merchant or "") or merchant_key(description)
    if not key:
        return False
    statement = insert(MoneyMerchant).values(user_id=user_id, key=key, name=merchant or key, **decision)
    db.execute(statement.on_conflict_do_update(constraint="uq_money_merchants_user_key", set_=decision))
    return True


def apply_rules(merchants: Merchants, drafts: list[MoneyTransactionDraft]) -> None:
    """Fill in category and merchant of new drafts. The owner's earlier decision comes before known words."""
    for draft in drafts:
        category, source, name = merchants.category(draft.description, draft.category)
        draft.category, draft.category_source, draft.merchant = category, source, name
        if source:
            draft.warnings = [warning for warning in draft.warnings if warning != NO_CATEGORY]
