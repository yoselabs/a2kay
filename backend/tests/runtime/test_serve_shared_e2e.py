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
    server = build_serve_server(c, transport="http", enable_spoke=False)

    async def scenario() -> None:
        async with serve_mcp(server.http_app(path=MCP_PATH)) as url:
            ca = Client(StreamableHttpTransport(url))
            cb = Client(StreamableHttpTransport(url))
            async with ca, cb:
                wa, wb = await asyncio.gather(_create(ca, "501", "from-A"), _create(cb, "502", "from-B"))
                assert not wa.is_error, wa.content
                assert not wb.is_error, wb.content
                ra, rb = await asyncio.gather(
                    ca.call_tool("read", {"ref": "project/502"}),
                    cb.call_tool("read", {"ref": "project/501"}),
                )
                assert structured(ra)["ref"] == "project/502"
                assert structured(rb)["ref"] == "project/501"

    asyncio.run(scenario())
