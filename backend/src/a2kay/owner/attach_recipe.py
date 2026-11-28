"""The client attach recipe — the exact `.mcp.json` entry to reach the shared server.

Once one long-lived `a2kay serve --transport http` daemon owns the vault, every
other session attaches to it as a pure client. The one thing a human must get right
is the `.mcp.json` entry (url + port) — hand-editing it is the footgun this retires.
This module is the single source of that entry, shared by the CLI (`a2kay snippet`)
and the menu-bar shell's "Copy .mcp.json snippet". The server holds no token (ADR 0066).
"""

from __future__ import annotations

import json

from a2kay.core.ports import DEFAULT_PORT
from a2kay.transport.endpoint import LOOPBACK, MCP_PATH


def server_name(instance: str) -> str:
    """The `mcpServers` key: `a2kay` for the default instance, `a2kay-<instance>` else.

    A distinct key per instance lets two daemons (e.g. `default` + `work`) coexist in
    one `.mcp.json` without one entry overwriting the other.
    """
    return "a2kay" if instance == "default" else f"a2kay-{instance}"


def build_attach_entry(*, instance: str = "default", host: str = LOOPBACK, port: int = DEFAULT_PORT) -> dict[str, object]:
    """The `mcpServers.<name>` http block a client needs to attach to the shared server."""
    return {"mcpServers": {server_name(instance): {"type": "http", "url": f"http://{host}:{port}{MCP_PATH}"}}}


def mcp_json_snippet(*, instance: str = "default", host: str = LOOPBACK, port: int = DEFAULT_PORT) -> str:
    """A pretty-printed `.mcp.json` snippet to paste."""
    return json.dumps(build_attach_entry(instance=instance, host=host, port=port), indent=2)


__all__ = ["build_attach_entry", "mcp_json_snippet", "server_name"]
