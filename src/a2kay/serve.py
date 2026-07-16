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

The **internal spoke** is co-resident here (sunset): when ``enable_spoke`` is
set, the serve lifespan binds a2kay's own internal FastMCP server
(:func:`~a2kay.fastmcp_server.build_internal_server`, the wider ``api`` surface)
over a loopback-TCP port via :mod:`a2kay.net_transport`, gated by the lease-token
middleware, and hands that URL to the job scheduler so spawned loopback jobs
funnel back through the one single-writer core. No a2kit, no UDS.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

from a2kay.app import _INTRO_PITCH, build_components
from a2kay.fastmcp_server import build_internal_server, fastmcp_server_from_components
from a2kay.mcp_resources import register_entity_resources
from a2kay.net_transport import MCP_PATH, serve_over_tcp
from a2kay.server_token import ServerTokenMiddleware, resolve_server_token
from a2kay.services.jobs.scheduler import make_job_trigger_service
from a2kay.services.watcher import make_fs_watcher_service
from a2kay.spoke_auth import LeaseTokenMiddleware

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Coroutine

    from fastmcp import FastMCP

    from a2kay.app import Components


def _resolve_instructions() -> str:
    """Connect-time server-instructions pitch; env wins over the default (ADR 0022)."""
    return os.environ.get("A2KIT_MCP__INSTRUCTIONS") or _INTRO_PITCH


@contextlib.asynccontextmanager
async def _serve_internal_spoke(c: Components) -> AsyncIterator[str]:
    """Serve the internal ``api``-surface FastMCP over loopback TCP for the body.

    The internal server shares ``c``'s routers + store handles (no second DB
    open), wrapped by the lease-token middleware over the **same** ``c.leases``
    the spawner mints against. Yields the bound loopback URL (ephemeral port).
    """
    internal = build_internal_server(c)
    app = LeaseTokenMiddleware(
        # ``json_response`` keeps the spoke off SSE: a job subprocess is a
        # short-lived sync request→response client that never needs server-pushed
        # messages. SSE responses on this path are also poisonable by
        # sse-starlette's never-reset ``AppStatus.should_exit`` global (see
        # ``net_transport.serve_over_tcp``), so a plain JSON reply is both simpler
        # and immune.
        internal.http_app(path=MCP_PATH, host_origin_protection=False, json_response=True),
        c.leases,
    )
    async with serve_over_tcp(app) as url:
        yield url


def build_serve_server(c: Components, *, transport: str = "stdio", enable_spoke: bool = False) -> FastMCP:
    """FastMCP server for ``c``: tools + entity resources + an on-serve lifespan.

    The lifespan (optionally) binds the internal spoke on a loopback port, then
    starts a2kay's on-serve services in the frozen order (job-trigger, then
    fs-watcher — Invariant D) as background tasks for the process lifetime. On
    shutdown it cancels+drains the services, stops the spoke server, and only
    then closes the graph/audit/search DuckDB handles — so neither a service nor
    a loopback job ever races a closed store. When ``enable_spoke`` is ``False``
    the spoke is not bound and the job-trigger service is inert (the in-memory
    MCP-surface test path); real ``serve`` always enables it.
    """
    services = (make_job_trigger_service(c), make_fs_watcher_service(c))

    @contextlib.asynccontextmanager
    async def _lifespan(_server: FastMCP) -> AsyncIterator[None]:
        async with contextlib.AsyncExitStack() as stack:
            internal_url = None
            if enable_spoke:
                internal_url = await stack.enter_async_context(_serve_internal_spoke(c))
            ctx = SimpleNamespace(internal_url=internal_url, transport=transport)
            # Each service factory returns ``async def service(ctx)``; the scheduler's
            # public annotation is the loose ``object``, so cast to the coroutine it is.
            tasks = [asyncio.create_task(cast("Coroutine[Any, Any, None]", svc(ctx))) for svc in services]
            try:
                yield
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                # Leaving the stack stops the spoke server next (before stores close).
        # Invariant D: services + spoke are down; only now release the store handles.
        c.graph.close()
        c.audit.close()
        c.search.close()

    server = fastmcp_server_from_components(c, instructions=_resolve_instructions(), lifespan=_lifespan)
    register_entity_resources(server, vault=c.layout.vault_root, ontology=c.ontology, graph=c.graph, audit=c.emitter)
    return server


def build_agent_http_app(server: FastMCP, token: str) -> Any:
    """The agent-surface ASGI app: FastMCP Streamable HTTP behind the static token gate.

    Shared by :func:`serve` (run under uvicorn on a fixed port) and the owner-bridge
    e2e (run under ``serve_over_tcp``), so both drive the *same* wired surface. The
    server's own ``http_app`` carries the serve lifespan (spoke + services + Invariant-D
    teardown); ``host_origin_protection`` is left on (its default) for the agent surface.
    """
    return ServerTokenMiddleware(server.http_app(path=MCP_PATH), token)


def serve(
    instance: str = "default",
    *,
    transport: str = "stdio",
    host: str = "127.0.0.1",
    port: int = 8000,
) -> None:
    """Build components over the current vault and run the FastMCP server (blocking).

    Always co-resides the internal spoke on an ephemeral loopback port so spawned
    jobs funnel back through the one core. ``build_components`` opens the DuckDB
    sidecars eagerly; the caller (``a2kay.__main__``) translates an
    :class:`OwnerConflictError` into a clean "one session at a time" refusal, so
    this stays a thin build-then-run.
    """
    c = build_components(instance)
    server = build_serve_server(c, transport=transport, enable_spoke=True)
    if transport == "stdio":
        server.run(transport="stdio")
    else:
        # The shared server: many sessions attach over loopback TCP, gated by the
        # per-instance static token (loopback is same-host-reachable, so unix perms
        # do not gate it). uvicorn runs the token-wrapped app so the gate sits in
        # front of the MCP surface; the serve lifespan rides ``http_app``.
        import uvicorn  # noqa: PLC0415 — heavy; only the http serve side pays for it

        token = resolve_server_token(c.layout)
        uvicorn.run(build_agent_http_app(server, token), host=host, port=port, log_level="warning")


__all__ = ["build_agent_http_app", "build_serve_server", "serve"]
