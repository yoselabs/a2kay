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

    assert out["tools"] == _FROZEN_MCP_TOOLS

    read = out["read"]
    first = read.content[0] if read.content else None
    read_text = first.text if isinstance(first, TextContent) else ""
    assert "Smoke" in read_text
    assert structured(read)["ref"] == "project/p1"

    err = out["err"]
    assert err.is_error is True
    assert err.structured_content is not None
    assert err.structured_content["error"]["code"] == "not_found"
