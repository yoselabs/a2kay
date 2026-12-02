"""An argument the tool does not have says the client's tool list is stale (mcp-surface).

Removing `update.unset` froze every agent whose client had cached the old schema: each call
sent `unset` and failed with pydantic's "Unexpected keyword argument" and no next step.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from fastmcp import Client

from a2kay.mcp.server import fastmcp_server_from_components
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


def test_a_removed_argument_is_unknown_and_says_to_reconnect(tmp_path: Path) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")
    made = run(c.entity_router.create(type_="project", id_="1", title="P", body="Notes.\n"))

    async def _call() -> Any:
        async with Client(fastmcp_server_from_components(c)) as client:
            args = {"ref": "project/1", "version": made.version, "fields": {"status": "open"}, "unset": None}
            return await client.call_tool("update", args, raise_on_error=False)

    res = asyncio.run(_call())

    error = res.structured_content["error"]
    assert error["code"] == "unknown_argument"
    assert error["details"]["argument"] == "unset"
    assert error["details"]["tool"] == "update"
    assert "fields" in error["details"]["takes"]
    assert "/mcp" in error["hint"]
    assert "update has no argument 'unset'" in res.content[0].text


def test_a_tool_the_server_lacks_names_the_tools_it_has(tmp_path: Path) -> None:
    """A client that lists `intro` yet gets `Unknown tool` has a list of another server or a prefixed one: the
    refusal says which names this server routes (a2kay-ba8o.54)."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")

    async def _call() -> Any:
        async with Client(fastmcp_server_from_components(c)) as client:
            return await client.call_tool("a2kay_find", {}, raise_on_error=False)

    res = asyncio.run(_call())

    assert res.is_error
    error = res.structured_content["error"]
    assert error["code"] == "unknown_tool"
    assert error["details"]["tool"] == "a2kay_find"
    assert {"intro", "find", "read", "create", "update"} <= set(error["details"]["tools"])
    assert "find" in error["hint"]
