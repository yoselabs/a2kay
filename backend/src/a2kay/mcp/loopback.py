from __future__ import annotations

import contextlib
import logging
from typing import TYPE_CHECKING, override

from a2kay.mcp.server import build_internal_server
from a2kay.transport.endpoint import MCP_PATH, serve_mcp
from a2kay.transport.spoke_auth import LeaseTokenMiddleware

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from a2kay.app import Components


class _LifespanCancelNoiseFilter(logging.Filter):
    @override
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        return not (message.startswith("Traceback") and message.rstrip().endswith("CancelledError"))


def _install_lifespan_cancel_noise_filter() -> None:
    logger = logging.getLogger("uvicorn.error")
    if not any(isinstance(f, _LifespanCancelNoiseFilter) for f in logger.filters):
        logger.addFilter(_LifespanCancelNoiseFilter())


@contextlib.asynccontextmanager
async def serve_internal_spoke(c: Components) -> AsyncGenerator[str]:
    _install_lifespan_cancel_noise_filter()
    internal = build_internal_server(c)
    app = LeaseTokenMiddleware(
        internal.http_app(path=MCP_PATH, host_origin_protection=False, json_response=True),
        c.leases,
    )
    async with serve_mcp(app) as url:
        yield url


__all__ = ["serve_internal_spoke"]
