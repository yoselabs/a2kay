"""End-to-end: `a2kay serve` over a real stdio subprocess (sunset Phase 4 flip).

The other serve tests drive `build_serve_server` through an in-memory
`fastmcp.Client`. This one closes the last gap: it launches the actual
`python -m a2kay serve` process the way a Claude Code MCP session does — a real
stdio transport, real handshake — and proves the flipped entrypoint boots, serves
the frozen twelve, round-trips a write→read, and preserves the typed-error
envelope (Invariant B) over the wire. It is the regression guard for the live
`__main__` serve flip; if the routing or the FastMCP composition broke, an
in-memory test could still pass while real sessions fail.
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import TYPE_CHECKING, TypedDict

from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from mcp.types import TextContent

from a2kay.app import init_vault
from tests._helpers import structured

if TYPE_CHECKING:
    from pathlib import Path

    from fastmcp.client.client import CallToolResult

# mcp-surface (mcp-wire-v2): exactly these eight, with no router prefix.
_FROZEN_MCP_TOOLS = {"read", "find", "create", "update", "delete", "attachment", "intro", "feedback"}


class _Drive(TypedDict):
    tools: set[str]
    read: CallToolResult
    err: CallToolResult


def _transport(tmp_path: Path) -> StdioTransport:
    vault = tmp_path / "vault"
    cfg = tmp_path / "config"
    vault.mkdir()
    cfg.mkdir()
    init_vault(vault_root=vault, config_root=cfg)
    return StdioTransport(
        command=sys.executable,
        args=["-m", "a2kay", "serve"],
        cwd=str(vault),
        env={**os.environ, "A2KAY_CONFIG_HOME": str(cfg)},
    )


def test_a2kay_serve_boots_and_serves_over_real_stdio(tmp_path: Path) -> None:
    transport = _transport(tmp_path)

    async def _drive() -> _Drive:
        async with Client(transport) as client:
            tools = {t.name for t in await client.list_tools()}
            await client.call_tool("create", {"type": "project", "body": "Notes.\n", "id": "p1", "title": "Smoke"})
            read = await client.call_tool("read", {"ref": "project/p1"})
            err = await client.call_tool("read", {"ref": "project/ghost"}, raise_on_error=False)
            return _Drive(tools=tools, read=read, err=err)

    out = asyncio.run(_drive())

    # The flipped entrypoint serves exactly the frozen eight.
    assert out["tools"] == _FROZEN_MCP_TOOLS

    # The write round-trips: the created title survives the real wire.
    read = out["read"]
    first = read.content[0] if read.content else None
    read_text = first.text if isinstance(first, TextContent) else ""
    assert "Smoke" in read_text
    assert structured(read)["ref"] == "project/p1"

    # Invariant B holds over real stdio: a typed error is an is_error result with the
    # machine-readable envelope in structured_content, not an opaque -32000.
    err = out["err"]
    assert err.is_error is True
    assert err.structured_content is not None
    assert err.structured_content["error"]["code"] == "not_found"
