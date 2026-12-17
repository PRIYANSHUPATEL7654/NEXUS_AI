from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from .schema_validation import reject_null_fields


TransactionType = Literal["expense", "income"]
MoneyCategory = Literal[
    "Food", "Transport", "Shopping", "Bills", "Health", "Education",
    "Entertainment", "Housing", "Salary", "Transfer", "Other",
]


CategorySource = Literal["user", "rule", "word", "ai"]


def _currency(value: str) -> str:
    code = value.strip().upper()
    if len(code) != 3 or not code.isascii() or not code.isalpha():
        raise ValueError("Use a three-letter currency code such as INR")
    return code


Currency = Annotated[str, AfterValidator(_currency)]


def _words(value: str) -> str:
    cleaned = " ".join(value.split())
    if len(cleaned) < 2:
        raise ValueError("Write at least two characters")
    return cleaned


Words = Annotated[str, AfterValidator(_words)]


class ManualTransactionCreate(BaseModel):
    transaction_date: date
    description: Words = Field(min_length=2, max_length=500)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    transaction_type: TransactionType
    category: MoneyCategory
    currency: Currency = "INR"


class MoneyTransactionResponse(BaseModel):
    id: int
    user_id: int
    batch_id: int | None
    transaction_date: date
    description: str
    amount: Decimal
    transaction_type: TransactionType
    category: MoneyCategory
    currency: str
    source: Literal["manual", "pasted_text", "file"]
    merchant: str | None
    category_source: CategorySource | None
    created_at: datetime
    updated_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class PastedTransactionImportCreate(BaseModel):
    text: str = Field(min_length=3, max_length=50_000)
    default_currency: Currency = "INR"


class MoneyFileImportCreate(BaseModel):
    default_currency: Currency = "INR"


class MoneyDraftResponse(BaseModel):
    id: int
    user_id: int
    batch_id: int
    transaction_date: date
    description: str
    amount: Decimal
    transaction_type: TransactionType
    category: MoneyCategory
    confidence: Decimal
    warnings: list[str]
    source_location: str | None
    merchant: str | None
    category_source: CategorySource | None
    possible_duplicate: bool
    duplicate_transaction_id: int | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MoneyDraftUpdate(BaseModel):
    transaction_date: date | None = None
    description: Words | None = Field(default=None, min_length=2, max_length=500)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    transaction_type: TransactionType | None = None
    category: MoneyCategory | None = None

    @model_validator(mode="after")
    def reject_empty_update(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one draft field to update")
        reject_null_fields(
            self, "transaction_date", "description", "amount",
            "transaction_type", "category",
        )
        return self


class MoneyTransactionUpdate(MoneyDraftUpdate):
    """A correction of a saved transaction. An empty merchant removes the name."""

    currency: Currency | None = None
    merchant: Annotated[str, Field(max_length=120), AfterValidator(lambda value: " ".join(value.split()) or None)] | None = None

    @model_validator(mode="after")
    def reject_null_currency(self):
        reject_null_fields(self, "currency")
        return self


class MerchantRuleResponse(BaseModel):
    id: int
    name: str
    category: MoneyCategory | None
    repeats: bool | None

    model_config = ConfigDict(from_attributes=True)


class MoneyBatchResponse(BaseModel):
    id: int
    user_id: int
    file_id: int | None
    import_job_id: int | None
    source_type: Literal["pasted_text", "file"]
    status: Literal["awaiting_review", "approved", "cancelled"]
    extraction_method: str | None
    default_currency: str
    warnings: list[str]
    approved_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MoneyBatchDetail(MoneyBatchResponse):
    raw_text_retained: bool
    drafts: list[MoneyDraftResponse]


class MoneyBatchApprove(BaseModel):
    delete_raw_text: bool = True
    confirm_possible_duplicates: bool = False


class MoneyBatchApprovalResponse(BaseModel):
    batch_id: int
    status: Literal["approved"]
    transactions_created: int
    possible_duplicates_imported: int
    raw_text_deleted: bool


class MoneyCategoryTotal(BaseModel):
    category: str
    total: Decimal
    transaction_count: int


class MoneyMonthlyTotal(BaseModel):
    month: str
    income: Decimal
    expenses: Decimal
    net: Decimal


class MoneyAnalyticsResponse(BaseModel):
    date_from: date | None
    date_to: date | None
    currency: str
    income_total: Decimal
    expense_total: Decimal
    net_total: Decimal
    transfers_in: Decimal
    transfers_out: Decimal
    transaction_count: int
    category_breakdown: list[MoneyCategoryTotal]
    monthly_trend: list[MoneyMonthlyTotal]
    largest_expenses: list[MoneyTransactionResponse]


class BudgetSet(BaseModel):
    category: Literal["All"] | MoneyCategory
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    currency: Currency = "INR"

    @model_validator(mode="after")
    def only_spending(self):
        if self.category in {"Transfer", "Salary"}:
            raise ValueError("A budget limits spending, so it cannot be set for transfers or salary")
        return self


class EstimateResponse(BaseModel):
    low: Decimal
    middle: Decimal
    high: Decimal
    months: list[str]

    model_config = ConfigDict(from_attributes=True)


class BudgetResponse(BaseModel):
    id: int
    category: str
    currency: str
    amount: Decimal
    spent: Decimal
    remaining: Decimal
    percent: int
    state: Literal["fine", "nearly_used", "heading_over", "over"]
    estimate: EstimateResponse | None
    pace: Decimal | None


class SavingsGoalCreate(BaseModel):
    name: Words = Field(max_length=120)
    target_amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    saved_amount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    target_date: date | None = None
    currency: Currency = "INR"


class SavingsGoalUpdate(BaseModel):
    name: Words | None = Field(default=None, max_length=120)
    target_amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    saved_amount: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    target_date: date | None = None

    @model_validator(mode="after")
    def complete(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        reject_null_fields(self, "name", "target_amount", "saved_amount")
        return self


class SavingsGoalResponse(BaseModel):
    id: int
    name: str
    currency: str
    target_amount: Decimal
    saved_amount: Decimal
    target_date: date | None
    remaining: Decimal
    percent: int
    months_left: int | None
    per_month: Decimal | None


class RepeatedPayment(BaseModel):
    key: str
    name: str
    category: str
    rhythm: Literal["weekly", "monthly", "quarterly", "yearly"]
    amount: Decimal
    monthly: Decimal
    last_paid: date
    next_expected: date
    stopped: bool
    confirmed: bool

    model_config = ConfigDict(from_attributes=True)


class RepeatDecision(BaseModel):
    key: str = Field(min_length=1, max_length=120)
    repeats: bool


class UnusualPayment(BaseModel):
    transaction_id: int
    day: date
    description: str
    category: str
    amount: Decimal
    usual: Decimal
    times: Decimal


class CategoryChange(BaseModel):
    category: str
    before: Decimal
    now: Decimal


class MonthComparison(BaseModel):
    first: date
    last: date
    earlier_first: date
    earlier_last: date
    same_days: bool
    comparable: bool
    spent_before: Decimal
    spent_now: Decimal
    changes: list[CategoryChange]


class RisingCategory(BaseModel):
    category: str
    amounts: list[Decimal]


class SavingResponse(BaseModel):
    income: Decimal
    expenses: Decimal
    left: Decimal
    months: list[str]

    model_config = ConfigDict(from_attributes=True)


class FindingsResponse(BaseModel):
    currency: str
    today: date
    comparison: MonthComparison
    repeated: list[RepeatedPayment]
    repeated_per_month: Decimal
    unusual: list[UnusualPayment]
    rising: list[RisingCategory]
    full_months: int
    this_month: EstimateResponse | None
    next_month: EstimateResponse | None
    saving: SavingResponse | None


class AcceptedCategory(BaseModel):
    transaction_id: int
    category: MoneyCategory
    merchant: str | None = Field(default=None, max_length=120)


class AcceptedCategories(BaseModel):
    items: list[AcceptedCategory] = Field(min_length=1, max_length=500)


class CategoryRequest(BaseModel):
    """Categories for one import, or for saved transactions when no import is named."""

    batch_id: int | None = None


class MoneyQuestion(BaseModel):
    question: Words = Field(min_length=3, max_length=300)
    currency: Currency = "INR"


class MonthRequest(BaseModel):
    year: int = Field(ge=1970, le=2200)
    month: int = Field(ge=1, le=12)
    currency: Currency = "INR"
