import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .written_money import STATEMENT_LINE, direction, read_amount, read_day


CATEGORY_KEYWORDS = {
    "Food": {"food", "lunch", "dinner", "breakfast", "restaurant", "zomato", "swiggy", "grocery", "groceries", "cafe", "coffee", "tea", "snacks", "milk", "vegetables", "भोजन", "खाना", "नाश्ता", "चाय", "सब्ज़ी", "सब्जी", "दूध", "राशन", "किराना"},
    "Transport": {"uber", "ola", "taxi", "fuel", "petrol", "diesel", "bus", "train", "metro", "parking", "rapido", "flight", "ऑटो", "बस", "ट्रेन", "पेट्रोल", "टैक्सी"},
    "Shopping": {"amazon", "flipkart", "shopping", "clothes", "shoes", "electronics", "myntra", "कपड़े", "जूते"},
    "Bills": {"bill", "electricity", "internet", "wifi", "mobile", "recharge", "gas", "broadband", "insurance", "बिजली", "रिचार्ज", "बिल"},
    "Health": {"doctor", "hospital", "medicine", "medical", "pharmacy", "health", "dentist", "clinic", "gym", "दवा", "दवाई", "डॉक्टर", "अस्पताल"},
    "Education": {"course", "book", "exam", "college", "tuition", "education", "school", "किताब", "किताबें", "स्कूल", "फीस"},
    "Entertainment": {"movie", "netflix", "spotify", "game", "concert", "entertainment", "bookmyshow", "hotstar", "cinema", "फ़िल्म", "फिल्म"},
    "Housing": {"rent", "maintenance", "furniture", "housing", "किराया"},
    "Salary": {"salary", "payroll", "stipend", "वेतन", "तनख्वाह"},
    "Transfer": {"transfer", "sent to", "upi transfer"},
}


NO_CATEGORY = "No known word matched; Other was proposed"
PAGE_MARKER_PATTERN = re.compile(r"^---\s*(?:Page\s+\d+|Sheet:.*)\s*---$", re.IGNORECASE)


def _keyword_pattern(keyword: str) -> str:
    # Statements glue merchant names to other text (AMAZONPAY, SWIGGY8023), so
    # longer keywords may start a word. Short ones must be the whole word.
    if not keyword.isascii():
        return rf"(?<![\u0900-\u0963]){re.escape(keyword)}(?![\u0900-\u0963])"
    ending = "" if len(keyword) >= 6 else r"(?:s|es)?(?![a-z])"
    return rf"(?<![a-z]){re.escape(keyword)}{ending}"


CATEGORY_PATTERNS = {
    category: re.compile("|".join(_keyword_pattern(keyword) for keyword in sorted(keywords)))
    for category, keywords in CATEGORY_KEYWORDS.items()
}


@dataclass(frozen=True)
class ParsedTransaction:
    transaction_date: date
    description: str
    amount: Decimal
    transaction_type: str
    category: str
    confidence: Decimal
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ParseResult:
    transactions: list[ParsedTransaction]
    warnings: list[str]


def _split_entries(text: str) -> list[str]:
    normalized = text.replace("\r", "\n")
    parts = [
        part for part in re.split(r"\n+|;", normalized)
        if not PAGE_MARKER_PATTERN.match(part.strip())
    ]
    return [part.strip(" -•\t") for part in parts if part.strip(" -•\t")]


def known_category(entry: str) -> tuple[str, bool]:
    """Return a category when the entry holds a known word. A line that speaks to an AI gets none, so it decides nothing."""
    from ..ai.planted import tells_a_program

    if tells_a_program(entry):
        return "Other", False
    lowered = entry.lower()
    for category, pattern in CATEGORY_PATTERNS.items():
        if pattern.search(lowered):
            return category, True
    return "Other", False


def parse_transaction_text(text: str, today: date | None = None, currency: str = "INR") -> ParseResult:
    reference_date = today or date.today()
    transactions: list[ParsedTransaction] = []
    batch_warnings: list[str] = []

    for line_number, entry in enumerate(_split_entries(text), start=1):
        if STATEMENT_LINE.search(entry):
            batch_warnings.append(f"Line {line_number} was skipped because it reports a balance or a total")
            continue
        day = read_day(entry, reference_date)
        read = read_amount(entry, day.text, currency)
        if read.amount is None:
            batch_warnings.append(f"Line {line_number} was skipped: {read.problem}")
            continue

        transaction_type, found_direction, unclear = direction(entry)
        if read.side:
            transaction_type, found_direction, unclear = read.side, True, []
        category, found_category = known_category(entry)
        warnings = [*day.warnings, *read.warnings, *unclear]
        confidence = Decimal("0.55")
        if day.day:
            confidence += Decimal("0.20")
        else:
            warnings.append("No date found; today's date was proposed")
        if found_category:
            confidence += Decimal("0.20")
        else:
            warnings.append(NO_CATEGORY)
        if found_direction:
            confidence += Decimal("0.05")

        transactions.append(ParsedTransaction(
            transaction_date=day.day or reference_date,
            description=entry[:500],
            amount=read.amount,
            transaction_type=transaction_type,
            category=category,
            confidence=min(confidence, Decimal("1.000")),
            warnings=warnings,
        ))

    if not transactions:
        raise ValueError("; ".join(["No transactions could be read", *batch_warnings[:3]]))
    return ParseResult(transactions=transactions, warnings=batch_warnings)
