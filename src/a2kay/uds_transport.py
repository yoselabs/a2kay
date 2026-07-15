"""Serve/connect an ASGI (FastMCP) app over a Unix domain socket.

Shelf-shaped, in-repo for now: **zero a2kay-domain imports**, its own error
type, generic over any ASGI app. This is the substrate the sunset-a2kit design
(`design.md` Spike 1) landed on — the serve side is BUILT (uvicorn + stdlib
socket, security defaults baked in), the connect side ADOPTS FastMCP's
``httpx_client_factory`` + ``Client``. FastMCP itself has no UDS support.

Phase-7 extraction: this module moves **verbatim** to the shelf
``packages/uds-transport`` (the same tag-cut batch as ``lean-wire`` /
``page-tsv``); a2kay's imports flip ``a2kay.uds_transport`` → ``uds_transport``
at that point. Kept a single module with no a2kay coupling precisely so that
extraction is a pure move, not a rewrite.

Security: the socket node is ``0600`` inside a ``0700`` parent dir. macOS (and
Linux) enforce connect-time permissions on ``AF_UNIX``, so only same-uid
processes can reach it — the filesystem is the first gate. A lease-token header
(a2kay policy, not this module) is the second.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import socket
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

    import httpx
    from fastmcp import Client

# The MCP endpoint path + the synthetic host. Over a UDS the host is irrelevant
# (the socket path is the real address) but Streamable HTTP still needs a URL.
MCP_PATH = "/mcp/"
_SYNTHETIC_HOST = "http://spoke"


class UdsTransportError(RuntimeError):
    """A UDS transport operation failed (bind, serve-startup, or connect)."""


def bind_uds_socket(path: str | Path) -> socket.socket:
    """Bind a listening ``AF_UNIX`` socket at ``path``: ``0700`` dir, ``0600`` node.

    Creates the parent dir (narrowed to ``0700``), unlinks a stale node, then
    narrows ``umask`` across ``bind()`` so the node is created ``0600`` even on
    a permissive umask, and ``chmod``s to be certain. The caller owns the
    socket: close it and :func:`cleanup_uds` the path on teardown. Raises
    :class:`UdsTransportError` if the bind itself fails (e.g. a live owner).
    """
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(PermissionError):
        p.parent.chmod(0o700)
    with contextlib.suppress(FileNotFoundError):
        p.unlink()
    old = os.umask(0o177)
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.bind(str(p))
        except OSError as exc:
            sock.close()
            raise UdsTransportError(f"cannot bind UDS at {p}: {exc}") from exc
    finally:
        os.umask(old)
    p.chmod(0o600)
    sock.listen(16)
    return sock


def cleanup_uds(path: str | Path) -> None:
    """Best-effort unlink of a socket node on teardown (idempotent)."""
    with contextlib.suppress(FileNotFoundError):
        Path(path).unlink()


@contextlib.asynccontextmanager
async def serve_over_uds(app: Any, path: str | Path) -> AsyncIterator[str]:
    """Serve an ASGI ``app`` over a fresh UDS at ``path`` for the ``async with`` body.

    Binds the socket (0700 dir / 0600 node), runs ``uvicorn`` on it as a
    background task, and does not yield until the server reports ``started`` (or
    surfaces a startup exception). On exit it asks uvicorn to stop, drains the
    task, and unlinks the node. ``app`` is any ASGI callable — typically
    ``fastmcp_server.http_app(path=MCP_PATH, host_origin_protection=False)``;
    ``host_origin_protection`` MUST be off for the synthetic-host UDS or the
    server answers 421 (design.md Spike 1).
    """
    # Lazy: uvicorn is heavy and only the SERVE side needs it — importing this
    # module for the connect side alone pays nothing (shelf-shaped cold-start).
    import uvicorn  # noqa: PLC0415

    sock = bind_uds_socket(path)
    config = uvicorn.Config(app, log_level="warning", lifespan="on")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        while not server.started:
            if task.done():
                # Surface a startup failure instead of hanging forever.
                task.result()
                raise UdsTransportError("UDS server exited during startup")
            await asyncio.sleep(0.02)
        yield str(path)
    finally:
        server.should_exit = True
        with contextlib.suppress(Exception):
            await task
        cleanup_uds(path)


def uds_httpx_factory(path: str | Path) -> Callable[..., httpx.AsyncClient]:
    """A FastMCP ``httpx_client_factory`` pinned to the UDS at ``path``.

    Must accept ``**kwargs`` — FastMCP passes ``follow_redirects``/``auth``/…
    through (design.md Spike 1) — and inject an ``AsyncHTTPTransport(uds=...)``.
    """
    import httpx  # noqa: PLC0415 — lazy: keeps module import free of the http stack

    def factory(**kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.AsyncHTTPTransport(uds=str(path))
        return httpx.AsyncClient(**kwargs)

    return factory


def connect(path: str | Path, *, headers: dict[str, str] | None = None, mcp_path: str = MCP_PATH) -> Client:
    """A FastMCP ``Client`` speaking Streamable HTTP over the UDS at ``path``.

    ``headers`` ride every request (a2kay hangs its lease token here). The
    returned client is an ``async with`` context manager — the MCP session
    opens on enter, closes on exit.
    """
    from fastmcp import Client  # noqa: PLC0415 — lazy: connect-only cold-start
    from fastmcp.client.transports import StreamableHttpTransport  # noqa: PLC0415

    transport = StreamableHttpTransport(
        f"{_SYNTHETIC_HOST}{mcp_path}",
        httpx_client_factory=uds_httpx_factory(path),
        headers=headers or {},
    )
    return Client(transport)


__all__ = [
    "MCP_PATH",
    "UdsTransportError",
    "bind_uds_socket",
    "cleanup_uds",
    "connect",
    "serve_over_uds",
    "uds_httpx_factory",
]
