"""The contract between Nexus and whatever runs the model."""

from dataclasses import dataclass
from typing import Any, Protocol


class AIError(RuntimeError):
    """A failure that stops an AI request. Nothing is sent anywhere else instead."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ProviderReply:
    text: str
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class EmbeddingReply:
    vectors: list[list[float]]
    input_tokens: int


class AIProvider(Protocol):
    name: str

    def check(self) -> None:
        """Raise AIError unless the configured model is ready on this computer."""

    def generate(self, messages: list[dict[str, str]], schema: dict[str, Any]) -> ProviderReply:
        """Return text that was asked to follow the JSON schema."""

    def embed(self, texts: list[str]) -> EmbeddingReply:
        """Return one vector for each text, in the same order."""
