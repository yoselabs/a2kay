"""Which clients can reach a2kay — what the menu bar shows under the vault and inbox lines.

A client is **installed** when its program is found and **connected** when its own config
names an ``a2kay`` server. Both are read, never written. The mechanism, and where each
client keeps its config, is ``mcp-clients``; this module names the server and owns the
menu's wording.
"""

from __future__ import annotations

import enum
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

import mcp_clients

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

_SERVER = "a2kay"


class ClientState(enum.StrEnum):
    connected = "✓ connected"
    not_connected = "not connected"
    not_installed = "not installed"


_WORDING = {
    mcp_clients.ClientState.connected: ClientState.connected,
    mcp_clients.ClientState.not_connected: ClientState.not_connected,
    mcp_clients.ClientState.not_installed: ClientState.not_installed,
}


@dataclass(frozen=True)
class ClientStatus:
    name: str
    state: ClientState


def client_statuses(
    home: Path,
    *,
    env: Mapping[str, str] = os.environ,
    applications: Sequence[Path] | None = None,
) -> tuple[ClientStatus, ...]:
    """Every client the shelf's mcp-clients knows (Claude Code, Claude Desktop, OpenCode, Codex), in menu order."""
    return tuple(
        ClientStatus(s.name, _WORDING[s.state]) for s in mcp_clients.client_statuses(_SERVER, home, applications=applications, env=env)
    )


__all__ = ["ClientState", "ClientStatus", "client_statuses"]
