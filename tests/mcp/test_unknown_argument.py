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
    assert error["details"] == {"argument": "unset", "tool": "update"}
    assert "/mcp" in error["hint"]
    assert "update has no argument 'unset'" in res.content[0].text
