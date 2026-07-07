"""Provider selection — a2kay's registry policy over the `anyllm` package (ADR 0019).

The adapters + factory live in `anyllm`; a2kay owns two things here: reading its
machine-local ``registry.yml`` (config policy) and translating `anyllm`'s
``AnyLLMError`` into a2kay's typed errors at the seam (so the error dispatcher and
`ctx.llm` callers keep seeing ``NoProviderError`` / ``LLMError``).

registry.yml ``llm:`` shape (all optional; default provider is claude-code-cli)::

    llm:
      provider: claude-code-cli   # | anthropic-api
      anthropic_api:
        api_key_env: ANTHROPIC_API_KEY
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from anyllm import AnyLLMError, LLMAdapter, build_adapter
from anyllm.select import DEFAULT_PROVIDER
from ruamel.yaml import YAML

from a2kay.core.typed_errors import LLMError, NoProviderError

if TYPE_CHECKING:
    from pathlib import Path

_yaml = YAML(typ="safe")


def _read_llm_config(registry_path: Path) -> dict:
    if not registry_path.exists():
        return {}
    data = _yaml.load(registry_path.read_text(encoding="utf-8"))
    llm = data.get("llm") if isinstance(data, dict) else None
    return dict(llm) if isinstance(llm, dict) else {}


class _A2kayLLMAdapter:
    """Wrap an `anyllm` adapter, translating ``AnyLLMError`` → a2kay ``LLMError``."""

    def __init__(self, inner: LLMAdapter) -> None:
        self._inner = inner
        self.name = inner.name

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        try:
            return self._inner.complete(prompt, model=model)
        except AnyLLMError as exc:
            raise LLMError(str(exc), retryable=exc.retryable, hint=exc.hint) from exc

    def available(self) -> bool:
        return self._inner.available()


def select_provider(registry_path: Path) -> LLMAdapter:
    """Return the configured adapter (a2kay registry policy). Raises NoProviderError if unusable."""
    cfg = _read_llm_config(registry_path)
    provider = str(cfg.get("provider") or DEFAULT_PROVIDER)
    try:
        inner = build_adapter(provider, cfg)
    except AnyLLMError as exc:
        raise NoProviderError(str(exc), hint=exc.hint) from exc
    return _A2kayLLMAdapter(inner)


__all__ = ["select_provider"]
