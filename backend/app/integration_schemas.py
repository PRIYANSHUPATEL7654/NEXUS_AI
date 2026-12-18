from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class McpKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    scope: Literal["read", "propose"] = "read"
    days: int = Field(default=30, ge=1, le=90)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Give the key a name")
        return value


class McpKeyRead(BaseModel):
    id: int
    name: str
    prefix: str
    scope: Literal["read", "propose"]
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class McpKeyCreated(McpKeyRead):
    # Shown once. NEXUS keeps only a hash of it.
    token: str


class McpCall(BaseModel):
    id: int
    operation: str
    tool_name: str | None
    status: str
    key_id: int | None
    created_at: datetime


class McpToolRun(BaseModel):
    parameters: dict[str, Any] = Field(default_factory=dict)
