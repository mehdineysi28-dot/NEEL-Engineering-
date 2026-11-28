"""Server-side OpenAI-compatible chat provider adapter.

Secrets are read only from the server environment. This module deliberately
has no browser-facing concerns and never logs request or response bodies.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Sequence
from urllib.parse import urlsplit


class ProviderConfigurationError(RuntimeError):
    pass


class ProviderRequestError(RuntimeError):
    """Sanitized provider failure; never includes upstream body or credentials."""


@dataclass(frozen=True)
class ChatMessage:
    role: str
    content: str


@dataclass(frozen=True)
class ProviderConfig:
    endpoint: str
    api_key: str
    model: str
    timeout_seconds: float = 25.0
    max_response_bytes: int = 256 * 1024
    max_input_chars: int = 48_000
    max_output_tokens: int = 1200

    def validate(self) -> None:
        parsed = urlsplit(self.endpoint)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or not parsed.path.endswith("/chat/completions")
        ):
            raise ProviderConfigurationError(
                "endpoint must be an HTTPS chat-completions URL without credentials, query or fragment"
            )
        if not self.api_key or len(self.api_key) > 4096 or any(c in self.api_key for c in "\r\n"):
            raise ProviderConfigurationError("provider API key is missing or invalid")
        if not self.model or len(self.model) > 128:
            raise ProviderConfigurationError("provider model is missing or invalid")
        if not 1 <= self.timeout_seconds <= 60:
            raise ProviderConfigurationError("timeout must be between 1 and 60 seconds")
        if not 1024 <= self.max_response_bytes <= 2 * 1024 * 1024:
            raise ProviderConfigurationError("response limit is outside the supported range")
        if not 1 <= self.max_output_tokens <= 4096:
            raise ProviderConfigurationError("output token limit is outside the supported range")


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject every redirect for requests carrying provider credentials."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class OpenAICompatibleChatProvider:
    """Minimal non-streaming provider client with injectable transport for tests."""

    def __init__(
        self,
        config: ProviderConfig,
        *,
        transport: Callable[[urllib.request.Request, float, int], bytes] | None = None,
    ) -> None:
        config.validate()
        self._config = config
        self._transport = transport or self._https_transport

    @classmethod
    def from_environment(cls, *, transport=None):
        endpoint = os.environ.get("NEEL_MODEL_ENDPOINT", "")
        api_key = os.environ.get("NEEL_MODEL_API_KEY", "")
        model = os.environ.get("NEEL_MODEL_NAME", "")
        if not endpoint or not api_key or not model:
            raise ProviderConfigurationError(
                "NEEL_MODEL_ENDPOINT, NEEL_MODEL_API_KEY and NEEL_MODEL_NAME must be configured"
            )
        try:
            timeout = float(os.environ.get("NEEL_MODEL_TIMEOUT_SECONDS", "25"))
            response_limit = int(os.environ.get("NEEL_MODEL_MAX_RESPONSE_BYTES", str(256 * 1024)))
            output_tokens = int(os.environ.get("NEEL_MODEL_MAX_OUTPUT_TOKENS", "1200"))
        except ValueError as exc:
            raise ProviderConfigurationError("provider numeric configuration is invalid") from exc
        config = ProviderConfig(
            endpoint=endpoint,
            api_key=api_key,
            model=model,
            timeout_seconds=timeout,
            max_response_bytes=response_limit,
            max_output_tokens=output_tokens,
        )
        return cls(config, transport=transport)

    @staticmethod
    def _https_transport(request: urllib.request.Request, timeout: float, limit: int) -> bytes:
        # Never follow redirects for credential-bearing provider requests. A
        # redirect can move the Authorization header to another origin or
        # downgrade the request; callers must configure the final HTTPS URL.
        opener = urllib.request.build_opener(_NoRedirectHandler())
        try:
            with opener.open(request, timeout=timeout) as response:
                if response.status != 200:
                    raise ProviderRequestError("model provider returned an unsuccessful status")
                declared = response.headers.get("Content-Length")
                if declared:
                    try:
                        declared_size = int(declared)
                    except (TypeError, ValueError):
                        raise ProviderRequestError("model provider returned an invalid response size") from None
                    if declared_size < 0 or declared_size > limit:
                        raise ProviderRequestError("model provider response exceeded the size limit")
                body = response.read(limit + 1)
                if len(body) > limit:
                    raise ProviderRequestError("model provider response exceeded the size limit")
                return body
        except ProviderRequestError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            # Do not expose URL, headers, upstream response bodies, or API key.
            raise ProviderRequestError("model provider request failed or timed out") from None

    def complete(self, messages: Sequence[ChatMessage]) -> str:
        if not isinstance(messages, (list, tuple)) or not 1 <= len(messages) <= 40:
            raise ValueError("messages must contain between 1 and 40 entries")
        normalized = []
        total_chars = 0
        for item in messages:
            if not isinstance(item, ChatMessage) or item.role not in {"system", "user", "assistant"}:
                raise ValueError("unsupported chat message")
            if not isinstance(item.content, str) or not item.content.strip():
                raise ValueError("message content must be non-empty text")
            total_chars += len(item.content)
            if total_chars > self._config.max_input_chars:
                raise ValueError("chat input exceeds configured limit")
            normalized.append({"role": item.role, "content": item.content})

        payload = json.dumps({
            "model": self._config.model,
            "messages": normalized,
            "max_tokens": self._config.max_output_tokens,
            "stream": False,
        }, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(
            self._config.endpoint,
            data=payload,
            headers={
                "Authorization": "Bearer " + self._config.api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            raw = self._transport(
                request, self._config.timeout_seconds, self._config.max_response_bytes
            )
        except ProviderRequestError:
            raise
        except Exception:
            # Injected transports and alternate HTTP stacks must not leak internals.
            raise ProviderRequestError("model provider request failed") from None
        if not isinstance(raw, bytes) or len(raw) > self._config.max_response_bytes:
            raise ProviderRequestError("model provider response is invalid or too large")
        try:
            data = json.loads(raw.decode("utf-8"))
            choices = data["choices"]
            message = choices[0]["message"]
            content = message["content"]
        except (UnicodeDecodeError, json.JSONDecodeError, KeyError, IndexError, TypeError):
            raise ProviderRequestError("model provider returned an invalid response") from None
        if not isinstance(content, str) or not content.strip() or len(content) > 32_000:
            raise ProviderRequestError("model provider returned an invalid response")
        return content.strip()
