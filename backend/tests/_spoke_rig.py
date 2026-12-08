"""Stand up a2kay's internal spoke over loopback TCP for the e2e rigs (sunset).

The internal ``api``-surface FastMCP server shares the caller's ``Components``
(one store handle) and is gated by the lease-token middleware over the same
``c.leases`` a job's lease is minted against — the exact stack ``serve.py``
co-resides. Serve it with ``a2kay.transport.endpoint.serve_mcp``.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

from a2kay.mcp.server import build_internal_server
from a2kay.transport.endpoint import MCP_PATH, serve_mcp
from a2kay.transport.spoke_auth import LeaseTokenMiddleware

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from a2kay.app import Components


def spoke_app(c: Components) -> LeaseTokenMiddleware:
    """The internal FastMCP app (api surface) wrapped in the lease-token gate."""
    internal = build_internal_server(c)
    return LeaseTokenMiddleware(
        # ``json_response`` — mirror serve.py's spoke: keep the loopback sync-RPC
        # surface off SSE (immune to the sse-starlette shutdown-flag poison).
        internal.http_app(path=MCP_PATH, host_origin_protection=False, json_response=True),
        c.leases,
    )


@contextlib.asynccontextmanager
async def serve_spoke(c: Components) -> AsyncGenerator[str]:
    """Serve the internal spoke on an ephemeral loopback port; yield its URL."""
    async with serve_mcp(spoke_app(c)) as url:
        yield url
