from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from a2kay.serve import build_serve_server
from a2kay.transport.endpoint import MCP_PATH, serve_mcp
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from fastmcp.client.client import CallToolResult

    from a2kay.services.audit.store import AuditEntry

pytestmark = pytest.mark.net


async def _create(client: Client, id_: str) -> CallToolResult:
    return await client.call_tool(
        "create",
        {"type": "project", "body": "Notes.\n", "id": id_, "title": id_},
    )


def test_concurrent_sessions_carry_distinct_principals(tmp_path: Path) -> None:
    c = init_and_build("audit-principal", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    server = build_serve_server(c, transport="http", enable_spoke=False)
    rows: list[AuditEntry] = []

    async def scenario() -> None:
        async with serve_mcp(server.http_app(path=MCP_PATH)) as url:
            ca = Client(StreamableHttpTransport(url))
            cb = Client(StreamableHttpTransport(url))
            async with ca, cb:
                wa, wb = await asyncio.gather(_create(ca, "601"), _create(cb, "602"))
                assert not wa.is_error, wa.content
                assert not wb.is_error, wb.content
            rows.extend(c.audit.query(verb="entity.create"))

    asyncio.run(scenario())

    sessions = {r.session_id for r in rows}
    assert None not in sessions, sessions
    assert len(sessions) == 2, sessions
    assert all((r.principal or "").startswith("mcp:") for r in rows)
