"""Reads a date from text without guessing.

Anything that could mean two dates, such as 03/04/2026, or that has no year
returns nothing, and the owner chooses the date instead.
"""

import calendar
import re
from datetime import date


_HINDI_MONTHS = (
    ("जनवरी",), ("फरवरी", "फ़रवरी"), ("मार्च",), ("अप्रैल",), ("मई",), ("जून",),
    ("जुलाई",), ("अगस्त",), ("सितंबर", "सितम्बर"), ("अक्टूबर", "अक्तूबर"), ("नवंबर", "नवम्बर"), ("दिसंबर", "दिसम्बर"),
)
MONTHS = {
    name.lower(): number
    for number in range(1, 13)
    for name in (calendar.month_name[number], calendar.month_abbr[number], *_HINDI_MONTHS[number - 1])
} | {"sept": 9}
_MONTH = "|".join(sorted(map(re.escape, MONTHS), key=len, reverse=True))
MONTH_WORD = re.compile(rf"(?<!\w)(?:{_MONTH})(?!\w)", re.IGNORECASE)
_DAY = r"(?<![\d.,/-])(?P<day>\d{1,2})(?:st|nd|rd|th)?"
_YEAR = r"(?P<year>\d{4})(?!\d)"
_PATTERNS = (
    re.compile(rf"{_DAY}\s*(?:of\s+)?(?P<month>{_MONTH})\.?,?\s*{_YEAR}", re.IGNORECASE),
    re.compile(rf"(?<!\w)(?P<month>{_MONTH})\.?\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?,?\s+{_YEAR}", re.IGNORECASE),
    re.compile(r"(?<!\d)(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})(?!\d)"),
)
# Any date a person would recognise, also without a day or a year.
WRITTEN_DATE = re.compile(
    rf"(?<![\d.,/-])(?:\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_MONTH})(?!\w)(?:,?\s+\d{{4}}(?!\d))?"
    rf"|(?:{_MONTH})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?!\d)(?:,?\s+\d{{4}}(?!\d))?"
    rf"|(?:{_MONTH})\s+\d{{4}}(?!\d)"
    r"|\d{4}-\d{2}-\d{2}(?!\d)|\d{1,2}([/.-])\d{1,2}\1\d{4}(?!\d))",
    re.IGNORECASE,
)
# Words directly before or after a date that make it a deadline.
_LIMIT_BEFORE = re.compile(
    r"\b(?:by|before|until|till|due(?:\s+(?:on|by))?|(?:no|not)\s+later\s+than|expires?\s+on"
    r"|(?:deadline|last\s+da(?:te|y))\b[^.!?]{0,60}?(?:is|:))\s+(?:the\s+)?(?:\w+day,?\s+)?$"
    r"|(?:अंतिम|आखिरी|आख़िरी)\s+(?:तिथि|तारीख|तारीख़)\s*:?\s*$",
    re.IGNORECASE,
)
# The day a shop closes is not a deadline. The day its registration closes is one.
_LAST_CHANCE = re.compile(
    r"\b(?:registrations?|applications?|entr(?:y|ies)|names|bookings?|enrol?lments?|admissions?|nominations?|submissions?|offers?|orders?|sales?|polls?|voting)\b"
    r"[^.!?]{0,40}\b(?:closes?|ends?)\s+on\s+(?:the\s+)?(?:\w+day,?\s+)?$",
    re.IGNORECASE,
)
_EVENT_BEFORE = re.compile(
    r"\b(?:opens?|closes?|starts?|begins?|ends?|takes?\s+place|held)\s+(?:again\s+)?on\s+(?:the\s+)?(?:\w+day,?\s+)?$", re.IGNORECASE,
)
_LIMIT_AFTER = re.compile(r"\s+(?:तक|से\s+पहले)(?!\w)")
_RANGE_START = re.compile(r"\b(?:from|between)\b|\sसे\s", re.IGNORECASE)
_PAST = re.compile(r"\b(?:was|were|had)\b|(?<!\w)(?:था|थी|थे)(?!\w)", re.IGNORECASE)
_DUTY = re.compile(r"\b(?:must|should|shall|has to|have to|needs? to|please)\b", re.IGNORECASE)
_NUMBERS_ONLY = re.compile(r"(?<![\d/.-])(\d{1,2})([/.-])(\d{1,2})\2(\d{4})(?!\d)")


def read_date(text: str) -> date | None:
    """Return the date only when the text holds exactly one, and it is clear."""
    found: set[date | None] = set()
    for pattern in _PATTERNS:
        for match in pattern.finditer(text):
            month = match["month"].lower()
            found.add(_make(int(match["year"]), MONTHS.get(month) or int(month), int(match["day"])))
    for match in _NUMBERS_ONLY.finditer(text):
        first, second, year = int(match[1]), int(match[3]), int(match[4])
        # Day first in most countries, month first in some. Only one order may be possible.
        orders = {_make(year, second, first), _make(year, first, second)} - {None}
        found.add(orders.pop() if len(orders) == 1 else None)
    return found.pop() if len(found) == 1 else None


def deadlines_in(sentence: str) -> list[str]:
    """Return the dates in a sentence by which something has to happen."""
    if _PAST.search(sentence) and not _DUTY.search(sentence):
        return []
    found = []
    for match in WRITTEN_DATE.finditer(sentence):
        before, after = sentence[:match.start()], sentence[match.end():]
        # "From 3 May until 9 May" says how long something lasts.
        until = re.search(r"\b(?:until|till)\s+$", before, re.IGNORECASE) or re.match(r"\s+तक", after)
        if until and WRITTEN_DATE.search(before) and _RANGE_START.search(before):
            continue
        if _LIMIT_BEFORE.search(before) or _LAST_CHANCE.search(before) or _LIMIT_AFTER.match(after):
            found.append(match.group())
    return found


def events_in(sentence: str) -> list[str]:
    """Return the dates on which something only starts, ends or takes place."""
    limits = deadlines_in(sentence)
    return [
        match.group() for match in WRITTEN_DATE.finditer(sentence)
        if _EVENT_BEFORE.search(sentence[:match.start()]) and match.group() not in limits
    ]


def _make(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None
