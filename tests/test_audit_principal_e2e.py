"""e2e: each session's audited rows carry ITS principal, not a process-wide one.

The owner bridge puts MANY sessions on ONE serve process sharing ONE
``AuditEmitter``. If the principal were baked at emitter construction (the old
behavior), every session's audit row would carry the same value — accountability
would collapse into "the server did it". This proves the fix: the principal is
resolved *per request* from the live MCP session, so two concurrent clients'
``entity.create`` rows carry two DISTINCT, non-null principals.

Driven on one event loop (a2kay uses ``asyncio.run``, no pytest-asyncio). We read
the audit rows straight off the shared store (``c.audit``) since ``admin.audit_log``
is a CLI-only surface, not an agent-surface tool.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from a2kay.app import build_components
from a2kay.net_transport import MCP_PATH, serve_over_tcp
from a2kay.serve import build_serve_server

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.net


async def _create(client: Any, id_: str) -> Any:
    return await client.call_tool(
        "entity_create",
        {"type": "project", "id": id_, "slug": f"p-{id_}", "frontmatter": {"title": id_}},
    )


def test_concurrent_sessions_carry_distinct_principals(tmp_path: Path) -> None:
    c = build_components("audit-principal", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    server = build_serve_server(c, transport="http", enable_spoke=False)
    principals: set[str | None] = set()

    async def scenario() -> None:
        async with serve_over_tcp(server.http_app(path=MCP_PATH)) as url:
            ca = Client(StreamableHttpTransport(url))
            cb = Client(StreamableHttpTransport(url))
            async with ca, cb:
                wa, wb = await asyncio.gather(_create(ca, "601"), _create(cb, "602"))
                assert not wa.is_error, wa.content
                assert not wb.is_error, wb.content
            # Read while the store is still open — serve teardown closes it (Invariant D).
            principals.update(e.principal for e in c.audit.query(verb="entity.create"))

    asyncio.run(scenario())

    # Two writes on two sessions → two distinct, non-null principals (not one
    # process-wide value, not None).
    assert None not in principals, principals
    assert len(principals) == 2, principals
