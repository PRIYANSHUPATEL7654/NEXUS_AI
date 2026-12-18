"""The one place that adds up money, so every screen shows the same figure.

Transfers are kept apart: moving money between accounts is neither income nor spending.
"""

from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import MoneyTransaction


TRANSFER = "Transfer"
ZERO = Decimal("0")


def month_range(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def month_before(day: date, months: int = 1) -> date:
    """Return the first day of an earlier month. A negative number gives a later one."""
    number = day.year * 12 + day.month - 1 - months
    return date(number // 12, number % 12 + 1, 1)


@dataclass
class Totals:
    income: Decimal = ZERO
    expenses: Decimal = ZERO
    transfers_in: Decimal = ZERO
    transfers_out: Decimal = ZERO
    count: int = 0
    categories: dict[str, Decimal] = field(default_factory=lambda: defaultdict(lambda: ZERO))
    category_counts: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    @property
    def net(self) -> Decimal:
        return self.income - self.expenses

    def add(self, transaction_type: str, category: str, amount: Decimal, count: int) -> None:
        self.count += count
        if category == TRANSFER:
            if transaction_type == "income":
                self.transfers_in += amount
            else:
                self.transfers_out += amount
        elif transaction_type == "income":
            self.income += amount
        else:
            self.expenses += amount
            self.categories[category] += amount
            self.category_counts[category] += count


def owned(user_id: int, currency: str, first: date | None = None, last: date | None = None):
    """Return the conditions that select one user's transactions in one currency."""
    conditions = [MoneyTransaction.user_id == user_id, MoneyTransaction.currency == currency.upper()]
    if first:
        conditions.append(MoneyTransaction.transaction_date >= first)
    if last:
        conditions.append(MoneyTransaction.transaction_date <= last)
    return conditions


def spending(user_id: int, currency: str, first: date | None = None, last: date | None = None):
    return [*owned(user_id, currency, first, last), MoneyTransaction.transaction_type == "expense", MoneyTransaction.category != TRANSFER]


def totals_by_month(db: Session, user_id: int, currency: str, first: date | None = None, last: date | None = None) -> dict[str, Totals]:
    """Return the totals of each month that has records, oldest first, with keys such as 2026-12."""
    month = func.to_char(MoneyTransaction.transaction_date, "YYYY-MM").label("month")
    rows = db.execute(select(
        month, MoneyTransaction.transaction_type, MoneyTransaction.category, func.sum(MoneyTransaction.amount), func.count(MoneyTransaction.id),
    ).where(*owned(user_id, currency, first, last)).group_by(month, MoneyTransaction.transaction_type, MoneyTransaction.category).order_by(month))
    found: dict[str, Totals] = {}
    for name, kind, category, amount, count in rows:
        found.setdefault(name, Totals()).add(kind, category, amount, count)
    return found


def add_up(months: dict[str, Totals]) -> Totals:
    whole = Totals()
    for part in months.values():
        for name in ("income", "expenses", "transfers_in", "transfers_out", "count"):
            setattr(whole, name, getattr(whole, name) + getattr(part, name))
        for category, amount in part.categories.items():
            whole.categories[category] += amount
            whole.category_counts[category] += part.category_counts[category]
    return whole


def totals(db: Session, user_id: int, currency: str, first: date | None = None, last: date | None = None) -> Totals:
    return add_up(totals_by_month(db, user_id, currency, first, last))
