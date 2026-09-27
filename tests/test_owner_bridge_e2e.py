"""e2e: the shipped owner-bridge scenario — two sessions, one token-gated server.

The whole point of ``serve-local-owner-bridge`` (§6.2): a human runs one server and
multiple Claude Code sessions attach to it over loopback TCP, so they stop colliding
on DuckDB's single-writer lock. This drives the **exact** wired agent surface
:func:`serve.build_agent_http_app` runs in production (FastMCP Streamable HTTP behind
the static token gate) and proves:

* a client without the token is refused (401 → the session cannot attach);
* two clients WITH the token share one server + one store — each creates an entity and
  reads the OTHER's (no second DuckDB open, no lock conflict);
* their audited writes carry two distinct, non-null principals (per-request principal,
  §4) — provenance survives many-clients-one-server.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from a2kay.app import build_components
from a2kay.serve import build_agent_http_app, build_serve_server
from a2kay.transport.endpoint import serve_mcp
from a2kay.transport.server_token import SERVER_TOKEN_HEADER, resolve_server_token
from tests._helpers import structured

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.net


def _client(url: str, token: str | None) -> Client:
    headers = {SERVER_TOKEN_HEADER: token} if token is not None else {}
    return Client(StreamableHttpTransport(url, headers=headers))


async def _create(client: Any, id_: str, title: str) -> Any:
    return await client.call_tool(
        "entity_create",
        {"type": "project", "id": id_, "slug": f"p-{id_}", "frontmatter": {"title": title}},
    )


def test_two_sessions_one_token_gated_server(tmp_path: Path) -> None:
    c = build_components("bridge", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    token = resolve_server_token(c.layout)
    server = build_serve_server(c, transport="http", enable_spoke=False)

    async def scenario() -> None:
        async with serve_mcp(build_agent_http_app(server, token)) as url:
            # A session without the token cannot attach — the gate refuses it (401).
            with pytest.raises(Exception):  # noqa: B017 — any attach failure is a refusal
                async with _client(url, None):
                    pass

            # Two sessions WITH the token attach to the one server.
            ca, cb = _client(url, token), _client(url, token)
            async with ca, cb:
                wa, wb = await asyncio.gather(_create(ca, "601", "from-A"), _create(cb, "602", "from-B"))
                assert not wa.is_error, wa.content
                assert not wb.is_error, wb.content
                # Each reads the OTHER's write → one shared single-writer store, no lock conflict.
                ra, rb = await asyncio.gather(
                    ca.call_tool("entity_read", {"type": "project", "id": "602"}),
                    cb.call_tool("entity_read", {"type": "project", "id": "601"}),
                )
                assert structured(ra)["id"] == "602"
                assert structured(rb)["id"] == "601"

            # Each write is attributed to its own session — two distinct, non-null principals.
            principals = {e.principal for e in c.audit.query(verb="entity.create")}
            assert None not in principals
            assert len(principals) == 2

    asyncio.run(scenario())
