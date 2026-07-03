"""Provider selection from machine-local registry.yml (ADR 0019).

registry.yml ``llm:`` shape (all optional; default provider is claude-code-cli)::

    llm:
      provider: claude-code-cli   # | anthropic-api
      anthropic_api:
        api_key_env: ANTHROPIC_API_KEY
"""

from __future__ import annotations

from pathlib import Path

from ruamel.yaml import YAML

from a2kay.core.typed_errors import NoProviderError
from a2kay.services.llm.anthropic_api import AnthropicApiAdapter
from a2kay.services.llm.base import LLMAdapter
from a2kay.services.llm.claude_code_cli import ClaudeCodeCliAdapter

_yaml = YAML(typ="safe")
_DEFAULT_PROVIDER = "claude-code-cli"


def _read_llm_config(registry_path: Path) -> dict:
    if not registry_path.exists():
        return {}
    data = _yaml.load(registry_path.read_text(encoding="utf-8"))
    llm = data.get("llm") if isinstance(data, dict) else None
    return dict(llm) if isinstance(llm, dict) else {}


def select_provider(registry_path: Path) -> LLMAdapter:
    """Return the configured adapter. Raises NoProviderError if it is unusable."""
    cfg = _read_llm_config(registry_path)
    provider = str(cfg.get("provider") or _DEFAULT_PROVIDER)

    if provider == "anthropic-api":
        raw = cfg.get("anthropic_api")
        api_cfg: dict = raw if isinstance(raw, dict) else {}
        adapter: LLMAdapter = AnthropicApiAdapter(api_key_env=str(api_cfg.get("api_key_env", "ANTHROPIC_API_KEY")))
    elif provider == "claude-code-cli":
        adapter = ClaudeCodeCliAdapter()
    else:
        raise NoProviderError(f"unknown LLM provider: {provider!r}", hint="use claude-code-cli or anthropic-api")

    if not adapter.available():
        raise NoProviderError(
            f"LLM provider {provider!r} is configured but not usable on this machine",
            hint="install the CLI or set the API key",
        )
    return adapter


__all__ = ["select_provider"]
