"""uds_transport — serve/connect an ASGI (FastMCP) app over a Unix socket.

Pins the shelf-shaped in-repo module (sunset Phase 5). Tests the security
posture (0700 dir / 0600 node / stale reclaim) and a real cross-`async with`
round-trip: serve a trivial FastMCP over the socket, connect via the FastMCP
client, list + call a tool, and prove a client header reaches the server (the
seam a2kay's lease-token middleware hangs on). No pytest-asyncio — each async
scenario is driven by ``asyncio.run`` (repo convention).
"""

from __future__ import annotations

import asyncio
import shutil
import stat
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastmcp import FastMCP
from fastmcp.tools import FunctionTool

from a2kay.uds_transport import bind_uds_socket, cleanup_uds, connect, serve_over_uds


@pytest.fixture
def short_dir() -> Iterator[Path]:
    """A short tmp dir under /tmp — the macOS 104-byte AF_UNIX ``sun_path`` cap
    makes pytest's deep ``tmp_path`` unusable for socket nodes."""
    d = Path(tempfile.mkdtemp(prefix="a2k", dir="/tmp"))
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_bind_creates_0700_dir_0600_node(short_dir: Path) -> None:
    d = short_dir / "sd"
    p = d / "s.sock"
    sock = bind_uds_socket(p)
    try:
        assert p.exists()
        assert stat.S_IMODE(p.stat().st_mode) == 0o600
        assert stat.S_IMODE(d.stat().st_mode) == 0o700
    finally:
        sock.close()
        cleanup_uds(p)


def test_bind_reclaims_a_stale_node(short_dir: Path) -> None:
    p = short_dir / "s.sock"
    p.write_text("")  # a stale plain file squatting the socket path
    sock = bind_uds_socket(p)
    try:
        assert stat.S_IMODE(p.stat().st_mode) == 0o600
    finally:
        sock.close()
        cleanup_uds(p)


def _tiny_server() -> FastMCP:
    async def echo(*, msg: str) -> dict:
        return {"echo": msg}

    server: FastMCP = FastMCP(name="tiny")
    server.add_tool(FunctionTool.from_function(echo, name="echo"))
    return server


def test_round_trip_call_over_uds(short_dir: Path) -> None:
    async def scenario() -> None:
        app = _tiny_server().http_app(path="/mcp/", host_origin_protection=False)
        async with serve_over_uds(app, short_dir / "s.sock") as path, connect(path) as client:
            tools = [t.name for t in await client.list_tools()]
            assert "echo" in tools
            result = await client.call_tool("echo", {"msg": "hi"})
            assert result.data == {"echo": "hi"}

    asyncio.run(scenario())


def test_connect_headers_reach_the_server(short_dir: Path) -> None:
    seen: list[str] = []

    class _Probe:
        def __init__(self, inner: Any) -> None:
            self._inner = inner

        async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
            if scope["type"] == "http":
                headers = {k.decode(): v.decode() for k, v in scope.get("headers", [])}
                if "x-a2kay-token" in headers:
                    seen.append(headers["x-a2kay-token"])
            await self._inner(scope, receive, send)

    async def scenario() -> None:
        app = _Probe(_tiny_server().http_app(path="/mcp/", host_origin_protection=False))
        async with serve_over_uds(app, short_dir / "s.sock") as path, connect(path, headers={"X-A2kay-Token": "tok-1"}) as client:
            await client.list_tools()
        assert "tok-1" in seen

    asyncio.run(scenario())
