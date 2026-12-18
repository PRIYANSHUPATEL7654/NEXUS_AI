"""Finds repeated payments, unusual amounts and changes, and estimates the rest of a month. Plain arithmetic, no AI."""

from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import MoneyTransaction
from .money_merchants import Merchants, merchant_key
from .money_totals import ZERO, Totals, month_before, month_range, spending, totals, totals_by_month


# Days between two payments that belong together.
RHYTHMS = {"weekly": (6, 8), "monthly": (26, 35), "quarterly": (85, 97), "yearly": (355, 375)}
PER_MONTH = {"weekly": Decimal(52) / 12, "monthly": Decimal(1), "quarterly": Decimal(1) / 3, "yearly": Decimal(1) / 12}
# A payment that is later than this many days after the expected day has stopped.
LATE_DAYS = {"weekly": 7, "monthly": 10, "quarterly": 21, "yearly": 45}
FEWEST_PAYMENTS = 3
SIMILAR_AMOUNT = Decimal("0.25")
FEWEST_EARLIER = 5
UNUSUAL_TIMES = 3
FEWEST_MONTHS = 3
MOST_MONTHS = 6
CENT = Decimal("0.01")


def cents(value: Decimal) -> Decimal:
    return Decimal(value).quantize(CENT, ROUND_HALF_UP)


@dataclass(frozen=True)
class Payment:
    id: int
    day: date
    description: str
    amount: Decimal
    category: str
    key: str


def payments(db: Session, user_id: int, currency: str, first: date, last: date) -> list[Payment]:
    """Return spending without transfers, oldest first."""
    rows = db.scalars(select(MoneyTransaction).where(*spending(user_id, currency, first, last)).order_by(
        MoneyTransaction.transaction_date, MoneyTransaction.id,
    ))
    return [Payment(row.id, row.transaction_date, row.description, row.amount, row.category, merchant_key(row.merchant or row.description)) for row in rows]


def look_back(day: date) -> date:
    """Three yearly payments need a little more than two years of records."""
    return month_before(day, 26)


@dataclass(frozen=True)
class Repeated:
    key: str
    name: str
    category: str
    rhythm: str
    amount: Decimal
    monthly: Decimal
    last_paid: date
    next_expected: date
    stopped: bool
    confirmed: bool
    payment_ids: tuple[int, ...]


def _next_day(day: date, rhythm: str) -> date:
    if rhythm == "weekly":
        return day + timedelta(7)
    later = month_before(day, -{"monthly": 1, "quarterly": 3, "yearly": 12}[rhythm])
    return later.replace(day=min(day.day, monthrange(later.year, later.month)[1]))


def _rhythm(days: list[date]) -> str | None:
    gaps = [(later - earlier).days for earlier, later in zip(days, days[1:])]
    return next((name for name, (low, high) in RHYTHMS.items() if all(low <= gap <= high for gap in gaps)), None)


def find_repeated(found: list[Payment], merchants: Merchants, today: date) -> list[Repeated]:
    """A payment repeats when the same name is paid a similar amount in a regular rhythm, at least three times."""
    groups: dict[str, list[Payment]] = defaultdict(list)
    for payment in found:
        if payment.key and payment.day <= today:
            groups[payment.key].append(payment)
    repeated = []
    for key, group in groups.items():
        decision = merchants.find(key, "repeats")
        if decision is not None and decision.repeats is False:
            continue
        middle = median(payment.amount for payment in group)
        similar = [payment for payment in group if abs(payment.amount - middle) <= middle * SIMILAR_AMOUNT]
        # An older break does not matter, so only the latest regular run counts.
        for start in range(len(similar) - FEWEST_PAYMENTS + 1):
            run = similar[start:]
            rhythm = _rhythm([payment.day for payment in run])
            if rhythm:
                last = run[-1]
                expected = _next_day(last.day, rhythm)
                repeated.append(Repeated(
                    key, decision.name if decision else key, last.category, rhythm, last.amount, cents(last.amount * PER_MONTH[rhythm]),
                    last.day, expected, (today - expected).days > LATE_DAYS[rhythm], bool(decision), tuple(payment.id for payment in run),
                ))
                break
    return sorted(repeated, key=lambda item: (item.stopped, -item.monthly, item.key))


@dataclass(frozen=True)
class Unusual:
    payment: Payment
    usual: Decimal
    times: Decimal


def find_unusual(found: list[Payment], first: date, last: date, known: set[int]) -> list[Unusual]:
    """Compare each payment with the earlier ones of its category. Regular payments such as rent are left out."""
    earlier: dict[str, list[Decimal]] = defaultdict(list)
    unusual = []
    for payment in found:
        before = earlier[payment.category]
        if first <= payment.day <= last and payment.id not in known and len(before) >= FEWEST_EARLIER:
            usual = median(before)
            if payment.amount > usual * UNUSUAL_TIMES:
                unusual.append(Unusual(payment, cents(usual), (payment.amount / usual).quantize(Decimal("0.1"), ROUND_HALF_UP)))
        before.append(payment.amount)
    return sorted(unusual, key=lambda item: -item.payment.amount)


@dataclass(frozen=True)
class Change:
    category: str
    before: Decimal
    now: Decimal

    @property
    def difference(self) -> Decimal:
        return self.now - self.before


@dataclass(frozen=True)
class Comparison:
    first: date
    last: date
    earlier_first: date
    earlier_last: date
    now: Totals
    before: Totals
    changes: list[Change]
    same_days: bool


def compare_months(db: Session, user_id: int, currency: str, year: int, month: int, today: date) -> Comparison:
    """Compare a month with the one before it. A running month is compared with the same days of the earlier one."""
    first, last = month_range(year, month)
    earlier_first = month_before(first)
    earlier_last = first - timedelta(1)
    running = first <= today < last
    if running:
        last = today
        earlier_last = min(earlier_last, earlier_first + timedelta(today.day - 1))
    now, before = (totals(db, user_id, currency, *days) for days in ((first, last), (earlier_first, earlier_last)))
    changes = [Change(name, before.categories.get(name, ZERO), now.categories.get(name, ZERO)) for name in {*now.categories, *before.categories}]
    changes = sorted((item for item in changes if item.difference), key=lambda item: (-abs(item.difference), item.category))
    return Comparison(first, last, earlier_first, earlier_last, now, before, changes, running)


def full_months(db: Session, user_id: int, currency: str, today: date) -> dict[str, Totals]:
    """Return the last finished months with records. The very first month is left out when its records start late."""
    found = totals_by_month(db, user_id, currency, None, today.replace(day=1) - timedelta(1))
    start = db.scalar(select(MoneyTransaction.transaction_date).where(
        MoneyTransaction.user_id == user_id, MoneyTransaction.currency == currency.upper(),
    ).order_by(MoneyTransaction.transaction_date).limit(1))
    if start and start.day > 5:
        found.pop(start.strftime("%Y-%m"), None)
    oldest = month_before(today, MOST_MONTHS).strftime("%Y-%m")
    return {name: part for name, part in found.items() if name >= oldest}


@dataclass(frozen=True)
class Estimate:
    """A range from the lowest to the highest finished month, with the middle one."""

    low: Decimal
    middle: Decimal
    high: Decimal
    months: list[str]


def _range(values: list[Decimal], months: list[str], start: Decimal = ZERO) -> Estimate:
    return Estimate(cents(start + min(values)), cents(start + median(values)), cents(start + max(values)), months)


def estimate_month(db: Session, user_id: int, currency: str, today: date, category: str | None = None) -> Estimate | None:
    """Estimate this month's spending: what is spent so far, plus what finished months still spent after this day."""
    months = list(full_months(db, user_id, currency, today))
    if len(months) < FEWEST_MONTHS:
        return None

    def spent(first: date, last: date) -> Decimal:
        found = totals(db, user_id, currency, first, last)
        return found.categories.get(category, ZERO) if category else found.expenses

    rest = []
    for name in months:
        first, last = month_range(int(name[:4]), int(name[5:]))
        after = first + timedelta(today.day)
        rest.append(spent(after, last) if after <= last else ZERO)
    return _range(rest, months, spent(today.replace(day=1), today))


def estimate_next_month(db: Session, user_id: int, currency: str, today: date) -> Estimate | None:
    found = full_months(db, user_id, currency, today)
    return _range([part.expenses for part in found.values()], list(found)) if len(found) >= FEWEST_MONTHS else None


@dataclass(frozen=True)
class Saving:
    income: Decimal
    expenses: Decimal
    months: list[str]

    @property
    def left(self) -> Decimal:
        return self.income - self.expenses


def possible_saving(db: Session, user_id: int, currency: str, today: date) -> Saving | None:
    """The middle monthly income minus the middle monthly spending of finished months."""
    found = full_months(db, user_id, currency, today)
    if len(found) < FEWEST_MONTHS:
        return None
    return Saving(cents(median(part.income for part in found.values())), cents(median(part.expenses for part in found.values())), list(found))


def rising(months: dict[str, Totals]) -> list[tuple[str, list[Decimal]]]:
    """Categories that grew in each of the last three finished months, by a fifth or more in all."""
    last = list(months.values())[-FEWEST_MONTHS:]
    if len(last) < FEWEST_MONTHS:
        return []
    found = []
    for category in sorted({name for part in last for name in part.categories}):
        values = [part.categories.get(category, ZERO) for part in last]
        if 0 < values[0] < values[1] < values[2] and values[2] >= values[0] * Decimal("1.2"):
            found.append((category, values))
    return found
