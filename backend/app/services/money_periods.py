"""Reads the period and the category from the words of a question about money, in English and Hindi."""

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

from .money_totals import month_before, month_range
from .written_dates import HINDI_MONTHS, MONTHS


# Words that name a category directly. Everything else is left to the model.
_CATEGORY_WORDS = {
    "Food": r"food|eating|meals?|grocer(?:y|ies)|खाना|खाने|भोजन|राशन",
    "Transport": r"transport|travel(?:ling)?|commut(?:e|ing)|cabs?|taxis?|fuel|petrol|यात्रा|सफर|सफ़र|आने-जाने",
    "Shopping": r"shopping|खरीदारी|शॉपिंग", "Bills": r"bills?|electricity|बिल|बिलों|बिजली",
    "Health": r"health|medical|medicines?|doctors?|स्वास्थ्य|इलाज|दवा|दवाई|दवाइयों",
    "Education": r"education|stud(?:y|ies)|courses?|पढ़ाई|शिक्षा", "Entertainment": r"entertainment|movies?|मनोरंजन|फिल्मों|फ़िल्मों",
    "Housing": r"housing|rent|किराया|किराये|किराए",
}
_CATEGORY = {name: re.compile(rf"(?<!\w)(?:{words})(?!\w)", re.IGNORECASE) for name, words in _CATEGORY_WORDS.items()}

_COUNTED = re.compile(r"(?:last|past|previous|पिछले)\s+(\d{1,3})\s+(days?|weeks?|months?|दिनों?|दिन|हफ्तों?|हफ़्तों?|हफ्ते|महीनों?|महीने)", re.IGNORECASE)
_NAMED_MONTH = re.compile(
    rf"(?<!\w)(?P<month>{'|'.join(sorted(map(re.escape, MONTHS), key=len, reverse=True))})(?!\w)(?:,?\s+(?P<year>\d{{4}}))?", re.IGNORECASE,
)
_PERIODS = (
    ("today", r"today|आज"), ("yesterday", r"yesterday|कल"), ("last_week", r"(?:last|previous|past)\s+week|पिछले\s+(?:हफ्ते|हफ़्ते|सप्ताह)"),
    ("this_week", r"this\s+week|इस\s+(?:हफ्ते|हफ़्ते|सप्ताह)"), ("last_month", r"(?:last|previous|past)\s+month|पिछले\s+(?:महीने|माह)"),
    ("this_month", r"this\s+month|इस\s+(?:महीने|माह)"), ("last_year", r"(?:last|previous|past)\s+year|पिछले\s+(?:साल|वर्ष)"),
    ("this_year", r"this\s+year|इस\s+(?:साल|वर्ष)"), ("all_time", r"ever|all\s+time|overall|in\s+total|so\s+far|अब\s+तक|कुल\s+मिलाकर"),
)
_PERIOD = [(name, re.compile(rf"(?<!\w)(?:{words})(?!\w)", re.IGNORECASE)) for name, words in _PERIODS]
_YEAR = re.compile(r"(?<!\d)(20\d{2})(?!\d)")
_MONTH_NAME = '|'.join(sorted(map(re.escape, MONTHS), key=len, reverse=True))
# "Compared to last month" names the month to compare with, not the month asked about.
BASELINE = re.compile(
    rf"\b(?:compared\s+(?:to|with)|than|versus|vs\.?|against)\s+(?:in\s+|the\s+)?(?P<english>(?:last|previous|past)\s+(?:month|week|year)|(?:{_MONTH_NAME})(?:,?\s+\d{{4}})?)(?!\w)"
    rf"|(?<!\w)(?P<hindi>पिछले\s+(?:महीने|माह|साल|हफ्ते|हफ़्ते)|(?:{_MONTH_NAME}))\s+(?:से\s+(?:ज़्यादा|ज्यादा|अधिक|कम)|की\s+तुलना|के\s+मुकाबले|के\s+मुक़ाबले)",
    re.IGNORECASE,
)
# A period that cannot be worked out is refused, so that no other period is shown in its place.
_OTHER_PERIOD = re.compile(
    r"(?<!\w)(?:quarter|weekends?|mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|saturdays?|sundays?|diwali|christmas|holi|decade"
    r"|तिमाही|दिवाली|होली)(?!\w)", re.IGNORECASE,
)


@dataclass(frozen=True)
class Period:
    first: date | None
    last: date
    english: str
    hindi: str
    month: date | None = None


def month_period(first: date) -> Period:
    return Period(
        first, month_range(first.year, first.month)[1], f"{calendar.month_name[first.month]} {first.year}",
        f"{HINDI_MONTHS[first.month - 1][0]} {first.year}", first,
    )


def _year(number: int) -> Period:
    return Period(date(number, 1, 1), date(number, 12, 31), str(number), str(number))


def _counted(number: int, unit: str, today: date) -> Period | None:
    if not number:
        return None
    if unit.startswith(("month", "मही")):
        # Finished months only, so every one of them counts in full.
        return Period(
            month_before(today, number), today.replace(day=1) - timedelta(1),
            f"the last {number} finished months", f"पिछले {number} पूरे महीने",
        )
    length = number * (7 if unit.startswith(("week", "ह")) else 1)
    return Period(today - timedelta(length - 1), today, f"the last {length} days", f"पिछले {length} दिन")


def read_period(question: str, today: date) -> Period | None:
    """Read the period from the words of a question. Without any, this month is meant.

    A comparison is always with the month before, so another base is refused.
    """
    base = BASELINE.search(question)
    if base:
        asked = _read_period(question[:base.start()] + " " + question[base.end():], today)
        earlier = _read_period(base["english"] or base["hindi"], today)
        fits = asked and asked.month and earlier and earlier.month == month_before(asked.month)
        return asked if fits else None
    return _read_period(question, today)


def _read_period(question: str, today: date) -> Period | None:
    counted = _COUNTED.search(question)
    if counted:
        return _counted(int(counted[1]), counted[2].lower(), today)
    for match in _NAMED_MONTH.finditer(question):
        name, year = match["month"].lower(), match["year"]
        # "May I ask" does not name a month.
        if name == "may" and not year and not re.search(r"\b(?:in|of|for|during|last|since|and|than)\s+$", question[:match.start()], re.IGNORECASE):
            continue
        month = MONTHS[name]
        chosen = int(year) if year else today.year if month <= today.month else today.year - 1
        return month_period(date(chosen, month, 1)) if 1970 <= chosen <= 2200 else None
    if _OTHER_PERIOD.search(question):
        return None
    name = next((name for name, pattern in _PERIOD if pattern.search(question)), None)
    year = _YEAR.search(question)
    if name is None and year:
        return _year(int(year[1]))
    monday = today - timedelta(today.weekday())
    return {
        "today": lambda: Period(today, today, "today", "आज"),
        "yesterday": lambda: Period(today - timedelta(1), today - timedelta(1), "yesterday", "कल"),
        "this_week": lambda: Period(monday, today, "this week", "इस हफ्ते"),
        "last_week": lambda: Period(monday - timedelta(7), monday - timedelta(1), "last week", "पिछले हफ्ते"),
        "last_month": lambda: month_period(month_before(today)),
        "this_year": lambda: _year(today.year),
        "last_year": lambda: _year(today.year - 1),
        "all_time": lambda: Period(None, date(2200, 12, 31), "all your records", "आपके सारे रिकॉर्ड"),
    }.get(name, lambda: month_period(today.replace(day=1)))()


def named_category(question: str) -> str | None:
    found = [name for name, pattern in _CATEGORY.items() if pattern.search(question)]
    return found[0] if len(found) == 1 else None
