"""a2kay's own MCP serve path — FastMCP, no ``a2kit.App`` (sunset Phase 4).

This is the serve-side of the strangler: where the App path runs the MCP server
through a2kit's ``serve_process`` (which builds the server from the App's runtime),
this builds the SAME wired :class:`~a2kay.app.Components` onto a plain
``fastmcp.FastMCP`` via :func:`~a2kay.fastmcp_server.fastmcp_server_from_components`
and runs it directly.

Two serve-time concerns the App path delegated to a2kit, re-homed here:

* **on-serve services** (job-trigger + fs-watcher) run inside a FastMCP
  ``lifespan`` for the process lifetime, and are torn down *before* the DuckDB
  sidecars close (Invariant D) so no watcher/trigger ever touches a closed handle;
* **connect-time instructions** — the same pitch, ``A2KIT_MCP__INSTRUCTIONS`` env
  still wins over the built-in default (ADR 0022 parity; the env name is renamed
  when a2kit finally leaves in Phase 7).

The internal-uds spoke is deliberately NOT built here — its UDS transport is
re-homed off a2kit in Phase 5; Phase 4 flips the public MCP listener only.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

from a2kay.app import _INTRO_PITCH, build_components
from a2kay.fastmcp_server import fastmcp_server_from_components
from a2kay.mcp_resources import register_entity_resources
from a2kay.services.jobs.scheduler import make_job_trigger_service
from a2kay.services.watcher import make_fs_watcher_service

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Coroutine

    from fastmcp import FastMCP

    from a2kay.app import Components


def _resolve_instructions() -> str:
    """Connect-time server-instructions pitch; env wins over the default (ADR 0022)."""
    return os.environ.get("A2KIT_MCP__INSTRUCTIONS") or _INTRO_PITCH


def build_serve_server(c: Components, *, transport: str = "stdio") -> FastMCP:
    """FastMCP server for ``c``: tools + entity resources + an on-serve lifespan.

    The lifespan starts a2kay's on-serve services in the frozen order
    (job-trigger, then fs-watcher — Invariant D) as background tasks for the
    process lifetime; on shutdown it cancels+drains them and then closes the
    graph/audit/search DuckDB handles, in that order, so a service never races a
    closed store. Services that return immediately (the job-trigger is inert
    without a spoke) are a non-event — the server keeps serving.
    """
    services = (make_job_trigger_service(c), make_fs_watcher_service(c))
    ctx = SimpleNamespace(internal_uds=None, transport=transport)

    @contextlib.asynccontextmanager
    async def _lifespan(_server: FastMCP) -> AsyncIterator[None]:
        # Each service factory returns ``async def service(ctx)``; the scheduler's
        # public annotation is the loose ``object``, so cast to the coroutine it is.
        tasks = [asyncio.create_task(cast("Coroutine[Any, Any, None]", svc(ctx))) for svc in services]
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            # Invariant D: services are down; only now release the store handles.
            c.graph.close()
            c.audit.close()
            c.search.close()

    server = fastmcp_server_from_components(c, instructions=_resolve_instructions(), lifespan=_lifespan)
    register_entity_resources(server, vault=c.layout.vault_root, ontology=c.ontology, graph=c.graph, audit=c.emitter)
    return server


def serve(
    instance: str = "default",
    *,
    transport: str = "stdio",
    host: str = "127.0.0.1",
    port: int = 8000,
) -> None:
    """Build components over the current vault and run the FastMCP server (blocking).

    ``build_components`` opens the DuckDB sidecars eagerly; the caller
    (``a2kay.__main__``) translates an :class:`OwnerConflictError` into a clean
    "one session at a time" refusal, so this stays a thin build-then-run.
    """
    c = build_components(instance)
    server = build_serve_server(c, transport=transport)
    if transport == "stdio":
        server.run(transport="stdio")
    else:
        server.run(transport="http", host=host, port=port)


__all__ = ["build_serve_server", "serve"]
