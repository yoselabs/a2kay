"""The MCP endpoint: where it lives, how to serve one, how to reach one.

a2kay serves MCP over a single transport — **bind TCP** (``127.0.0.1`` locally,
``+TLS``/tailnet when remote) plus a token. It supersedes the UDS transport
(scrapped in ``serve-local-owner-bridge``): remote forces TCP anyway, a token
exists regardless, and TCP drops the macOS 104-byte ``sun_path`` ceiling and is
Windows-portable.

Security: bind ``127.0.0.1`` so the port is not on any network interface, keep
FastMCP ``host_origin_protection`` on for the agent surface (Host/Origin allowlist
⇒ a DNS-rebinding browser tab cannot drive verbs), and require the token on every
route. Same-uid local processes can reach the port — the same boundary UDS had
(they could dial the socket too).

This module used to be ``net_transport.py`` and carried, along with the above,
three uvicorn failures a2kay had paid for: a process-global another library never
resets, a shutdown that hangs on a stream that never ends, and — found while
extracting — a failed startup that arrives as ``SystemExit`` and takes the event
loop down with it. Those are nothing to do with MCP and everything to do with
serving an ASGI app, so they left for ``async_scope.asgi``, which states each one
and has a real socket proving it. What is a2kay's own is what remains here: the
endpoint path, and the client that speaks to it.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

from async_scope.asgi import LOOPBACK, serve_asgi

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable
    from datetime import timedelta

    from fastmcp import Client
    from fastmcp.client.client import CallToolResult
    from fastmcp.client.transports import StreamableHttpTransport

    # What ``connect`` returns and what one of its tool calls answers, named here so a caller
    # below the surface types them without importing the MCP framework itself.
    type Session = Client[StreamableHttpTransport]
    type ToolResult = CallToolResult

# The MCP endpoint path. Kept identical to the old UDS transport so the wire URL
# is ``http://<host>:<port>/mcp/`` for every client (CC, jobs, hosted).
MCP_PATH = "/mcp/"


@contextlib.asynccontextmanager
async def serve_mcp(app: Callable[..., Awaitable[None]], *, host: str = LOOPBACK, port: int = 0) -> AsyncGenerator[str]:
    """Serve an ASGI ``app`` for the ``async with`` body, yielding its MCP URL.

    ``port=0`` takes a free port from the kernel. Yields
    ``http://host:port/mcp/`` — the base URL the scope provides, plus a2kay's
    endpoint path, which is the only part of this that is a2kay's.
    """
    async with serve_asgi(app, host=host, port=port) as base_url:
        yield f"{base_url}{MCP_PATH}"


#: How long the MCP handshake may take. Unbounded (fastmcp's default), a server that accepts the request and
#: never completes the response hung the caller forever: the gate hung on it, with every worker idle (2026-11-10).
INIT_TIMEOUT_S = 30.0


def connect(url: str, *, headers: dict[str, str] | None = None, read_timeout: timedelta | None = None) -> Session:
    """A FastMCP ``Client`` speaking Streamable HTTP to ``url``.

    ``headers`` ride every request (a2kay hangs its lease/bearer token here). The
    returned client is an ``async with`` context manager — the MCP session opens
    on enter, closes on exit. ``read_timeout`` bounds how long one reply may take
    (the MCP library's own default otherwise).
    """
    from fastmcp import Client  # noqa: PLC0415 — lazy: connect-only cold-start
    from fastmcp.client.transports import StreamableHttpTransport  # noqa: PLC0415

    return Client(StreamableHttpTransport(url, headers=headers or {}), timeout=read_timeout, init_timeout=INIT_TIMEOUT_S)


__all__ = ["INIT_TIMEOUT_S", "LOOPBACK", "MCP_PATH", "connect", "serve_mcp"]
