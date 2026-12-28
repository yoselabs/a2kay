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
    internal = build_internal_server(c)
    return LeaseTokenMiddleware(
        internal.http_app(path=MCP_PATH, host_origin_protection=False, json_response=True),
        c.leases,
    )


@contextlib.asynccontextmanager
async def serve_spoke(c: Components) -> AsyncGenerator[str]:
    async with serve_mcp(spoke_app(c)) as url:
        yield url
