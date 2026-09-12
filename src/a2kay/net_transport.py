"""Serve/connect a FastMCP app over loopback TCP (sunset — replaces UDS).

a2kay serves MCP over a single transport: **bind TCP** (`127.0.0.1` locally,
`+TLS`/tailnet when remote) + a token. This module is the thin serve/connect
seam — stock ``uvicorn`` + FastMCP ``StreamableHttpTransport``, no custom
transport. It supersedes the UDS transport (scrapped in
``serve-local-owner-bridge``): remote forces TCP anyway, a token exists
regardless, and TCP drops the macOS 104-byte ``sun_path`` ceiling and is
Windows-portable.

Security: bind ``127.0.0.1`` so the port is not on any network interface, keep
FastMCP ``host_origin_protection`` on for the agent surface (Host/Origin
allowlist ⇒ a DNS-rebinding browser tab cannot drive verbs), and require the
token on every route. Same-uid local processes can reach the port — the same
boundary UDS had (they could dial the socket too).
"""

from __future__ import annotations

import asyncio
import contextlib
import socket
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from fastmcp import Client

# The MCP endpoint path. Kept identical to the old UDS transport so the wire URL
# is ``http://<host>:<port>/mcp/`` for every client (CC, jobs, hosted).
MCP_PATH = "/mcp/"
LOOPBACK = "127.0.0.1"


class NetTransportError(RuntimeError):
    """A TCP transport operation failed (bind or serve-startup)."""


def bind_loopback(host: str = LOOPBACK, port: int = 0) -> socket.socket:
    """Bind a listening TCP socket on ``host``. ``port=0`` picks a free port.

    The caller owns the socket (close it on teardown). Read the chosen port back
    with ``sock.getsockname()[1]`` — the ephemeral-port case advertises it.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((host, port))
    except OSError as exc:
        sock.close()
        msg = f"cannot bind TCP at {host}:{port}: {exc}"
        raise NetTransportError(msg) from exc
    sock.listen(16)
    return sock


@contextlib.asynccontextmanager
async def serve_over_tcp(app: Any, *, host: str = LOOPBACK, port: int = 0) -> AsyncGenerator[str]:
    """Serve an ASGI ``app`` over a loopback TCP socket for the ``async with`` body.

    Binds ``host:port`` (ephemeral when ``port=0``), runs ``uvicorn`` on it as a
    background task, and does not yield until the server reports ``started`` (or
    surfaces a startup exception). Yields the wire URL ``http://host:port/mcp/``.
    On exit it asks uvicorn to stop, drains the task, and closes the socket.
    """
    import uvicorn  # noqa: PLC0415 — heavy; only the serve side pays for it

    # Reset sse-starlette's PROCESS-GLOBAL shutdown flag before we start. On the way
    # out we set uvicorn's ``should_exit`` (below); sse-starlette monkey-patches
    # uvicorn and runs a watcher that copies that into its module-global
    # ``AppStatus.should_exit`` — which it NEVER resets. A poisoned global then aborts
    # the first SSE response of EVERY later server in this process ("ASGI callable
    # returned without completing response"), so serial serves (tests; a restarted
    # owner server) silently break. Clearing it here makes each serve start clean.
    # Guarded: sse-starlette is a transitive dep whose internals may move.
    with contextlib.suppress(Exception):
        from sse_starlette.sse import AppStatus  # noqa: PLC0415

        AppStatus.should_exit = False

    sock = bind_loopback(host, port)
    bound_port = int(cast("tuple[Any, ...]", sock.getsockname())[1])
    config = uvicorn.Config(app, log_level="warning", lifespan="on")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        while not server.started:
            if task.done():
                task.result()  # surface a startup failure instead of hanging
                msg = "TCP server exited during startup"
                raise NetTransportError(msg)
            await asyncio.sleep(0.02)
        yield f"http://{host}:{bound_port}{MCP_PATH}"
    finally:
        # ``should_exit`` alone triggers uvicorn's GRACEFUL shutdown, which waits
        # for open connections to drain — but a Streamable-HTTP stream (or a job
        # subprocess mid-request) can stay open, so the drain, and ``await task``,
        # would hang forever (a leaked LISTEN socket). ``force_exit`` skips the
        # drain; the bounded wait then cancels the task if it still lingers, so
        # teardown never wedges. The socket is closed regardless.
        server.should_exit = True
        server.force_exit = True
        with contextlib.suppress(Exception):
            await asyncio.wait_for(task, timeout=5.0)
        with contextlib.suppress(Exception):
            sock.close()


def connect(url: str, *, headers: dict[str, str] | None = None) -> Client[Any]:
    """A FastMCP ``Client`` speaking Streamable HTTP to ``url``.

    ``headers`` ride every request (a2kay hangs its lease/bearer token here). The
    returned client is an ``async with`` context manager — the MCP session opens
    on enter, closes on exit.
    """
    from fastmcp import Client  # noqa: PLC0415 — lazy: connect-only cold-start
    from fastmcp.client.transports import StreamableHttpTransport  # noqa: PLC0415

    return Client(StreamableHttpTransport(url, headers=headers or {}))


__all__ = [
    "LOOPBACK",
    "MCP_PATH",
    "NetTransportError",
    "bind_loopback",
    "connect",
    "serve_over_tcp",
]
