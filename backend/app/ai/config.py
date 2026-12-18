"""Settings for local AI. There is no API key, because nothing leaves this computer."""

import ipaddress
import os
from dataclasses import dataclass
from urllib.parse import urlsplit


class AIConfigurationError(ValueError):
    """Raised when a setting is unsafe or cannot be read."""


@dataclass(frozen=True)
class AISettings:
    enabled: bool
    hosted: bool
    base_url: str
    model: str
    embedding_model: str
    timeout_seconds: int
    context_tokens: int
    max_input_characters: int
    max_output_tokens: int
    max_model_bytes: int
    daily_requests: int


def _flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _number(name: str, default: int, low: int, high: int) -> int:
    raw = os.getenv(name, "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError as error:
        raise AIConfigurationError(f"{name} must be a whole number") from error
    if not low <= value <= high:
        raise AIConfigurationError(f"{name} must be between {low} and {high}")
    return value


def local_url(raw: str) -> str:
    """Accept only an Ollama address on this computer."""
    try:
        parts = urlsplit(raw.strip())
        port = parts.port or 11434
    except ValueError as error:
        raise AIConfigurationError("OLLAMA_URL is not a valid address") from error
    # The name is replaced by its address, so a changed hosts file has no effect.
    host = "127.0.0.1" if parts.hostname == "localhost" else parts.hostname or ""
    try:
        address = ipaddress.ip_address(host)
    except ValueError as error:
        raise AIConfigurationError("OLLAMA_URL must point to this computer") from error
    unexpected = parts.username or parts.password or parts.query or parts.fragment or parts.path not in {"", "/"}
    if parts.scheme != "http" or not address.is_loopback or unexpected:
        raise AIConfigurationError("OLLAMA_URL must point to this computer, for example http://127.0.0.1:11434")
    return f"http://{f'[{address}]' if address.version == 6 else address}:{port}"


def load_settings() -> AISettings:
    return AISettings(
        enabled=_flag("AI_ENABLED"),
        # Render sets RENDER on every service it runs.
        hosted=_flag("RENDER"),
        base_url=local_url(os.getenv("OLLAMA_URL", "") or "http://127.0.0.1:11434"),
        model=os.getenv("AI_MODEL", "").strip(),
        embedding_model=os.getenv("AI_EMBEDDING_MODEL", "").strip(),
        timeout_seconds=_number("AI_TIMEOUT_SECONDS", 180, 5, 900),
        context_tokens=_number("AI_CONTEXT_TOKENS", 4096, 1024, 32768),
        max_input_characters=_number("AI_MAX_INPUT_CHARACTERS", 8000, 500, 100_000),
        max_output_tokens=_number("AI_MAX_OUTPUT_TOKENS", 800, 50, 4000),
        max_model_bytes=_number("AI_MAX_MODEL_GB", 4, 1, 64) * 1_000_000_000,
        daily_requests=_number("AI_DAILY_REQUESTS", 100, 1, 10_000),
    )
