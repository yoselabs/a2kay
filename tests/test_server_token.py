"""Agent-surface bearer token: mint-once, stable, and a gate that refuses without it.

The shared local server binds loopback TCP, which (unlike a 0700 UDS) any same-host
process can dial — so the agent surface is gated by a static per-instance token. It
is minted once to a 0600 file under the instance's derived root and reused across
restarts, so the ``.mcp.json`` recipe (``${A2KAY_TOKEN}``) survives a server bounce.
The gate's lifespan pass-through and JSON refusal are the shelf's `asgi-token-gate` tests.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.layout import VaultLayout
from a2kay.transport.server_token import resolve_server_token

if TYPE_CHECKING:
    from pathlib import Path


def _layout(tmp_path: Path) -> VaultLayout:
    return VaultLayout.resolve("default", tmp_path / "vault", tmp_path / "config")


def test_token_is_minted_once_and_stable(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    first = resolve_server_token(layout)
    assert first  # a non-empty secret
    assert resolve_server_token(layout) == first  # reused across calls (survives a restart)


def test_token_file_is_0600(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    resolve_server_token(layout)
    path = layout.derived_root / "agent.token"
    assert path.exists()
    assert (path.stat().st_mode & 0o777) == 0o600  # owner-only
