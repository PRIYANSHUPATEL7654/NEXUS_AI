"""Answers questions about money with calculations from the owner's records. Every number comes from here, never from a model."""

import calendar
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import MoneyTransaction, SavingsGoal
from .money_budgets import ALL, budget_statuses, goal_status
from .money_merchants import Merchants
from .money_patterns import (
    compare_months, estimate_month, estimate_next_month, find_repeated, find_unusual, look_back, payments, possible_saving,
)
from .money_periods import Period, month_period
from .money_totals import TRANSFER, ZERO, owned, spending, totals
from .written_dates import HINDI_MONTHS


CALCULATIONS = (
    "spent", "income", "overview", "by_category", "compare", "largest", "budget", "can_save", "repeated", "unusual", "forecast", "goals", "transfers",
    "not_possible",
)
HINDI_CATEGORIES = {
    "Food": "खाना", "Transport": "यात्रा", "Shopping": "खरीदारी", "Bills": "बिल", "Health": "स्वास्थ्य", "Education": "पढ़ाई",
    "Entertainment": "मनोरंजन", "Housing": "घर", "Salary": "वेतन", "Transfer": "ट्रांसफर", "Other": "अन्य", ALL: "सारा खर्च",
}
_STATES = {
    "over": ("over the limit", "सीमा से ऊपर"), "heading_over": ("likely to go over the limit", "सीमा पार होने की संभावना"),
    "nearly_used": ("nearly used up", "लगभग पूरा खर्च"), "fine": ("within the limit", "सीमा के अंदर"),
}
_HINDI_RHYTHMS = {"weekly": "हर हफ्ते", "monthly": "हर महीने", "quarterly": "हर तीन महीने", "yearly": "हर साल"}


def show_money(amount: Decimal, currency: str) -> str:
    """Write an amount as people in its country do: ₹1,20,000 or USD 120,000."""
    whole, part = f"{abs(amount):.2f}".split(".")
    if currency == "INR" and len(whole) > 3:
        whole = re.sub(r"(?<=\d)(?=(?:\d{2})+$)", ",", whole[:-3]) + "," + whole[-3:]
    elif currency != "INR":
        whole = f"{int(whole):,}"
    return f"{'-' if amount < 0 else ''}{'₹' if currency == 'INR' else currency + ' '}{whole}{'' if part == '00' else '.' + part}"


@dataclass
class Answer:
    title: str
    lines: list[str] = field(default_factory=list)
    answered: bool = True


class Calculator:
    """Runs one calculation and writes its result in English or Hindi."""

    def __init__(self, db: Session, user_id: int, currency: str, today: date, hindi: bool):
        self.db, self.user_id, self.currency, self.today, self.hindi = db, user_id, currency, today, hindi

    def run(self, calculation: str, period: Period, category: str | None = None, merchant: str | None = None) -> Answer:
        if merchant and calculation in {"spent", "largest", "overview", "by_category"}:
            return self.merchant(period, merchant)
        return {name: getattr(self, name) for name in CALCULATIONS}[calculation](period, category)

    def say(self, english: str, hindi: str) -> str:
        return hindi if self.hindi else english

    def money(self, amount: Decimal) -> str:
        return show_money(amount, self.currency)

    def category(self, name: str) -> str:
        return HINDI_CATEGORIES[name] if self.hindi else "All spending" if name == ALL else name

    def day(self, value: date) -> str:
        return f"{value.day} {HINDI_MONTHS[value.month - 1][0] if self.hindi else calendar.month_name[value.month]} {value.year}"

    def _title(self, english: str, hindi: str, period: Period | None = None, category: str | None = None) -> str:
        name = self.say(english, hindi) + (f" · {self.category(category)}" if category else "")
        return name + (f" · {self.say(period.english, period.hindi)}" if period else "")

    def _totals(self, period: Period):
        return totals(self.db, self.user_id, self.currency, period.first, period.last)

    def _nothing(self, title: str) -> Answer:
        return Answer(title, [self.say("There are no matching records.", "कोई मिलता हुआ रिकॉर्ड नहीं है।")])

    def _too_short(self, title: str) -> Answer:
        return Answer(title, [self.say(
            "There is not enough history yet. This needs at least 3 finished months with records.",
            "अभी पर्याप्त रिकॉर्ड नहीं हैं। इसके लिए कम से कम 3 पूरे महीनों के रिकॉर्ड चाहिए।",
        )])

    def _categories(self, found) -> list[str]:
        ordered = sorted(found.categories.items(), key=lambda pair: (-pair[1], pair[0]))
        return [f"{self.category(name)}: {self.money(amount)}" for name, amount in ordered]

    def _payment(self, row: MoneyTransaction) -> str:
        return f"{row.description[:120]}: {self.money(row.amount)}, {self.category(row.category)}, {self.day(row.transaction_date)}"

    def _largest(self, conditions: list, limit: int) -> list[str]:
        rows = self.db.scalars(select(MoneyTransaction).where(*conditions).order_by(MoneyTransaction.amount.desc(), MoneyTransaction.id).limit(limit))
        return [self._payment(row) for row in rows]

    def spent(self, period: Period, category: str | None) -> Answer:
        if category == TRANSFER:
            return self.transfers(period, None)
        title = self._title("Spending", "खर्च", period, category)
        found = self._totals(period)
        amount = found.categories.get(category, ZERO) if category else found.expenses
        count = found.category_counts.get(category, 0) if category else sum(found.category_counts.values())
        if not count:
            return self._nothing(title)
        lines = [self.say(
            f"You spent {self.money(amount)} in {count} {'payment' if count == 1 else 'payments'}.",
            f"आपने {count} भुगतान में {self.money(amount)} खर्च किए।",
        )]
        return Answer(title, lines if category else lines + self._categories(found)[:3])

    def by_category(self, period: Period, category: str | None) -> Answer:
        if category:
            return self.spent(period, category)
        title = self._title("Spending by category", "श्रेणी के अनुसार खर्च", period)
        lines = self._categories(self._totals(period))
        return Answer(title, lines) if lines else self._nothing(title)

    def income(self, period: Period, _: str | None) -> Answer:
        title = self._title("Income", "आय", period)
        found = self._totals(period)
        if not found.income:
            return self._nothing(title)
        return Answer(title, [self.say(f"Your recorded income is {self.money(found.income)}.", f"आपकी दर्ज आय {self.money(found.income)} है।")])

    def overview(self, period: Period, category: str | None) -> Answer:
        if category:
            return self.spent(period, category)
        title = self._title("Overview", "सारांश", period)
        found = self._totals(period)
        if not found.count:
            return self._nothing(title)
        rest = self.money(abs(found.net))
        return Answer(title, [
            self.say(f"Income: {self.money(found.income)}", f"आय: {self.money(found.income)}"),
            self.say(f"Spending: {self.money(found.expenses)}", f"खर्च: {self.money(found.expenses)}"),
            self.say(f"Left over: {rest}", f"बचा: {rest}") if found.net >= 0
            else self.say(f"You spent {rest} more than you received.", f"आपने आय से {rest} ज़्यादा खर्च किए।"),
            *self._transfer_lines(found),
        ])

    def _transfer_lines(self, found) -> list[str]:
        if not found.transfers_in and not found.transfers_out:
            return []
        return [self.say(
            f"Transfers, not counted as income or spending: {self.money(found.transfers_out)} out, {self.money(found.transfers_in)} in",
            f"ट्रांसफर (आय या खर्च में नहीं गिने गए): {self.money(found.transfers_out)} गए, {self.money(found.transfers_in)} आए",
        )]

    def transfers(self, period: Period, _: str | None) -> Answer:
        title = self._title("Transfers", "ट्रांसफर", period)
        lines = self._transfer_lines(self._totals(period))
        return Answer(title, lines) if lines else self._nothing(title)

    def _change(self, name: str, before: Decimal, now: Decimal) -> str:
        if before == now:
            return self.say(f"{name} stayed the same at {self.money(now)}.", f"{name}: कोई बदलाव नहीं, {self.money(now)}।")
        rose, difference = now > before, self.money(abs(now - before))
        return self.say(
            f"{name} {'rose' if rose else 'fell'} by {difference}, from {self.money(before)} to {self.money(now)}.",
            f"{name} {difference} {'बढ़ा' if rose else 'घटा'}, {self.money(before)} से {self.money(now)}।",
        )

    def compare(self, period: Period, category: str | None) -> Answer:
        month = period.month or self.today.replace(day=1)
        found = compare_months(self.db, self.user_id, self.currency, month.year, month.month, self.today)
        this, earlier = month_period(month), month_period(found.earlier_first)
        title = self._title(f"{this.english} compared with {earlier.english}", f"{this.hindi} की {earlier.hindi} से तुलना", None, category)
        if not found.now.count or not found.before.count:
            return Answer(title, [self.say(
                "One of the two months has no records, so they cannot be compared.",
                "दोनों में से एक महीने का कोई रिकॉर्ड नहीं है, इसलिए तुलना नहीं हो सकती।",
            )])
        lines = []
        if found.same_days:
            lines.append(self.say(
                f"The month is still running, so the first {found.last.day} days of both months are compared.",
                f"महीना अभी चल रहा है, इसलिए दोनों महीनों के पहले {found.last.day} दिनों की तुलना है।",
            ))
        changes = [item for item in found.changes if category in (None, item.category)]
        if category is None:
            lines.append(self._change(self.say("Spending", "खर्च"), found.before.expenses, found.now.expenses))
        elif not changes:
            amount = found.now.categories.get(category, ZERO)
            lines.append(self._change(self.category(category), amount, amount))
        lines += [self._change(self.category(item.category), item.before, item.now) for item in changes[:4]]
        # The largest payments of the category that grew most show where the difference comes from.
        grown = next((item for item in changes if item.difference > 0), None)
        if grown:
            lines += self._largest([
                *spending(self.user_id, self.currency, found.first, found.last), MoneyTransaction.category == grown.category,
            ], 2)
        return Answer(title, lines)

    def largest(self, period: Period, category: str | None) -> Answer:
        title = self._title("Largest payments", "सबसे बड़े भुगतान", period, category)
        conditions = spending(self.user_id, self.currency, period.first, period.last)
        if category:
            conditions.append(MoneyTransaction.category == category)
        lines = self._largest(conditions, 5)
        return Answer(title, lines) if lines else self._nothing(title)

    def merchant(self, period: Period, name: str) -> Answer:
        title = self._title(f"Payments to “{name}”", f"“{name}” को भुगतान", period)
        conditions = [*owned(self.user_id, self.currency, period.first, period.last), MoneyTransaction.transaction_type == "expense", or_(
            MoneyTransaction.description.icontains(name, autoescape=True), MoneyTransaction.merchant.icontains(name, autoescape=True),
        )]
        amount, count = self.db.execute(select(func.sum(MoneyTransaction.amount), func.count(MoneyTransaction.id)).where(*conditions)).one()
        if not count:
            return self._nothing(title)
        return Answer(title, [self.say(
            f"{count} {'payment' if count == 1 else 'payments'}, {self.money(amount)} in all.", f"{count} भुगतान, कुल {self.money(amount)}।",
        ), *self._largest(conditions, 3)])

    def _range(self, estimate) -> tuple[str, str]:
        if estimate.low == estimate.high:
            return f"about {self.money(estimate.middle)}", f"लगभग {self.money(estimate.middle)}"
        low, high, middle = self.money(estimate.low), self.money(estimate.high), self.money(estimate.middle)
        return f"between {low} and {high}, middle {middle}", f"{low} से {high} के बीच, मध्य {middle}"

    def _range_line(self, name: str, estimate) -> str:
        english, hindi = self._range(estimate)
        return self.say(f"{name}, estimate for the end of the month: {english}.", f"{name}, महीने के अंत का अनुमान: {hindi}।")

    def budget(self, _: Period, category: str | None) -> Answer:
        title = self._title("Budget, this month", "बजट, इस महीने", None, category)
        found = budget_statuses(self.db, self.user_id, self.currency, self.today, category)
        if not found:
            return Answer(title, [self.say("You have not set this budget yet.", "आपने यह बजट अभी तय नहीं किया है।")])
        lines = []
        for item in found:
            name, state = self.category(item.budget.category), self.say(*_STATES[item.state])
            lines.append(self.say(
                f"{name}: {self.money(item.spent)} of {self.money(item.budget.amount)} spent, {state}.",
                f"{name}: {self.money(item.budget.amount)} में से {self.money(item.spent)} खर्च, {state}।",
            ))
            if item.estimate and item.state != "over":
                lines.append(self._range_line(name, item.estimate))
            elif item.pace is not None and item.state == "heading_over":
                lines.append(self.say(f"{name}, at the pace so far: {self.money(item.pace)} by the end of the month.", f"{name}, इसी गति से महीने के अंत तक: {self.money(item.pace)}।"))
        return Answer(title, lines)

    def forecast(self, _: Period, category: str | None) -> Answer:
        title = self._title("Estimate", "अनुमान", None, category)
        now = estimate_month(self.db, self.user_id, self.currency, self.today, category)
        if now is None:
            return self._too_short(title)
        lines = [self._range_line(self.category(category or ALL), now)]
        if category is None:
            later = estimate_next_month(self.db, self.user_id, self.currency, self.today)
            english, hindi = self._range(later)
            lines.append(self.say(f"Next month: {english}.", f"अगला महीना: {hindi}।"))
        lines.append(self.say(
            f"This is taken from your last {len(now.months)} finished months. A month with new or one-time costs will differ.",
            f"यह आपके पिछले {len(now.months)} पूरे महीनों से निकाला गया है। नए या एक बार के खर्च वाले महीने में यह अलग होगा।",
        ))
        return Answer(title, lines)

    def can_save(self, _: Period, __: str | None) -> Answer:
        title = self._title("What you could save each month", "हर महीने कितनी बचत हो सकती है")
        found = possible_saving(self.db, self.user_id, self.currency, self.today)
        if found is None:
            return self._too_short(title)
        return Answer(title, [
            self.say(f"Middle monthly income: {self.money(found.income)}", f"मध्य मासिक आय: {self.money(found.income)}"),
            self.say(f"Middle monthly spending: {self.money(found.expenses)}", f"मध्य मासिक खर्च: {self.money(found.expenses)}"),
            self.say(f"That leaves about {self.money(found.left)} a month.", f"इससे हर महीने लगभग {self.money(found.left)} बचते हैं।") if found.left > 0
            else self.say("Your records show nothing left to save in a middle month.", "रिकॉर्ड के अनुसार एक मध्य महीने में कुछ नहीं बचता।"),
            self.say(f"Taken from your last {len(found.months)} finished months.", f"आपके पिछले {len(found.months)} पूरे महीनों से निकाला गया।"),
        ])

    def repeated(self, _: Period, category: str | None) -> Answer:
        title = self._title("Repeated payments", "बार-बार होने वाले भुगतान", None, category)
        found = find_repeated(
            payments(self.db, self.user_id, self.currency, look_back(self.today), self.today), Merchants(self.db, self.user_id), self.today,
        )
        running = [item for item in found if not item.stopped and category in (None, item.category)]
        if not running:
            return self._nothing(title)
        together = self.money(sum((item.monthly for item in running), ZERO))
        return Answer(title, [self.say(f"Together about {together} a month.", f"कुल मिलाकर लगभग {together} हर महीने।"), *(self.say(
            f"{item.name}: {self.money(item.amount)} {item.rhythm}, next expected {self.day(item.next_expected)}",
            f"{item.name}: {self.money(item.amount)} {_HINDI_RHYTHMS[item.rhythm]}, अगला लगभग {self.day(item.next_expected)}",
        ) for item in running[:8])])

    def unusual(self, period: Period, category: str | None) -> Answer:
        title = self._title("Unusual payments", "असामान्य भुगतान", period, category)
        first, last = period.first or look_back(self.today), min(period.last, self.today)
        found = payments(self.db, self.user_id, self.currency, look_back(first), last)
        regular = {number for item in find_repeated(found, Merchants(self.db, self.user_id), self.today) for number in item.payment_ids}
        unusual = [item for item in find_unusual(found, first, last, regular) if category in (None, item.payment.category)]
        if not unusual:
            return Answer(title, [self.say("No payment stands out.", "कोई भुगतान असामान्य नहीं है।")])
        return Answer(title, [self.say(
            f"{item.payment.description[:120]}: {self.money(item.payment.amount)} on {self.day(item.payment.day)}, "
            f"{item.times} times your usual {item.payment.category} payment of {self.money(item.usual)}",
            f"{item.payment.description[:120]}: {self.money(item.payment.amount)}, {self.day(item.payment.day)}, "
            f"{self.category(item.payment.category)} के आम भुगतान {self.money(item.usual)} का {item.times} गुना",
        ) for item in unusual[:5]])

    def goals(self, _: Period, __: str | None) -> Answer:
        title = self._title("Savings goals", "बचत के लक्ष्य")
        lines = []
        for goal in self.db.scalars(select(SavingsGoal).where(
            SavingsGoal.user_id == self.user_id, SavingsGoal.currency == self.currency,
        ).order_by(SavingsGoal.id)):
            found = goal_status(goal, self.today)
            text = self.say(
                f"{goal.name}: {self.money(goal.saved_amount)} of {self.money(goal.target_amount)} saved",
                f"{goal.name}: {self.money(goal.target_amount)} में से {self.money(goal.saved_amount)} बचाए",
            )
            if found.per_month is not None:
                text += self.say(
                    f", {self.money(found.per_month)} a month needed until {self.day(goal.target_date)}",
                    f", {self.day(goal.target_date)} तक हर महीने {self.money(found.per_month)} चाहिए",
                )
            lines.append(text)
        return Answer(title, lines or [self.say("You have no savings goal yet.", "आपका अभी कोई बचत लक्ष्य नहीं है।")])

    def not_possible(self, *_) -> Answer:
        return Answer(self.say("Nexus cannot answer this from your records.", "Nexus आपके रिकॉर्ड से इसका उत्तर नहीं दे सकता।"), [self.say(
            "You can ask about spending, income, categories, budgets, repeated or unusual payments, savings goals, and estimates for this month. "
            "Nexus gives no investment, loan or tax advice and cannot move money.",
            "आप खर्च, आय, श्रेणियों, बजट, बार-बार होने वाले या असामान्य भुगतान, बचत के लक्ष्य और इस महीने के अनुमान के बारे में पूछ सकते हैं। "
            "Nexus निवेश, कर्ज़ या टैक्स की सलाह नहीं देता और पैसे नहीं भेज सकता।",
        )], False)
