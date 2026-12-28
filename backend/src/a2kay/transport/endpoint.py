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

    type Session = Client[StreamableHttpTransport]
    type ToolResult = CallToolResult

MCP_PATH = "/mcp/"


@contextlib.asynccontextmanager
async def serve_mcp(app: Callable[..., Awaitable[None]], *, host: str = LOOPBACK, port: int = 0) -> AsyncGenerator[str]:
    async with serve_asgi(app, host=host, port=port) as base_url:
        yield f"{base_url}{MCP_PATH}"


INIT_TIMEOUT_S = 30.0


def connect(url: str, *, headers: dict[str, str] | None = None, read_timeout: timedelta | None = None) -> Session:
    from fastmcp import Client  # noqa: PLC0415
    from fastmcp.client.transports import StreamableHttpTransport  # noqa: PLC0415

    return Client(StreamableHttpTransport(url, headers=headers or {}), timeout=read_timeout, init_timeout=INIT_TIMEOUT_S)


__all__ = ["INIT_TIMEOUT_S", "LOOPBACK", "MCP_PATH", "connect", "serve_mcp"]
