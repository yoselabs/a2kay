"""anthropic-api adapter — per-token Messages API via httpx (ADR 0019).

Secondary provider. Uses the existing ``httpx`` dep; the key comes from
machine-local config (an env-var name or literal), never the vault.
"""

from __future__ import annotations

import os

import httpx

from a2kay.core.typed_errors import LLMError

_API_URL = "https://api.anthropic.com/v1/messages"
_API_VERSION = "2023-06-01"
_DEFAULT_MODEL = "claude-sonnet-4-6"


class AnthropicApiAdapter:
    name = "anthropic-api"

    def __init__(self, *, api_key_env: str = "ANTHROPIC_API_KEY", api_key: str | None = None, max_tokens: int = 4096) -> None:
        self._api_key_env = api_key_env
        self._api_key = api_key
        self._max_tokens = max_tokens

    def _key(self) -> str | None:
        return self._api_key or os.environ.get(self._api_key_env)

    def available(self) -> bool:
        return bool(self._key())

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        key = self._key()
        if not key:
            raise LLMError(
                f"no Anthropic API key (env {self._api_key_env})",
                retryable=False,
                hint="set the key or configure another provider",
            )
        try:
            resp = httpx.post(
                _API_URL,
                headers={"x-api-key": key, "anthropic-version": _API_VERSION, "content-type": "application/json"},
                json={
                    "model": model or _DEFAULT_MODEL,
                    "max_tokens": self._max_tokens,
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=120.0,
            )
        except httpx.HTTPError as exc:
            raise LLMError(f"Anthropic API request failed: {exc}", retryable=True) from exc
        if resp.status_code != 200:
            raise LLMError(f"Anthropic API {resp.status_code}: {resp.text[:300]}", retryable=resp.status_code >= 500)
        return _extract_text(resp.json())


def _extract_text(payload: dict) -> str:
    blocks = payload.get("content") if isinstance(payload, dict) else None
    if isinstance(blocks, list):
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
        if text:
            return text
    raise LLMError(f"Anthropic API response lacked text content: {payload!r}"[:300], retryable=False)


__all__ = ["AnthropicApiAdapter"]
