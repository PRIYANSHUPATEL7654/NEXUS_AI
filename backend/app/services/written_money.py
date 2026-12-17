"""Reads dates, amounts and the direction of money from short notes and bank lines.

Everything that stays unclear is reported as a warning, so a wrong guess is seen before it is saved.
"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from .written_dates import MONTHS


# One crore. A larger amount is more often a reference number than a payment.
LARGE_AMOUNT = Decimal("10000000")
MAX_AMOUNT = Decimal("999999999999.99")
HINDI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

_MONTH = "|".join(sorted(map(re.escape, MONTHS), key=len, reverse=True))
_END = r"(?![^\W\d_])"
# "Dec 2100" names an amount, not a year.
_YEAR = r"(?:19[7-9]|20[0-4])\d(?!\d)"
WRITTEN_DAY = re.compile(
    r"(?<![\w/.-])(?:"
    r"(?P<iso_year>\d{4})[-/.](?P<iso_month>\d{1,2})[-/.](?P<iso_day>\d{1,2})"
    r"|(?P<first>\d{1,2})(?P<mark>[-/.])(?P<second>\d{1,2})(?P=mark)(?P<year>\d{4}|\d{2})"
    rf"|(?P<day>\d{{1,2}})(?:st|nd|rd|th)?[\s-]*(?:of\s+)?(?P<month>{_MONTH})\.?{_END}(?:[\s,-]*(?P<named_year>{_YEAR}|'?\d{{2}}(?=[\s.,;:/-]|$)))?"
    rf"|(?P<month2>{_MONTH})\.?\s+(?P<day2>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(?P<named_year2>{_YEAR}))?"
    r"|(?P<short_day>\d{1,2})/(?P<short_month>\d{1,2})"
    r")(?![\d/]|[.,-]\d)",
    re.IGNORECASE,
)
_YESTERDAY = re.compile(r"\byesterday\b|(?<!\w)कल(?!\w)", re.IGNORECASE)
_TODAY = re.compile(r"\btoday\b|(?<!\w)आज(?!\w)", re.IGNORECASE)


@dataclass(frozen=True)
class ReadDay:
    day: date | None
    text: str = ""
    warnings: list[str] = field(default_factory=list)


def _day(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _full_year(text: str) -> int:
    digits = text.strip("'")
    return int(digits) if len(digits) == 4 else 2000 + int(digits)


def _without_year(month: int, day: int, today: date) -> ReadDay | None:
    """A day without a year is the last one that has passed, because money notes look back."""
    for year in range(today.year, today.year - 5, -1):
        found = _day(year, month, day)
        if found and found <= today:
            warnings = [] if year == today.year else [f"No year was written; {year} was proposed"]
            return ReadDay(found, warnings=warnings)
    return None


def day_order(text: str) -> str | None:
    """Say whether a numeric date can only be day first or only month first."""
    match = WRITTEN_DAY.search(text)
    if not match or not match["first"]:
        return None
    first, second = int(match["first"]), int(match["second"])
    return "day" if first > 12 >= second else "month" if second > 12 >= first else None


def read_day(text: str, today: date, month_first: bool = False) -> ReadDay:
    """Find the first date in a text. The day comes before the month unless the file shows otherwise."""
    text = text.translate(HINDI_DIGITS)
    for match in WRITTEN_DAY.finditer(text):
        if match["iso_year"]:
            found = ReadDay(_day(int(match["iso_year"]), int(match["iso_month"]), int(match["iso_day"])))
        elif match["first"]:
            first, second, year = int(match["first"]), int(match["second"]), _full_year(match["year"])
            order = (second, first) if not month_first else (first, second)
            found = ReadDay(_day(year, *order))
            if found.day is None:
                found = ReadDay(_day(year, *reversed(order)), warnings=["The month and the day were written the other way round; check the date"])
        elif match["short_day"]:
            found = _without_year(int(match["short_month"]), int(match["short_day"]), today) or ReadDay(None)
        else:
            month, day = MONTHS[(match["month"] or match["month2"]).lower()], int(match["day"] or match["day2"])
            year = match["named_year"] or match["named_year2"]
            found = ReadDay(_day(_full_year(year), month, day)) if year else _without_year(month, day, today) or ReadDay(None)
        if found.day is None or not 1970 <= found.day.year <= 2200:
            continue
        warnings = list(found.warnings)
        if found.day > today:
            warnings.append("This date is in the future")
        return ReadDay(found.day, match.group(0), warnings)
    if _YESTERDAY.search(text):
        return ReadDay(today - timedelta(days=1), "yesterday")
    return ReadDay(today, "today") if _TODAY.search(text) else ReadDay(None)


_NUMBER = r"(?:\d{1,3}(?:,\d{2,3})*,\d{3}|\d+)(?:\.\d+)?"
MULTIPLIERS = {
    **dict.fromkeys(("lakh", "lakhs", "lac", "lacs", "लाख"), 100_000), **dict.fromkeys(("crore", "crores", "करोड़", "करोड"), 10_000_000),
    **dict.fromkeys(("k", "thousand", "hazar", "hazaar", "हज़ार", "हजार"), 1_000),
}
_TIMES = rf"(?:\s*(?P<times>{'|'.join(sorted(MULTIPLIERS, key=len, reverse=True))})(?![^\W_]))?"
CURRENCIES = {
    "₹": {"INR"}, "rs": {"INR", "PKR", "LKR", "NPR", "MUR"}, "inr": {"INR"}, "rupee": {"INR", "PKR", "LKR", "NPR", "MUR"}, "रु": {"INR", "NPR"},
    "$": {"USD", "AUD", "CAD", "SGD", "NZD", "HKD"}, "usd": {"USD"}, "dollar": {"USD", "AUD", "CAD", "SGD", "NZD", "HKD"},
    "€": {"EUR"}, "eur": {"EUR"}, "euro": {"EUR"}, "£": {"GBP"}, "gbp": {"GBP"}, "¥": {"JPY", "CNY"}, "jpy": {"JPY"}, "aed": {"AED"}, "sgd": {"SGD"},
    "aud": {"AUD"}, "cad": {"CAD"},
}
_SIGN = r"(?:₹|\$|€|£|¥|(?<![^\W\d_])(?:rs|inr|usd|eur|gbp|jpy|aed|sgd|aud|cad)(?![^\W\d_])\.?|रु\.?)"
_NAME = r"(?:(?:rupees?|rs|inr|dollars?|usd|euros?|eur|gbp|aed|sgd|aud|cad|रुपये|रुपए|रुपया|रु)(?![^\W_])|₹|€|£|/-)"
AMOUNT = re.compile(
    rf"(?:(?P<before>{_SIGN})\s*[-+]?\s*|(?<![\w.,*])[-+]?)(?P<number>{_NUMBER}){_TIMES}"
    rf"(?:\s*(?P<after>{_NAME})(?!\s*\d))?(?![.,]?\d)(?:\s*(?P<side>dr|cr)(?![^\W_]))?",
    re.IGNORECASE,
)
# Numbers that name something and are never a payment.
_NOT_AMOUNTS = re.compile(
    r"\d{1,2}:\d{2}(?::\d{2})?(?:\s*[ap]\.?m\b\.?)?"
    r"|\d+(?:\.\d+)?\s*%"
    r"|(?<![\w.,])\d{9,}(?![\d.,])"
    r"|\b[x*]+\d{2,}\b|[*]+\d{2,}"
    r"|\d+(?:\.\d+)?\s*(?:kg|kgs|gm?|grams?|ml|l|lit(?:re|er)s?|km|kms|pcs?|pieces?|tickets?|people|persons?|days?|weeks?|months?|years?|hours?|hrs?|min(?:ute)?s?|gb)\b"
    rf"|(?<!\w)(?:{_MONTH})\.?[\s'-]*{_YEAR}"
    r"|(?:\b(?:a/?c|acct|account|ref(?:erence)?|txn|utr|rrn|id|no|number|ending|phone|pin)\b|#)"
    r"[\s.:#-]*(?:(?:no|number|id|ending|with|in)\b[\s.:#-]*)*[a-z]{0,4}\d[\d-]*(?![\d.,]*\.\d)",
    re.IGNORECASE,
)
_BALANCE = re.compile(
    r"\b(?:(?:avl|avbl|available|closing|opening|current|remaining)\.?\s+)?(?:bal(?:ance)?|limit)\b[\s.:=-]*(?:is\s+|of\s+)?$|(?:शेष|बैलेंस)\s*:?\s*$", re.IGNORECASE,
)
_YEAR_WORD = re.compile(r"\b(?:year|since|fy|session|class\s+of|in|model)\s*$", re.IGNORECASE)
# These lines report a total. They are not payments.
STATEMENT_LINE = re.compile(
    r"^\W*(?:(?:opening|closing|available|avl|current|previous)\s+(?:bal(?:ance)?)\b|bal(?:ance)?\s+(?:b/?f|c/?f|brought|carried)\b"
    r"|(?:brought|carried)\s+forward\b|(?:grand\s+|sub\s*)?total\W*(?:debits?|credits?|withdrawals?|deposits?)?\W*(?=[\d₹]|rs|inr|$)"
    r"|(?:आरंभिक|अंतिम|प्रारंभिक)\s+(?:शेष|बैलेंस))",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ReadAmount:
    amount: Decimal | None
    problem: str = ""
    side: str | None = None
    warnings: list[str] = field(default_factory=list)


def tidy_amount(number: str, times: str | None = None) -> Decimal | None:
    """Return a positive amount with two decimals, or nothing when it cannot be stored exactly."""
    try:
        value = Decimal(number.replace(",", ""))
    except InvalidOperation:
        return None
    if times:
        value *= MULTIPLIERS[times.lower()]
    value = value.quantize(Decimal("0.01")) if value <= MAX_AMOUNT else value
    return value if 0 < value <= MAX_AMOUNT else None


def currencies_of(sign: str) -> set[str]:
    name = sign.lower().rstrip(".")
    for start in ("rupee", "dollar", "euro", "रु"):
        if name.startswith(start):
            return CURRENCIES[start]
    return CURRENCIES["rs"] if name == "/-" else CURRENCIES[name]


def amount_warnings(amount: Decimal) -> list[str]:
    return ["This amount is unusually large; it may be a reference number"] if amount >= LARGE_AMOUNT else []


def without_numbers(text: str) -> str:
    """Remove dates, amounts and reference numbers, so only the words of an entry are left."""
    text = _NOT_AMOUNTS.sub(" ", WRITTEN_DAY.sub(" ", text.translate(HINDI_DIGITS)))
    return re.sub(r"[\d_]+", " ", AMOUNT.sub(" ", text))


def read_amount(text: str, day_text: str, currency: str) -> ReadAmount:
    """Find the one amount of an entry. When several fit, propose one and say so."""
    text = text.translate(HINDI_DIGITS)
    if day_text:
        text = text.replace(day_text, " ", 1)
    text = _NOT_AMOUNTS.sub(lambda match: " " * len(match.group(0)), WRITTEN_DAY.sub(" ", text))
    found: list[tuple[Decimal, bool, bool, str | None, bool]] = []
    foreign = too_large = False
    for match in AMOUNT.finditer(text):
        number, sign = match["number"], match["before"] or match["after"]
        before = text[:match.start()]
        if _BALANCE.search(before):
            continue
        value = tidy_amount(number, match["times"])
        if value is None:
            too_large = too_large or Decimal(number.replace(",", "")) > 0
            continue
        if sign and currency not in currencies_of(sign):
            foreign = True
            continue
        looks_like_year = not sign and number.isdigit() and 1900 <= int(number) <= 2100 and bool(_YEAR_WORD.search(before))
        side = (match["side"] or "").lower()
        found.append((value, bool(sign), looks_like_year, {"dr": "expense", "cr": "income"}.get(side), bool(re.search(r"\.\d\d$", number))))
    if not found:
        if foreign:
            return ReadAmount(None, f"its amount is not in {currency}. Import it separately with its own currency")
        return ReadAmount(None, "its amount is too large" if too_large else "no amount was found")
    marked = [item for item in found if item[1]]
    choice = marked or [item for item in found if not item[2]] or found
    warnings = []
    if marked:
        value, side = choice[0][0], choice[0][3]
    else:
        # "3 coffees 450": a count is smaller than a price. A bank line ends with the balance, so there the first one counts.
        exact = [item for item in choice if item[4]]
        best = exact[0] if exact else max(choice, key=lambda item: item[0])
        value, side = best[0], best[3]
    if len({item[0] for item in choice}) > 1:
        warnings.append("Several numbers could be the amount; check it")
    if foreign:
        warnings.append(f"Part of this entry is not in {currency}; check the amount")
    return ReadAmount(value, side=side, warnings=warnings + amount_warnings(value))


_OUT = re.compile(
    r"\b(?:paid|pay|spent|bought|debited|debit|purchased?|sent|withdrawn|withdrew|withdrawal|charged|gave|given|lent|donated|payment)\b"
    r"|(?<!\w)(?:दिए|दिये|दिया|दी|खर्च|भुगतान|खरीदा|खरीदी|ख़रीदा|भेजे|भेजा)(?!\w)", re.IGNORECASE,
)
_IN = re.compile(
    r"\b(?:received|credited|deposited|earned|refund(?:ed)?|reimburse(?:d|ment)|cashback|got\b[^.]*\bback|got\b[^.]*\bfrom|returned\s+by|borrowed)\b"
    r"|(?<!\w)(?:मिले|मिला|मिली|जमा|प्राप्त|वापस\s+(?:मिले|मिला|आए))(?!\w)", re.IGNORECASE,
)
# These name an income only when nothing says that the money went out.
_IN_NAME = re.compile(r"\b(?:salary|stipend|income|interest|dividend|payroll|bonus)\b|(?<!\w)(?:वेतन|तनख्वाह|ब्याज)(?!\w)", re.IGNORECASE)
_OWED = re.compile(r"\b(?:loan|emi|credit\s+card|tax|late|overdue)\b|(?<!\w)(?:लोन|ऋण|कर्ज)(?!\w)", re.IGNORECASE)


def direction(text: str) -> tuple[str, bool, list[str]]:
    """Return expense or income, whether a word says so, and warnings."""
    out, into = _OUT.search(text), _IN.search(text)
    if out and into:
        first = "expense" if out.start() < into.start() else "income"
        return first, True, [f"The words point both ways; {first} was proposed"]
    if out or into:
        return ("expense" if out else "income"), True, []
    if _IN_NAME.search(text) and not _OWED.search(text):
        return "income", True, []
    return "expense", False, []
