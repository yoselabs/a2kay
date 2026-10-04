"""Which clients can reach a2kay — what the menu bar shows under the vault and inbox lines.

A client is **installed** when its program is found and **connected** when its own config names an
``a2kay`` server. Both are read, never written: connecting is ``a2kay connect``'s job. The menu bar
runs under launchd, whose PATH misses ``~/.local/bin`` and ``~/.opencode/bin``, so each program is
also looked for in the folder its installer puts it in.
"""

from __future__ import annotations

import enum
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence


class ClientState(enum.StrEnum):
    connected = "✓ connected"
    not_connected = "not connected"
    not_installed = "not installed"


@dataclass(frozen=True)
class ClientStatus:
    name: str
    state: ClientState


def _servers(config: Path, key: str) -> dict[str, object]:
    """The server table under ``key`` in a JSON config; empty when absent or unreadable."""
    try:
        doc: object = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    table = doc.get(key) if isinstance(doc, dict) else None
    return table if isinstance(table, dict) else {}


def _state(*, installed: bool, config: Path, key: str) -> ClientState:
    if not installed:
        return ClientState.not_installed
    return ClientState.connected if "a2kay" in _servers(config, key) else ClientState.not_connected


def client_statuses(
    home: Path,
    *,
    which: Callable[[str], str | None] = shutil.which,
    applications: Sequence[Path] | None = None,
) -> tuple[ClientStatus, ...]:
    """Claude Code, Claude Desktop and OpenCode, in menu order. ``applications`` are the
    folders searched for ``Claude.app``: ``~/Applications`` and ``/Applications`` by default."""

    def program(name: str, folder: str) -> bool:
        return which(name) is not None or (home / folder / name).exists()

    folders = applications if applications is not None else (home / "Applications", Path("/Applications"))
    return (
        ClientStatus(
            "Claude Code",
            _state(installed=program("claude", ".local/bin"), config=home / ".claude.json", key="mcpServers"),
        ),
        ClientStatus(
            "Claude Desktop",
            _state(
                installed=any((folder / "Claude.app").exists() for folder in folders),
                config=home / "Library/Application Support/Claude/claude_desktop_config.json",
                key="mcpServers",
            ),
        ),
        ClientStatus(
            "OpenCode",
            _state(installed=program("opencode", ".opencode/bin"), config=home / ".config/opencode/opencode.json", key="mcp"),
        ),
    )


__all__ = ["ClientState", "ClientStatus", "client_statuses"]
