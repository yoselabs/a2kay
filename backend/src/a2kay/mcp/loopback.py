"""The internal spoke: the ``api``-surface server over loopback TCP that spawned jobs funnel back through.

``serve`` holds it for the life of the server; a job run by hand at the terminal holds it for one run.
"""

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
    """Drop the traceback of a lifespan cancelled when its loop ends.

    The serve scope stops uvicorn with ``force_exit``, which skips the lifespan shutdown,
    so the app's lifespan task is still waiting when ``asyncio.run`` cancels what is left.
    Starlette reports that cancel as a failed shutdown, and uvicorn logs its traceback text
    as an ERROR: a CLI that opened the spoke for one job run would print it after every
    run. Only a record whose traceback ends in ``CancelledError`` is dropped.
    """

    @override
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        return not (message.startswith("Traceback") and message.rstrip().endswith("CancelledError"))


def _install_lifespan_cancel_noise_filter() -> None:
    """Attach :class:`_LifespanCancelNoiseFilter` to uvicorn's logger (idempotent)."""
    logger = logging.getLogger("uvicorn.error")
    if not any(isinstance(f, _LifespanCancelNoiseFilter) for f in logger.filters):
        logger.addFilter(_LifespanCancelNoiseFilter())


@contextlib.asynccontextmanager
async def serve_internal_spoke(c: Components) -> AsyncGenerator[str]:
    """Serve the internal ``api``-surface FastMCP over loopback TCP for the body.

    The internal server shares ``c``'s routers + store handles (no second DB
    open), wrapped by the lease-token middleware over the **same** ``c.leases``
    the spawner mints against. Yields the bound loopback URL (ephemeral port).
    """
    _install_lifespan_cancel_noise_filter()
    internal = build_internal_server(c)
    app = LeaseTokenMiddleware(
        # ``json_response`` keeps the spoke off SSE: a job subprocess is a
        # short-lived sync request→response client that never needs server-pushed
        # messages. SSE responses on this path are also poisonable by
        # sse-starlette's never-reset ``AppStatus.should_exit`` global (see
        # ``mcp_endpoint.serve_mcp``), so a plain JSON reply is both simpler
        # and immune.
        internal.http_app(path=MCP_PATH, host_origin_protection=False, json_response=True),
        c.leases,
    )
    async with serve_mcp(app) as url:
        yield url


__all__ = ["serve_internal_spoke"]
