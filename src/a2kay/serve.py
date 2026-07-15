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

The **internal spoke** is now co-resident here too (sunset Phase 5): when a
``spoke_uds`` path is given, the serve lifespan binds a2kay's own internal
FastMCP server (:func:`~a2kay.fastmcp_server.build_internal_server`, the wider
``api`` surface) over a Unix socket via :mod:`a2kay.uds_transport`, gated by the
lease-token middleware, and hands that socket path to the job scheduler so
spawned loopback jobs funnel back through the one single-writer core. No a2kit.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

from a2kay.app import _INTRO_PITCH, build_components
from a2kay.fastmcp_server import build_internal_server, fastmcp_server_from_components
from a2kay.mcp_resources import register_entity_resources
from a2kay.services.jobs.scheduler import make_job_trigger_service
from a2kay.services.watcher import make_fs_watcher_service
from a2kay.spoke_auth import LeaseTokenMiddleware
from a2kay.uds_transport import MCP_PATH, serve_over_uds

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Coroutine

    from fastmcp import FastMCP

    from a2kay.app import Components


def _resolve_instructions() -> str:
    """Connect-time server-instructions pitch; env wins over the default (ADR 0022)."""
    return os.environ.get("A2KIT_MCP__INSTRUCTIONS") or _INTRO_PITCH


def spoke_socket_path(vault_root: Path) -> Path:
    """A short, per-vault Unix-socket path for the internal spoke.

    a2kay owns this path (only it knows about vaults and the macOS 104-byte
    ``sun_path`` cap), so it is deliberately NOT under the deep ``derived_root``.
    A ``A2KAY_SPOKE_DIR`` override lets tests point it at a short tmp dir; the
    default is a short per-user runtime dir (``~/Library/Application Support`` on
    macOS, ``$XDG_RUNTIME_DIR``/tmp elsewhere). Keyed by a hash of the vault path
    so two vaults never collide.
    """
    digest = hashlib.sha256(str(vault_root.resolve()).encode()).hexdigest()[:12]
    override = os.environ.get("A2KAY_SPOKE_DIR")
    if override:
        base = Path(override)
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "a2kay"
    else:
        base = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()) / "a2kay"
    return base / f"spoke-{digest}.sock"


@contextlib.asynccontextmanager
async def _serve_internal_spoke(c: Components, spoke_uds: Path) -> AsyncIterator[str]:
    """Serve the internal ``api``-surface FastMCP over the UDS for the body.

    The internal server shares ``c``'s routers + store handles (no second DB
    open), wrapped by the lease-token middleware over the **same**
    ``c.leases`` the spawner mints against. Yields the bound socket path.
    """
    internal = build_internal_server(c)
    app = LeaseTokenMiddleware(
        internal.http_app(path=MCP_PATH, host_origin_protection=False),
        c.leases,
    )
    async with serve_over_uds(app, spoke_uds) as path:
        yield path


def build_serve_server(c: Components, *, transport: str = "stdio", spoke_uds: Path | None = None) -> FastMCP:
    """FastMCP server for ``c``: tools + entity resources + an on-serve lifespan.

    The lifespan (optionally) binds the internal spoke over ``spoke_uds``, then
    starts a2kay's on-serve services in the frozen order (job-trigger, then
    fs-watcher — Invariant D) as background tasks for the process lifetime. On
    shutdown it cancels+drains the services, stops the spoke server, and only
    then closes the graph/audit/search DuckDB handles — so neither a service nor
    a loopback job ever races a closed store. When ``spoke_uds`` is ``None`` the
    spoke is not bound and the job-trigger service is inert (the in-memory
    MCP-surface test path); real ``serve`` always passes a path.
    """
    services = (make_job_trigger_service(c), make_fs_watcher_service(c))

    @contextlib.asynccontextmanager
    async def _lifespan(_server: FastMCP) -> AsyncIterator[None]:
        async with contextlib.AsyncExitStack() as stack:
            internal_uds = None
            if spoke_uds is not None:
                internal_uds = await stack.enter_async_context(_serve_internal_spoke(c, spoke_uds))
            ctx = SimpleNamespace(internal_uds=internal_uds, transport=transport)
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


def serve(
    instance: str = "default",
    *,
    transport: str = "stdio",
    host: str = "127.0.0.1",
    port: int = 8000,
    spoke_uds: str | Path | None = None,
) -> None:
    """Build components over the current vault and run the FastMCP server (blocking).

    Always co-resides the internal spoke: ``spoke_uds`` defaults to a short
    per-vault socket path (:func:`spoke_socket_path`) so spawned jobs run under
    serve. ``build_components`` opens the DuckDB sidecars eagerly; the caller
    (``a2kay.__main__``) translates an :class:`OwnerConflictError` into a clean
    "one session at a time" refusal, so this stays a thin build-then-run.
    """
    c = build_components(instance)
    uds = Path(spoke_uds) if spoke_uds is not None else spoke_socket_path(c.layout.vault_root)
    server = build_serve_server(c, transport=transport, spoke_uds=uds)
    if transport == "stdio":
        server.run(transport="stdio")
    else:
        server.run(transport="http", host=host, port=port)


__all__ = ["build_serve_server", "serve", "spoke_socket_path"]
