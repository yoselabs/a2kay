"""e2e: one always-on serve process is shared by concurrent clients (owner bridge).

The core promise of ``serve-local-owner-bridge``: a single serve process owns the
DuckDB sidecars and MANY clients attach over loopback TCP — so two Claude Code
sessions no longer collide on DuckDB's single-writer lock. This stands up the real
agent-surface serve server (:func:`build_serve_server`, the shipped ``serve`` path)
over an ephemeral loopback port and drives two concurrent FastMCP clients: each
creates a distinct entity and reads the OTHER's, proving one shared store and no
lock conflict.

Why this is the whole point: the lock is *inter-process*, so two separate
sessions each opening the DuckDBs collide (covered by ``core/vault/test_owner_lock.py``);
attaching to one shared server is the fix. Driven on one event loop (a2kay uses
``asyncio.run``, no pytest-asyncio). The serve lifespan runs here too, so the test
also exercises Invariant-D teardown (services + stores closed in order on exit).
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from a2kay.serve import build_serve_server
from a2kay.transport.endpoint import MCP_PATH, serve_mcp
from tests._helpers import structured
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from fastmcp.client.client import CallToolResult

pytestmark = pytest.mark.net


async def _create(client: Client, id_: str, title: str) -> CallToolResult:
    return await client.call_tool(
        "create",
        {"type": "project", "body": "Notes.\n", "id": id_, "title": title},
    )


def test_two_concurrent_clients_share_one_serve_process(tmp_path: Path) -> None:
    c = init_and_build("shared", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    # The real shipped serve server (agent surface); no spoke needed for this proof.
    server = build_serve_server(c, transport="http", enable_spoke=False)

    async def scenario() -> None:
        async with serve_mcp(server.http_app(path=MCP_PATH)) as url:
            # Two independent MCP clients = the two Claude Code sessions.
            ca = Client(StreamableHttpTransport(url))
            cb = Client(StreamableHttpTransport(url))
            async with ca, cb:
                wa, wb = await asyncio.gather(_create(ca, "501", "from-A"), _create(cb, "502", "from-B"))
                assert not wa.is_error, wa.content
                assert not wb.is_error, wb.content
                # Each session reads the OTHER's write → one shared single-writer store.
                ra, rb = await asyncio.gather(
                    ca.call_tool("read", {"ref": "project/502"}),
                    cb.call_tool("read", {"ref": "project/501"}),
                )
                assert structured(ra)["ref"] == "project/502"
                assert structured(rb)["ref"] == "project/501"

    asyncio.run(scenario())
