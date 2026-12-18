from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _clean(value: str) -> str:
    value = " ".join(value.split())
    if not value:
        raise ValueError("Write something first")
    return value


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=120)


class ConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=120)

    _title = field_validator("title")(_clean)


class ConversationSummary(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    match: str | None = None

    model_config = ConfigDict(from_attributes=True)


class MessageRead(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    details: dict[str, Any]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ConversationRead(ConversationSummary):
    messages: list[MessageRead]


class MessageCreate(BaseModel):
    message: str = Field(min_length=1, max_length=1000)

    _message = field_validator("message")(_clean)


class MemoryCreate(BaseModel):
    text: str = Field(min_length=3, max_length=300)

    _text = field_validator("text")(_clean)


class MemoryRead(BaseModel):
    id: int
    text: str
    status: Literal["active", "suggested"]
    source: Literal["user", "assistant"]
    conversation_id: int | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ToolDescriptor(BaseModel):
    name: str
    module: str
    access: Literal["read", "write", "delete"]
    description: str
    input_schema: dict[str, Any]


class ToolRun(BaseModel):
    parameters: dict[str, Any] = Field(default_factory=dict)


class ActionRead(BaseModel):
    id: int
    conversation_id: int | None
    mcp_key_id: int | None = None
    tool: str
    access: Literal["write", "delete"]
    summary: str
    changes: list[str]
    before: dict[str, Any]
    status: Literal["proposed", "done", "rejected", "failed", "expired"]
    result: dict[str, Any]
    created_at: datetime
    decided_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class ActionDecision(BaseModel):
    confirm: str | None = Field(default=None, max_length=300)
