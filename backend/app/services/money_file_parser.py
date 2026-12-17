import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook
import pdfplumber

from .document_extraction import DocumentExtractionError, extract_document
from .spreadsheets import MAX_COLUMNS, RowBudget, SpreadsheetLimitError
from .transaction_parser import NO_CATEGORY, known_category, parse_transaction_text
from .upload_limits import enforce_upload_limits
from .written_money import AMOUNT, STATEMENT_LINE, amount_warnings, currencies_of, day_order, direction, read_day, tidy_amount


SUPPORTED_EXTENSIONS = {".csv", ".xlsx", ".pdf", ".txt"}
ALLOWED_CATEGORIES = {
    "Food", "Transport", "Shopping", "Bills", "Health", "Education",
    "Entertainment", "Housing", "Salary", "Transfer", "Other",
}
TYPE_ALIASES = {
    "income": "income", "credit": "income", "cr": "income",
    "expense": "expense", "debit": "expense", "dr": "expense",
}
HEADER_ALIASES = {
    "date": {"date", "transaction date", "txn date", "tran date", "value date", "value dt", "posting date", "तारीख", "दिनांक"},
    "description": {
        "description", "details", "narration", "merchant", "particulars", "remarks", "transaction remarks", "transaction details",
        "transaction description", "विवरण",
    },
    "amount": {"amount", "transaction amount", "txn amount", "value", "राशि", "रकम"},
    "debit": {"debit", "debits", "debit amount", "dr amount", "withdrawal", "withdrawals", "withdrawal amount", "paid", "paid out", "money out"},
    "credit": {"credit", "credits", "credit amount", "cr amount", "deposit", "deposits", "deposit amount", "received", "paid in", "money in"},
    "type": {"type", "transaction type", "kind", "dr cr", "cr dr", "debit credit"},
    "category": {"category", "expense category"},
}
# Banks often put their name, the account and the period above the table.
MAX_ROWS_BEFORE_HEADER = 25


@dataclass(frozen=True)
class FileTransaction:
    transaction_date: date
    description: str
    amount: Decimal
    transaction_type: str
    category: str
    confidence: Decimal
    source_location: str
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class FileParseResult:
    transactions: list[FileTransaction]
    warnings: list[str]
    extraction_method: str


def _normalize_header(value: object) -> str:
    words = re.findall(r"(?:[^\W_]|[\u0900-\u0963])+", re.sub(r"\((?:inr|rs\.?|₹|usd)\)|\bin\s+(?:inr|rs)\b", " ", str(value or "").lower()))
    return " ".join("amount" if word == "amt" else word for word in words)


def _column_map(headers: list[object]) -> dict[str, int]:
    result: dict[str, int] = {}
    normalized = [_normalize_header(value) for value in headers]
    for canonical, aliases in HEADER_ALIASES.items():
        for index, header in enumerate(normalized):
            if header in aliases:
                result[canonical] = index
                break
    return result


def _cell(row: list[object], columns: dict[str, int], name: str) -> object | None:
    index = columns.get(name)
    return row[index] if index is not None and index < len(row) else None


@dataclass(frozen=True)
class CellAmount:
    """What one cell says: a positive amount, its sign, Dr or Cr, and a currency that is not the chosen one."""

    amount: Decimal | None = None
    negative: bool = False
    side: str | None = None
    foreign: bool = False
    empty: bool = False


def _cell_amount(value: object, currency: str) -> CellAmount:
    text = str(value if value is not None else "").strip()
    if text in {"", "-", "--", "–"}:
        return CellAmount(empty=True)
    bracketed = re.fullmatch(r"\((.*)\)", text)
    negative = bool(bracketed) or text.startswith(("-", "−")) or text.endswith("-") or bool(re.match(r"\D{1,4}\s*-\s*\d", text))
    bare = (bracketed.group(1) if bracketed else text).strip().strip("-−+").strip()
    match = AMOUNT.fullmatch(bare)
    if match is None:
        return CellAmount()
    if Decimal(match["number"].replace(",", "")) == 0:
        return CellAmount(empty=True)
    sign = match["before"] or match["after"]
    return CellAmount(
        tidy_amount(match["number"], match["times"]), negative, {"dr": "expense", "cr": "income"}.get((match["side"] or "").lower()),
        bool(sign) and currency not in currencies_of(sign),
    )


def _date(value: object, today: date, month_first: bool) -> tuple[date | None, list[str]]:
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value, ["This date is in the future"] if value > today else []
    found = read_day(str(value or ""), today, month_first)
    # A word such as "today" says nothing about the day of a bank line.
    return (found.day, found.warnings) if found.text not in {"today", "yesterday", ""} else (None, [])


def _category(description: str, supplied: object) -> tuple[str, bool]:
    supplied_text = str(supplied or "").strip().title()
    return (supplied_text, True) if supplied_text in ALLOWED_CATEGORIES else known_category(description)


def _header_row(rows: list[list[object]]) -> int | None:
    for number, row in enumerate(rows[:MAX_ROWS_BEFORE_HEADER]):
        columns = _column_map(row)
        if "date" in columns and "description" in columns and {"amount", "debit", "credit"} & columns.keys():
            return number
    return None


def _parse_rows(rows: list[list[object]], source_name: str, today: date, currency: str) -> tuple[list[FileTransaction], list[str]]:
    if not rows:
        return [], [f"{source_name} contained no rows"]
    header = _header_row(rows)
    if header is None:
        return [], [f"{source_name} needs Date, Description and either Amount or Debit/Credit columns"]
    columns, body = _column_map(rows[header]), rows[header + 1:]

    transactions: list[FileTransaction] = []
    warnings: list[str] = []
    # One date that only fits month first shows how the whole file writes its dates.
    orders = {day_order(str(_cell(row, columns, "date") or "")) for row in body} - {None}
    month_first = orders == {"month"}
    if month_first:
        warnings.append(f"{source_name}: dates were read with the month first, because some of them only fit that way; check them")
    elif len(orders) > 1:
        warnings.append(f"{source_name}: some dates have the day first and others the month first; check every date")
    # A statement that contains any negative amount uses the sign for direction.
    uses_signed_amounts = any(_cell_amount(_cell(row, columns, "amount"), currency).negative for row in body)
    if uses_signed_amounts and "type" not in columns:
        warnings.append(f"{source_name}: negative amounts were read as expenses and positive amounts as income")
    for row_number, row in enumerate(body, start=header + 2):
        if not any(value not in (None, "") for value in row):
            continue
        place = f"{source_name}, row {row_number}"
        description = " ".join(str(_cell(row, columns, "description") or "").split())
        if STATEMENT_LINE.search(description):
            warnings.append(f"{place} was skipped: it reports a balance or a total")
            continue
        amount, debit, credit = (_cell_amount(_cell(row, columns, name), currency) for name in ("amount", "debit", "credit"))
        chosen = [cell for cell in (debit, credit) if not cell.empty] or ([] if amount.empty else [amount])
        if len(chosen) != 1 or chosen[0].amount is None:
            warnings.append(f"{place} was skipped: {'it has both a debit and a credit' if len(chosen) > 1 else 'invalid amount'}")
            continue
        value = chosen[0]
        if value.foreign:
            warnings.append(f"{place} was skipped: its amount is not in {currency}. Import it separately with its own currency")
            continue
        parsed_date, item_warnings = _date(_cell(row, columns, "date"), today, month_first)
        if parsed_date is None or len(description) < 2:
            warnings.append(f"{place} was skipped: date, description or amount is invalid")
            continue

        confidence = Decimal("0.95")
        supplied_type = _normalize_header(_cell(row, columns, "type"))
        if supplied_type and supplied_type not in TYPE_ALIASES:
            item_warnings.append("Unrecognized type was replaced using debit/credit or amount rules")
            confidence -= Decimal("0.10")
        if value is credit or value is debit:
            transaction_type = "income" if value is credit else "expense"
            if value.negative:
                item_warnings.append("This amount is negative in the file; it may be a correction")
        elif supplied_type in TYPE_ALIASES or value.side:
            transaction_type = TYPE_ALIASES.get(supplied_type) or value.side
        elif uses_signed_amounts:
            transaction_type = "expense" if value.negative else "income"
        else:
            transaction_type, _, unclear = direction(description)
            item_warnings += [*unclear, f"The file does not say whether this is income or an expense; {transaction_type} was proposed"]
            confidence -= Decimal("0.15")
        item_warnings += amount_warnings(value.amount)

        category, category_recognized = _category(description, _cell(row, columns, "category"))
        if not category_recognized:
            item_warnings.append(NO_CATEGORY)
            confidence -= Decimal("0.15")

        transactions.append(
            FileTransaction(
                transaction_date=parsed_date,
                description=description[:500],
                amount=value.amount,
                transaction_type=transaction_type,
                category=category,
                confidence=confidence,
                source_location=place,
                warnings=item_warnings,
            )
        )
    return transactions, warnings


def _parse_csv(path: Path, today: date, currency: str) -> FileParseResult:
    try:
        content = path.read_text(encoding="utf-8-sig")
        rows = list(RowBudget().read(csv.reader(io.StringIO(content))))
    except SpreadsheetLimitError:
        raise
    except (OSError, UnicodeError, csv.Error) as error:
        raise ValueError("The CSV file could not be parsed") from error
    transactions, warnings = _parse_rows(rows, "CSV", today, currency)
    return FileParseResult(transactions, warnings, "python_csv_columns_v1")


def _parse_xlsx(path: Path, today: date, currency: str) -> FileParseResult:
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception as error:
        raise ValueError("The XLSX workbook could not be opened") from error
    transactions: list[FileTransaction] = []
    warnings: list[str] = []
    budget = RowBudget()
    try:
        for sheet in workbook.worksheets:
            # One extra column reveals a sheet that is too wide without loading it all.
            rows = list(budget.read(sheet.iter_rows(max_col=MAX_COLUMNS + 1, values_only=True)))
            parsed, sheet_warnings = _parse_rows(rows, f"Sheet {sheet.title}", today, currency)
            transactions.extend(parsed)
            warnings.extend(sheet_warnings)
    finally:
        workbook.close()
    return FileParseResult(transactions, warnings, "openpyxl_columns_v1")


def _parse_extracted_text(path: Path, extension: str, source_location: str, today: date, currency: str) -> FileParseResult:
    try:
        extraction = extract_document(path, extension)
    except DocumentExtractionError as error:
        raise ValueError(str(error)) from error
    parsed = parse_transaction_text(extraction.text, today, currency)
    transactions = [
        FileTransaction(
            transaction_date=item.transaction_date,
            description=item.description,
            amount=item.amount,
            transaction_type=item.transaction_type,
            category=item.category,
            confidence=item.confidence,
            source_location=source_location,
            warnings=item.warnings,
        )
        for item in parsed.transactions
    ]
    return FileParseResult(
        transactions,
        extraction.warnings + parsed.warnings,
        extraction.extraction_method + "+transaction_rules_v1",
    )


def _parse_pdf(path: Path, today: date, currency: str) -> FileParseResult:
    table_transactions: list[FileTransaction] = []
    table_warnings: list[str] = []
    try:
        with pdfplumber.open(path) as pdf:
            for page_number, page in enumerate(pdf.pages, start=1):
                for table_number, table in enumerate(page.extract_tables(), start=1):
                    rows = [[cell or "" for cell in row] for row in table if row]
                    parsed_rows, warnings = _parse_rows(
                        rows, f"PDF page {page_number}, table {table_number}", today, currency,
                    )
                    table_transactions.extend(parsed_rows)
                    table_warnings.extend(warnings)
    except Exception:
        table_warnings.append("PDF table detection failed; text extraction fallback was used")

    if table_transactions:
        return FileParseResult(table_transactions, table_warnings, "pdfplumber_tables_v1")

    return _parse_extracted_text(path, ".pdf", "PDF extracted text", today, currency)


def parse_money_file(path: Path, extension: str, today: date | None = None, currency: str = "INR") -> FileParseResult:
    today = today or date.today()
    normalized = extension.lower()
    if normalized not in SUPPORTED_EXTENSIONS:
        raise ValueError("Money file imports support PDF, XLSX, CSV and TXT")
    enforce_upload_limits(path, normalized)
    if normalized == ".csv":
        result = _parse_csv(path, today, currency)
    elif normalized == ".xlsx":
        result = _parse_xlsx(path, today, currency)
    elif normalized == ".pdf":
        result = _parse_pdf(path, today, currency)
    else:
        result = _parse_extracted_text(path, ".txt", "Text file", today, currency)
    if not result.transactions:
        details = "; ".join(result.warnings) or "No recognizable transactions were found"
        raise ValueError(details)
    return result
