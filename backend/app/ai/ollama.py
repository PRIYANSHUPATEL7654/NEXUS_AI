"""Talks to Ollama on this computer. It never downloads a model."""

import math
from typing import Any

import httpx

from .config import AISettings
from .provider import AIError, EmbeddingReply, ProviderReply


CHECK_TIMEOUT_SECONDS = 3
EMBEDDING_SIZE = 1024  # Must match document_chunks.embedding.


class OllamaProvider:
    name = "ollama"

    def __init__(self, settings: AISettings, transport: httpx.BaseTransport | None = None) -> None:
        self.settings = settings
        self.transport = transport

    def _request(self, method: str, path: str, timeout: float, body: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            # Proxy settings and redirects could send text elsewhere, so both are off.
            with httpx.Client(
                base_url=self.settings.base_url, transport=self.transport,
                timeout=httpx.Timeout(timeout, connect=CHECK_TIMEOUT_SECONDS),
                trust_env=False, follow_redirects=False,
            ) as client:
                response = client.request(method, path, json=body)
        except httpx.ReadTimeout as error:
            raise AIError("timeout", "The local AI took too long to answer. Try a shorter text.") from error
        except httpx.HTTPError as error:
            raise AIError("not_running", "Local AI is not running. Start Ollama on this computer and try again.") from error
        if response.status_code != 200:
            raise AIError("provider_error", "Local AI could not process this request.")
        try:
            data = response.json()
        except ValueError as error:
            raise AIError("provider_error", "Local AI sent a reply that could not be read.") from error
        if not isinstance(data, dict):
            raise AIError("provider_error", "Local AI sent a reply that could not be read.")
        if data.get("remote_host") or data.get("remote_model"):
            raise AIError("cloud_model", "This model runs on another company's servers, so Nexus will not use it.")
        return data

    def check(self) -> None:
        self._check_model(self.settings.model)

    def _check_model(self, name: str) -> None:
        if not name:
            raise AIError("no_model", "No local AI model has been chosen yet.")
        if ":" not in name:
            name = f"{name}:latest"
        tag = name.rsplit(":", 1)[1].lower()
        if tag == "cloud" or tag.endswith("-cloud"):
            raise AIError("cloud_model", "This model runs on another company's servers, so Nexus will not use it.")

        models = self._request("GET", "/api/tags", CHECK_TIMEOUT_SECONDS).get("models") or []
        model = next((item for item in models if item.get("name") == name), None)
        if model is None:
            raise AIError("model_missing", f"The model {name} is not installed on this computer.")
        if model.get("remote_host") or model.get("remote_model"):
            raise AIError("cloud_model", "This model runs on another company's servers, so Nexus will not use it.")
        if int(model.get("size") or 0) > self.settings.max_model_bytes:
            raise AIError("model_too_large", f"The model {name} is too large for this computer.")

    def generate(self, messages: list[dict[str, str]], schema: dict[str, Any]) -> ProviderReply:
        # Checked every time, because a local name can be changed to a cloud model.
        self.check()
        data = self._request("POST", "/api/chat", self.settings.timeout_seconds, {
            "model": self.settings.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "format": schema,
            "options": {
                "temperature": 0,
                "num_ctx": self.settings.context_tokens,
                "num_predict": self.settings.max_output_tokens,
            },
        })
        message = data.get("message")
        text = message.get("content") if isinstance(message, dict) else None
        if not isinstance(text, str):
            raise AIError("provider_error", "Local AI sent a reply that could not be read.")
        return ProviderReply(text, int(data.get("prompt_eval_count") or 0), int(data.get("eval_count") or 0))

    def embed(self, texts: list[str]) -> EmbeddingReply:
        self._check_model(self.settings.embedding_model)
        data = self._request("POST", "/api/embed", self.settings.timeout_seconds, {
            "model": self.settings.embedding_model,
            "input": texts,
            # A text that does not fit must fail, not be cut without anyone knowing.
            "truncate": False,
            "options": {"num_ctx": self.settings.context_tokens},
        })
        vectors = data.get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(texts) or not all(map(_is_vector, vectors)):
            raise AIError("provider_error", "The local search model sent a reply that Nexus cannot use.")
        return EmbeddingReply(vectors, int(data.get("prompt_eval_count") or 0))


def _is_vector(value: Any) -> bool:
    return (
        isinstance(value, list) and len(value) == EMBEDDING_SIZE
        and all(isinstance(item, int | float) and math.isfinite(item) for item in value)
        and any(value)
    )
