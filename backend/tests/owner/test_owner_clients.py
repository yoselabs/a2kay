"""a2kay's policy over mcp-clients: the server it looks for is `a2kay`, and the menu's
wording. The client table and its rules are tested in the shelf."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from a2kay.owner.clients import ClientState, client_statuses

if TYPE_CHECKING:
    from pathlib import Path


def _bin(root: Path, tool: str) -> Path:
    folder = root / "bin"
    folder.mkdir(exist_ok=True)
    (folder / tool).write_text("#!/bin/sh\n", encoding="utf-8")
    (folder / tool).chmod(0o755)
    return folder


def test_a_client_naming_a2kay_reads_connected_in_menu_wording(tmp_path: Path) -> None:
    (tmp_path / ".claude.json").write_text(json.dumps({"mcpServers": {"a2kay": {"type": "http"}}}), encoding="utf-8")
    states = {c.name: c.state for c in client_statuses(tmp_path, env={"PATH": str(_bin(tmp_path, "claude"))}, applications=())}
    assert states == {
        "Claude Code": ClientState.connected,
        "Claude Desktop": ClientState.not_installed,
        "OpenCode": ClientState.not_installed,
        "Codex": ClientState.not_installed,
    }
    assert str(ClientState.connected) == "✓ connected"
