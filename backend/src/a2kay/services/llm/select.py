"""Provider selection — a2kay's registry policy over the `any-llm` package (ADR 0019).

The adapters + factory live in `any-llm`; a2kay owns two things here: reading its
machine-local ``registry.yml`` (config policy) and translating `any-llm`'s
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
from typing import TYPE_CHECKING, Protocol, cast, runtime_checkable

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
    """a2kay's own LLM seam type — the *sync* contract ``ctx.llm`` exposes to jobs.

    Previously this name was re-exported straight from `any-llm`. It is declared
    here now because a2kay's seam is deliberately narrower than `any-llm`'s
    provider protocol (sync, flat prompt, plain ``str``) and no longer coincides
    with it: `any-llm` (then named `anyllm`) v0.2.0 went async + structured. Owning the type keeps the
    job-facing contract stable across `any-llm` releases and keeps the sync/async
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
    """Wrap an `any-llm` provider, translating ``AnyLLMError`` → a2kay ``LLMError``.

    Also the sync/async bridge. `any-llm` (then named `anyllm`) v0.2.0 replaced the sync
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
#: The program each CLI provider runs: its folder is what the PATH rescue looks for.
_CLI_PROGRAMS = {"claude-code-cli": "claude", "codex-cli": "codex"}


def _cli_dirs(cfg: dict[str, object]) -> list[str]:
    configured = cfg.get("cli_dirs")
    extra: list[str] = [str(d) for d in cast("list[object]", configured)] if isinstance(configured, list) else []
    return [str(Path(d).expanduser()) for d in (*extra, *_WELL_KNOWN_CLI_DIRS)]


def _env_with_cli(cfg: dict[str, object], cli: str) -> dict[str, str]:
    """A copy of the process environment whose PATH reaches the provider's program (``cli``) when a2kay can find it.

    A server started by launchd or from a cron-like parent inherits a bare PATH; the CLI's folder is
    then appended, so a restart from any parent works. The process environment itself is untouched.
    """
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


def select_provider(registry_path: Path, provider: str | None = None) -> LLMAdapter:
    """Return the adapter for ``provider`` (a job's own pin, e.g. ``codex-cli``), else the registry's, else the default.

    Raises NoProviderError if the provider is unusable."""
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
    return _A2kayLLMAdapter(inner)


__all__ = ["LLMAdapter", "select_provider"]
