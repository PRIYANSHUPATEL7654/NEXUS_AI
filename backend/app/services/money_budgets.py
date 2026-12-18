"""Compares this month's spending with the owner's limits, and works out what a savings goal still needs."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import MoneyBudget, SavingsGoal
from .money_patterns import CENT, Estimate, cents, estimate_month
from .money_totals import ZERO, month_range, totals


ALL = "All"
WARN_AT = Decimal("0.8")
# In the first week the pace of a month is mostly chance.
PACE_FROM_DAY = 8


@dataclass(frozen=True)
class BudgetStatus:
    budget: MoneyBudget
    spent: Decimal
    state: str
    estimate: Estimate | None
    pace: Decimal | None

    @property
    def remaining(self) -> Decimal:
        return self.budget.amount - self.spent

    @property
    def percent(self) -> int:
        return int(self.spent * 100 / self.budget.amount)


def _state(budget: MoneyBudget, spent: Decimal, likely: Decimal | None) -> str:
    if spent > budget.amount:
        return "over"
    if likely is not None and likely > budget.amount:
        return "heading_over"
    return "nearly_used" if spent >= budget.amount * WARN_AT else "fine"


def budget_statuses(db: Session, user_id: int, currency: str, today: date, category: str | None = None) -> list[BudgetStatus]:
    """Return each limit with what is spent this month, the limit for all spending first."""
    statement = select(MoneyBudget).where(MoneyBudget.user_id == user_id, MoneyBudget.currency == currency.upper())
    if category:
        statement = statement.where(MoneyBudget.category == category)
    budgets = sorted(db.scalars(statement), key=lambda item: (item.category != ALL, item.category))
    found = totals(db, user_id, currency, *month_range(today.year, today.month)) if budgets else None
    statuses = []
    for budget in budgets:
        spent = found.expenses if budget.category == ALL else found.categories.get(budget.category, ZERO)
        estimate = pace = None
        if today.day >= PACE_FROM_DAY:
            estimate = estimate_month(db, user_id, currency, today, None if budget.category == ALL else budget.category)
            if estimate is None:
                pace = cents(spent / today.day * monthrange(today.year, today.month)[1])
        statuses.append(BudgetStatus(budget, spent, _state(budget, spent, estimate.middle if estimate else pace), estimate, pace))
    return statuses


@dataclass(frozen=True)
class GoalStatus:
    remaining: Decimal
    percent: int
    months_left: int | None
    per_month: Decimal | None


def goal_status(goal: SavingsGoal, today: date) -> GoalStatus:
    remaining = max(ZERO, goal.target_amount - goal.saved_amount)
    percent = min(100, int(goal.saved_amount * 100 / goal.target_amount))
    if goal.target_date is None or remaining == 0:
        return GoalStatus(remaining, percent, None, None)
    if goal.target_date < today:
        return GoalStatus(remaining, percent, 0, None)
    # This month still counts, so a goal for the same month has one month left.
    months = (goal.target_date.year - today.year) * 12 + goal.target_date.month - today.month + 1
    return GoalStatus(remaining, percent, months, (remaining / months).quantize(CENT, ROUND_UP))
