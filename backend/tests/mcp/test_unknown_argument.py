"""An argument the tool does not have says the client's tool list is stale (mcp-surface).

Removing `update.unset` froze every agent whose client had cached the old schema: each call
sent `unset` and failed with pydantic's "Unexpected keyword argument" and no next step.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from fastmcp import Client
from fastmcp.client.client import CallToolResult
from mcp.types import TextContent

from a2kay.mcp.server import fastmcp_server_from_components
from tests._helpers import as_list, dig, run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


def _text(res: CallToolResult) -> str:
    block = res.content[0]
    assert isinstance(block, TextContent)
    return block.text


def test_a_removed_argument_is_unknown_and_says_to_reconnect(tmp_path: Path) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")
    made = run(c.entity_router.create(type_="project", id_="1", title="P", body="Notes.\n"))

    async def _call() -> CallToolResult:
        async with Client(fastmcp_server_from_components(c)) as client:
            args = {"ref": "project/1", "version": made.version, "fields": {"status": "open"}, "unset": None}
            result = await client.call_tool("update", args, raise_on_error=False)
            assert isinstance(result, CallToolResult)
            return result

    res = asyncio.run(_call())

    error = dig(res.structured_content, "error")
    assert dig(error, "code") == "unknown_argument"
    assert dig(error, "details", "argument") == "unset"
    assert dig(error, "details", "tool") == "update"
    assert "fields" in as_list(dig(error, "details", "takes"))
    assert "/mcp" in str(dig(error, "hint"))
    assert "update has no argument 'unset'" in _text(res)


def test_a_tool_the_server_lacks_names_the_tools_it_has(tmp_path: Path) -> None:
    """A client that lists `intro` yet gets `Unknown tool` has a list of another server or a prefixed one: the
    refusal says which names this server routes (a2kay-ba8o.54)."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")

    async def _call() -> CallToolResult:
        async with Client(fastmcp_server_from_components(c)) as client:
            result = await client.call_tool("a2kay_find", {}, raise_on_error=False)
            assert isinstance(result, CallToolResult)
            return result

    res = asyncio.run(_call())

    assert res.is_error
    error = dig(res.structured_content, "error")
    assert dig(error, "code") == "unknown_tool"
    assert dig(error, "details", "tool") == "a2kay_find"
    assert {"intro", "find", "read", "create", "update"} <= set(as_list(dig(error, "details", "tools")))
    assert "find" in str(dig(error, "hint"))
