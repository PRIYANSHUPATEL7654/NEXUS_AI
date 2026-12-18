from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .schema_validation import reject_null_fields


SummaryType = Literal[
    "short",
    "detailed",
    "revision_notes",
    "key_insights",
]


MAX_TAGS = 20


def clean_tags(tags: list[str]) -> list[str]:
    cleaned: list[str] = []
    for tag in tags:
        normalized = tag.strip().lower()
        if not normalized:
            continue
        if len(normalized) > 50:
            raise ValueError("Each tag must be 50 characters or fewer")
        if normalized not in cleaned:
            cleaned.append(normalized)
    return cleaned


def required_text(value: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError("This cannot be empty")
    return cleaned


class KnowledgeDocumentCreate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=MAX_TAGS)

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, tags: list[str]) -> list[str]:
        return clean_tags(tags)


class KnowledgeDocumentUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    tags: list[str] | None = Field(default=None, max_length=MAX_TAGS)

    @field_validator("title")
    @classmethod
    def tidy_title(cls, title: str | None) -> str | None:
        return title if title is None else required_text(title)

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, tags: list[str] | None) -> list[str] | None:
        return tags if tags is None else clean_tags(tags)

    @model_validator(mode="after")
    def required_fields(self):
        reject_null_fields(self, "title", "tags")
        return self


class KnowledgeDocumentResponse(BaseModel):
    id: int
    user_id: int
    file_id: int | None
    import_job_id: int | None
    title: str
    description: str | None
    tags: list[str]
    extraction_method: str
    page_count: int | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class KnowledgeDocumentDetail(KnowledgeDocumentResponse):
    extracted_text: str


class KnowledgeTextResponse(BaseModel):
    document_id: int
    text: str
    character_count: int


class KnowledgeSummaryCreate(BaseModel):
    summary_type: SummaryType = "detailed"


class KnowledgeSummaryResponse(BaseModel):
    id: int
    user_id: int
    document_id: int
    summary_type: SummaryType
    content: str
    generation_method: str
    details: dict[str, Any] | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DocumentPart(BaseModel):
    page_number: int | None
    section: str | None
    text: str

    model_config = ConfigDict(from_attributes=True)


class CollectionName(BaseModel):
    name: str = Field(max_length=100)

    @field_validator("name")
    @classmethod
    def tidy(cls, name: str) -> str:
        return required_text(name)


class CollectionResponse(BaseModel):
    id: int
    name: str
    document_ids: list[int]


class AnswerPoint(BaseModel):
    statement: str = Field(min_length=1, max_length=400)
    quote: str = Field(min_length=1, max_length=1500)
    document_id: int
    page_number: int | None = None


class SavedAnswerCreate(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    points: list[AnswerPoint] = Field(min_length=1, max_length=4)


class SavedAnswerResponse(BaseModel):
    id: int
    question: str
    points: list[dict[str, Any]]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DocumentDetailResponse(BaseModel):
    id: int
    document_id: int
    kind: Literal["person", "organisation", "amount", "date", "deadline", "tag"]
    value: str
    about: str
    quote: str | None
    page_number: int | None
    section: str | None
    due_date: date | None
    status: Literal["suggested", "accepted", "dismissed"]

    model_config = ConfigDict(from_attributes=True)


class DocumentDetailUpdate(BaseModel):
    status: Literal["suggested", "accepted", "dismissed"] | None = None
    due_date: date | None = None

    @model_validator(mode="after")
    def required_fields(self):
        reject_null_fields(self, "status")
        return self


class RelatedDocument(BaseModel):
    document_id: int
    title: str
    method: Literal["meaning", "words"]


class ComparedText(BaseModel):
    quote: str
    page_number: int | None
    section: str | None


class Difference(BaseModel):
    kind: Literal["numbers", "wording"]
    first: ComparedText
    second: ComparedText
    explanation: str | None = None


class ComparisonResponse(BaseModel):
    first_title: str
    second_title: str
    differences: list[Difference]
    only_in_first: list[ComparedText]
    only_in_second: list[ComparedText]
    complete: bool
