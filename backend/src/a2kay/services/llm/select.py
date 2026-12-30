from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast, runtime_checkable

from any_agent import ClaudeHarness, CodexHarness
from any_llm import AnyLLMError, build_adapter
from any_llm.select import DEFAULT_PROVIDER
from ruamel.yaml import YAML

from a2kay.core.typed_errors import LLMError, NoProviderError

if TYPE_CHECKING:
    from any_llm import LLMProvider

_yaml = YAML(typ="safe")


def _read_llm_config(registry_path: Path) -> dict[str, object]:
    if not registry_path.exists():
        return {}
    data = _yaml.load(registry_path.read_text(encoding="utf-8"))
    llm = data.get("llm") if isinstance(data, dict) else None
    return dict(llm) if isinstance(llm, dict) else {}


@runtime_checkable
class LLMAdapter(Protocol):
    name: str

    def complete(self, prompt: str, *, model: str | None = None) -> str: ...

    def available(self) -> bool: ...


class JobLLM(LLMAdapter, Protocol):
    def reject(self, prompt: str, *, model: str | None = None) -> None: ...


class _A2kayLLMAdapter:
    def __init__(self, inner: LLMProvider) -> None:
        self._inner = inner
        self.name = str(inner.name)

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        try:
            completion = asyncio.run(self._inner.complete(user=prompt, model=model))
        except AnyLLMError as exc:
            raise LLMError(str(exc), retryable=exc.retryable, hint=exc.hint, details={"provider": self.name}) from exc
        return completion.text

    def available(self) -> bool:
        return self._inner.available()


_WELL_KNOWN_CLI_DIRS = ("~/.local/bin", "~/.claude/local", "/opt/homebrew/bin", "/usr/local/bin")
_CLI_PROGRAMS = {"claude-code-cli": "claude", "codex-cli": "codex"}


def _cli_dirs(cfg: dict[str, object]) -> list[str]:
    configured = cfg.get("cli_dirs")
    extra: list[str] = [str(d) for d in cast("list[object]", configured)] if isinstance(configured, list) else []
    return [str(Path(d).expanduser()) for d in (*extra, *_WELL_KNOWN_CLI_DIRS)]


def _env_with_cli(cfg: dict[str, object], cli: str) -> dict[str, str]:
    env = dict(os.environ)
    path = env.get("PATH", "")
    if shutil.which(cli, path=path):
        return env
    for folder in _cli_dirs(cfg):
        if shutil.which(cli, path=folder):
            env["PATH"] = f"{path}{os.pathsep}{folder}" if path else folder
            break
    return env


def _unusable_message(cli: str | None, env: dict[str, str], original: str) -> str:
    if cli is None:
        return original
    return (
        f"{original}: no `{cli}` program on the server's PATH ({env.get('PATH', '')!r}) or in "
        f"{', '.join(_cli_dirs({}))}. Put its folder on the server's PATH, or list it under `llm.cli_dirs` in registry.yml"
    )


def select_provider(registry_path: Path, provider: str | None = None, *, require_login: bool = False) -> LLMAdapter:
    cfg = _read_llm_config(registry_path)
    provider = provider or str(cfg.get("provider") or DEFAULT_PROVIDER)
    cli = _CLI_PROGRAMS.get(provider)
    env = _env_with_cli(cfg, cli) if cli else dict(os.environ)
    try:
        inner = build_adapter(provider, cfg, env=env)
    except AnyLLMError as exc:
        text = str(exc)
        if "not usable" in text:
            text = _unusable_message(cli, env, text)
        raise NoProviderError(text, hint=exc.hint) from exc
    if require_login and cli:
        harness = ClaudeHarness(env=env) if cli == "claude" else CodexHarness(env=env)
        logged_in, _ = harness.login_probe(timeout=3.0)
        if logged_in is False:
            message = f"{provider} login is missing or could not be verified"
            raise NoProviderError(message, hint=f"Check `{cli}` login status on this server")
    return _A2kayLLMAdapter(inner)


__all__ = ["JobLLM", "LLMAdapter", "select_provider"]
