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
from typing import TYPE_CHECKING, Any

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from a2kay.app import init_vault

if TYPE_CHECKING:
    from pathlib import Path

_FROZEN_MCP_TOOLS = {
    "entity_create",
    "entity_update",
    "entity_delete",
    "entity_move",
    "entity_read",
    "search",
    "graph_query",
    "graph_validate_vault",
    "meta_intro",
    "meta_feedback",
    "entity_download",
    "entity_fetch_resource",
}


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

    async def _drive() -> dict[str, Any]:
        async with Client(transport) as client:
            tools = {t.name for t in await client.list_tools()}
            await client.call_tool(
                "entity_create",
                {"type": "project", "id": "p1", "slug": "p1", "frontmatter": {"title": "Smoke"}},
            )
            read = await client.call_tool("entity_read", {"type": "project", "id": "p1"})
            err = await client.call_tool("entity_read", {"type": "project", "id": "ghost"}, raise_on_error=False)
            return {"tools": tools, "read": read, "err": err}

    out = asyncio.run(_drive())

    # The flipped entrypoint serves exactly the frozen twelve.
    assert out["tools"] == _FROZEN_MCP_TOOLS

    # The write round-trips: the created title survives the real wire.
    read = out["read"]
    read_text = read.content[0].text if read.content else ""
    assert "Smoke" in read_text
    assert isinstance(read.structured_content, dict)
    assert read.structured_content["id"] == "p1"

    # Invariant B holds over real stdio: a typed error is an is_error result with the
    # machine-readable envelope in structured_content, not an opaque -32000.
    err = out["err"]
    assert err.is_error is True
    assert err.structured_content["error"]["type"] == "NotFoundError"
