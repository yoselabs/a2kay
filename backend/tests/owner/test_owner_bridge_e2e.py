"""e2e: the shipped owner-bridge scenario — two sessions, one server.

The whole point of ``serve-local-owner-bridge`` (§6.2): a human runs one server and
multiple Claude Code sessions attach to it over loopback TCP, so they stop colliding
on DuckDB's single-writer lock. This drives the **exact** wired agent surface
:func:`serve.build_agent_http_app` runs in production (FastMCP Streamable HTTP with
Host/Origin protection) and proves:

* two clients share one server + one store — each creates an entity and
  reads the OTHER's (no second DuckDB open, no lock conflict);
* their audited writes carry two distinct, non-null session ids (per-request caller,
  §4) — provenance survives many-clients-one-server.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from mcp.types import Implementation

from a2kay.owner.bridge import build_proxy
from a2kay.serve import build_agent_http_app, build_serve_server
from a2kay.transport.endpoint import serve_mcp
from tests._helpers import structured
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from fastmcp.client.client import CallToolResult

    from a2kay.app import Components

pytestmark = pytest.mark.net


def _client(url: str) -> Client:
    return Client(StreamableHttpTransport(url))


async def _create(client: Client, id_: str, title: str) -> CallToolResult:
    return await client.call_tool(
        "create",
        {"type": "project", "body": "Notes.\n", "id": id_, "title": title},
    )


def test_two_sessions_one_server(tmp_path: Path) -> None:
    c = init_and_build("bridge", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    server = build_serve_server(c, transport="http", enable_spoke=False)

    async def scenario() -> None:
        async with serve_mcp(build_agent_http_app(server)) as url:
            # Two sessions attach to the one server.
            ca, cb = _client(url), _client(url)
            async with ca, cb:
                wa, wb = await asyncio.gather(_create(ca, "601", "from-A"), _create(cb, "602", "from-B"))
                assert not wa.is_error, wa.content
                assert not wb.is_error, wb.content
                # Each reads the OTHER's write → one shared single-writer store, no lock conflict.
                ra, rb = await asyncio.gather(
                    ca.call_tool("read", {"ref": "project/602"}),
                    cb.call_tool("read", {"ref": "project/601"}),
                )
                assert structured(ra)["ref"] == "project/602"
                assert structured(rb)["ref"] == "project/601"

            # Each write is attributed to its own session — two distinct, non-null session ids.
            sessions = {e.session_id for e in c.audit.query(verb="entity.create")}
            assert None not in sessions
            assert len(sessions) == 2

    asyncio.run(scenario())


def test_a_bridged_client_keeps_its_name_and_one_session(tmp_path: Path) -> None:
    """The bridge opens a server session per request and names itself ``mcp`` (the MCP
    library's default), so every bridged write was ``mcp:mcp`` with a new session each call.
    It now forwards the client's name and one session of its own (bridge-names-its-session)."""
    c = init_and_build("bridge", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    server = build_serve_server(c, transport="http", enable_spoke=False)

    async def scenario() -> None:
        async with serve_mcp(build_agent_http_app(server)) as url:
            agent = Client(build_proxy(url), client_info=Implementation(name="claude-code", version="1"))
            async with agent:
                for id_ in ("701", "702"):
                    result = await _create(agent, id_, id_)
                    assert not result.is_error, result.content
            rows = c.audit.query(verb="entity.create")
            assert {r.principal for r in rows} == {"mcp:claude-code"}
            assert len({r.session_id for r in rows}) == 1

    asyncio.run(scenario())


def test_a_bridged_call_during_a_restart_waits_for_the_server(tmp_path: Path) -> None:
    """A call made while the server restarts waits for it instead of failing (a2kay-p0h0.5):
    a warm restart takes about five seconds, and a failed call cost an agent its turn."""
    import socket  # noqa: PLC0415

    def boot() -> Components:  # a restart builds the components again: the first run's shutdown closed its stores
        return init_and_build("bridge", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}/mcp/"

    async def scenario() -> None:
        agent = Client(build_proxy(url, wait=20.0))
        async with serve_mcp(build_agent_http_app(build_serve_server(boot(), transport="http", enable_spoke=False)), port=port):
            await agent.__aenter__()
            assert not (await agent.call_tool("intro", {}, raise_on_error=False)).is_error

        answered = asyncio.Event()

        async def come_back() -> None:  # down for a moment, then up until the waiting call is answered
            await asyncio.sleep(0.5)
            async with serve_mcp(build_agent_http_app(build_serve_server(boot(), transport="http", enable_spoke=False)), port=port):
                await answered.wait()

        back = asyncio.create_task(come_back())
        result = await agent.call_tool("intro", {}, raise_on_error=False)
        answered.set()
        await back
        await agent.__aexit__(None, None, None)
        assert not result.is_error, result.content

    asyncio.run(scenario())
