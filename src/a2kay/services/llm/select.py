"""Provider selection — a2kay's registry policy over the `anyllm` package (ADR 0019).

The adapters + factory live in `anyllm`; a2kay owns two things here: reading its
machine-local ``registry.yml`` (config policy) and translating `anyllm`'s
``AnyLLMError`` into a2kay's typed errors at the seam (so the error dispatcher and
`ctx.llm` callers keep seeing ``NoProviderError`` / ``LLMError``).

registry.yml ``llm:`` shape (all optional; default provider is claude-code-cli)::

    llm:
      provider: claude-code-cli   # | anthropic-api
      cli_dirs: [~/tools/bin]     # extra folders searched for the provider's CLI (``claude``)
      anthropic_api:
        api_key_env: ANTHROPIC_API_KEY
"""

from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, cast, runtime_checkable

from anyllm import AnyLLMError, build_adapter
from anyllm.select import DEFAULT_PROVIDER
from ruamel.yaml import YAML

from a2kay.core.typed_errors import LLMError, NoProviderError

if TYPE_CHECKING:
    from anyllm import LLMProvider

_yaml = YAML(typ="safe")


def _read_llm_config(registry_path: Path) -> dict[str, Any]:
    if not registry_path.exists():
        return {}
    data = _yaml.load(registry_path.read_text(encoding="utf-8"))
    llm = data.get("llm") if isinstance(data, dict) else None
    return dict(llm) if isinstance(llm, dict) else {}


@runtime_checkable
class LLMAdapter(Protocol):
    """a2kay's own LLM seam type — the *sync* contract ``ctx.llm`` exposes to jobs.

    Previously this name was re-exported straight from `anyllm`. It is declared
    here now because a2kay's seam is deliberately narrower than `anyllm`'s
    provider protocol (sync, flat prompt, plain ``str``) and no longer coincides
    with it: `anyllm` v0.2.0 went async + structured. Owning the type keeps the
    job-facing contract stable across `anyllm` releases and keeps the sync/async
    translation in exactly one place (:class:`_A2kayLLMAdapter`).
    """

    name: str

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        """Complete ``prompt``. Raises a2kay's ``LLMError`` on provider failure."""
        ...

    def available(self) -> bool:
        """Cheap probe: is this provider usable on this machine right now?"""
        ...


class _A2kayLLMAdapter:
    """Wrap an `anyllm` provider, translating ``AnyLLMError`` → a2kay ``LLMError``.

    Also the sync/async bridge. `anyllm` v0.2.0 replaced the sync
    ``LLMAdapter.complete(prompt) -> str`` with an async
    ``LLMProvider.complete(*, user, ...) -> Completion``. a2kay's job surface is
    deliberately synchronous (jobs are plain sync functions run in a subprocess;
    :mod:`a2kay.jobsdk.ctx` already drives async routers with
    ``asyncio.run``), so the seam keeps the sync ``complete(prompt) -> str`` shape
    every job and stub relies on and drives the coroutine here — the same
    convention, one layer down.
    """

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


#: Folders a CLI installer uses and a launchd/systemd-started server's PATH omits (the 2026-11 write-call-minutes failure).
_WELL_KNOWN_CLI_DIRS = ("~/.local/bin", "~/.claude/local", "/opt/homebrew/bin", "/usr/local/bin")
_CLI_PROGRAM = "claude"


def _cli_dirs(cfg: dict[str, Any]) -> list[str]:
    configured = cfg.get("cli_dirs")
    extra: list[str] = [str(d) for d in cast("list[object]", configured)] if isinstance(configured, list) else []
    return [str(Path(d).expanduser()) for d in (*extra, *_WELL_KNOWN_CLI_DIRS)]


def _env_with_cli(cfg: dict[str, Any]) -> dict[str, str]:
    """A copy of the process environment whose PATH reaches ``claude`` when a2kay can find it.

    A server started by launchd or from a cron-like parent inherits a bare PATH; the CLI's folder is
    then appended, so a restart from any parent works. The process environment itself is untouched.
    """
    env = dict(os.environ)
    path = env.get("PATH", "")
    if shutil.which(_CLI_PROGRAM, path=path):
        return env
    for folder in _cli_dirs(cfg):
        if shutil.which(_CLI_PROGRAM, path=folder):
            env["PATH"] = f"{path}{os.pathsep}{folder}" if path else folder
            break
    return env


def _unusable_message(provider: str, env: dict[str, str], original: str) -> str:
    if provider != "claude-code-cli":
        return original
    return (
        f"{original}: no `{_CLI_PROGRAM}` program on the server's PATH ({env.get('PATH', '')!r}) or in "
        f"{', '.join(_cli_dirs({}))}. Put its folder on the server's PATH, or list it under `llm.cli_dirs` in registry.yml"
    )


def select_provider(registry_path: Path) -> LLMAdapter:
    """Return the configured adapter (a2kay registry policy). Raises NoProviderError if unusable."""
    cfg = _read_llm_config(registry_path)
    provider = str(cfg.get("provider") or DEFAULT_PROVIDER)
    env = _env_with_cli(cfg)
    try:
        inner = build_adapter(provider, cfg, env=env)
    except AnyLLMError as exc:
        text = str(exc)
        if "not usable" in text:
            text = _unusable_message(provider, env, text)
        raise NoProviderError(text, hint=exc.hint) from exc
    return _A2kayLLMAdapter(inner)


__all__ = ["LLMAdapter", "select_provider"]
