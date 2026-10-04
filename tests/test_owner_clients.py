"""Which clients can reach a2kay: installed (the program is found) and connected (its config
names an `a2kay` server). Driven against a temp home, never the real one."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from a2kay.owner.clients import ClientState, client_statuses

if TYPE_CHECKING:
    from pathlib import Path


def _write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) if not isinstance(data, str) else data, encoding="utf-8")


def _states(home: Path, on_path: dict[str, str] | None = None) -> dict[str, ClientState]:
    found = on_path or {}
    return {c.name: c.state for c in client_statuses(home, which=found.get, applications=(home / "Applications",))}


def test_nothing_installed(tmp_path: Path) -> None:
    assert set(_states(tmp_path).values()) == {ClientState.not_installed}


def test_one_client_of_each_state(tmp_path: Path) -> None:
    _write(tmp_path / ".claude.json", {"mcpServers": {"a2kay": {"type": "http"}}})
    (tmp_path / "Applications" / "Claude.app").mkdir(parents=True)
    _write(tmp_path / "Library/Application Support/Claude/claude_desktop_config.json", {"preferences": {}})
    states = _states(tmp_path, {"claude": "/opt/bin/claude"})
    assert states == {
        "Claude Code": ClientState.connected,
        "Claude Desktop": ClientState.not_connected,
        "OpenCode": ClientState.not_installed,
    }


def test_programs_in_their_install_folders_count_without_path(tmp_path: Path) -> None:
    """launchd's PATH misses ~/.local/bin and ~/.opencode/bin; the menu must still see them."""
    for rel in (".local/bin/claude", ".opencode/bin/opencode"):
        _write(tmp_path / rel, "")
    states = _states(tmp_path)
    assert states["Claude Code"] is ClientState.not_connected
    assert states["OpenCode"] is ClientState.not_connected


def test_desktop_and_opencode_connected(tmp_path: Path) -> None:
    (tmp_path / "Applications" / "Claude.app").mkdir(parents=True)
    _write(tmp_path / "Library/Application Support/Claude/claude_desktop_config.json", {"mcpServers": {"a2kay": {}}})
    _write(tmp_path / ".config/opencode/opencode.json", {"mcp": {"a2kay": {"type": "remote"}}})
    states = _states(tmp_path, {"opencode": "/opt/bin/opencode"})
    assert states["Claude Desktop"] is ClientState.connected
    assert states["OpenCode"] is ClientState.connected


def test_an_unreadable_config_reads_as_not_connected(tmp_path: Path) -> None:
    _write(tmp_path / ".claude.json", "{ not json")
    assert _states(tmp_path, {"claude": "/opt/bin/claude"})["Claude Code"] is ClientState.not_connected
