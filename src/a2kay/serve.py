"""a2kay's own MCP serve path — FastMCP.

This builds the wired :class:`~a2kay.app.Components` onto a plain
``fastmcp.FastMCP`` via :func:`~a2kay.mcp.server.fastmcp_server_from_components`
and runs it directly.

Two serve-time concerns are handled here:

* **on-serve services** (job-trigger, fs-watcher, history, search-warm) run inside a FastMCP
  ``lifespan`` for the process lifetime, and are torn down *before* the
  sidecars close (Invariant D) so no watcher/trigger ever touches a closed handle;
* **connect-time instructions** — the same pitch, an ``A2KAY_MCP_INSTRUCTIONS`` env
  override still wins over the built-in default (ADR 0022).

The **internal spoke** is co-resident here (sunset): when ``enable_spoke`` is
set, the serve lifespan binds a2kay's own internal FastMCP server
(:func:`~a2kay.mcp.server.build_internal_server`, the wider ``api`` surface)
over a loopback-TCP port via :mod:`a2kay.transport.endpoint`, gated by the lease-token
middleware, and hands that URL to the job scheduler so spawned loopback jobs
funnel back through the one single-writer core.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import os
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast, override

from async_scope import ResourceScope
from atomic_io import atomic_write_text

from a2kay.app import build_components
from a2kay.cli.verbs import write_verb_table
from a2kay.core.layout import VaultLayout
from a2kay.core.sensitivity import NORMAL
from a2kay.core.typed_errors import VaultFormatError
from a2kay.mcp.resources import register_entity_resources
from a2kay.mcp.server import build_cli_server, build_internal_server, fastmcp_server_from_components
from a2kay.services.discovery import connect_pitch
from a2kay.services.history import recover_at_boot
from a2kay.services.history_sweep import make_workspace_sweep_service
from a2kay.services.history_sync import make_history_sync_service, record_format_refusal
from a2kay.services.jobs.scheduler import make_job_trigger_service
from a2kay.services.search_warm import make_search_warm_service
from a2kay.services.watcher import make_fs_watcher_service
from a2kay.transport.endpoint import MCP_PATH, serve_mcp
from a2kay.transport.response_once import ResponseOnceMiddleware
from a2kay.transport.server_token import ServerTokenMiddleware, resolve_cli_token, resolve_server_token
from a2kay.transport.spoke_auth import LeaseTokenMiddleware

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable, Coroutine, Sequence

    from fastmcp import FastMCP

    from a2kay.app import Components


def resolve_instructions(c: Components) -> str:
    """Connect-time server-instructions pitch; env wins over the default (ADR 0022).

    The default names the owner from the profile kernel (discovery-handshake). The FastMCP
    server takes one instructions string, so it is computed when the server is built: per
    session under stdio (one session per process), once per start under the shared HTTP
    server — the fallback the spec allows where a transport cannot recompute it.
    """
    # Every connected session reads this: it names only what any agent may see.
    return os.environ.get("A2KAY_MCP_INSTRUCTIONS") or connect_pitch(c.entity_store, c.graph, visibility=NORMAL)


class _SseWriterNoiseFilter(logging.Filter):
    """Drop mcp streamable-HTTP's benign close-race tracebacks.

    Every time a client's SSE stream closes cleanly, mcp's transport logs a full
    ERROR traceback (``anyio.ClosedResourceError``): the writer task races a reader
    that was just torn down. Nothing is wrong — but the owner-daemon health probe
    opens and closes a session on every poll, so the daemon would otherwise
    manufacture one traceback per poll and bury any real error. This drops **only**
    that exact record (its message + a ``ClosedResourceError`` cause); any other
    error from the same logger passes through untouched.
    """

    #: The standalone SSE writer losing a close race, and a POST whose session ended after
    #: its 202 went out (``transport.response_once``): both end in ``ClosedResourceError``.
    _MESSAGES = frozenset({"Error in standalone SSE writer", "Error handling POST request"})

    @override
    def filter(self, record: logging.LogRecord) -> bool:
        if record.getMessage() not in self._MESSAGES:
            return True
        exc = record.exc_info[1] if record.exc_info else None
        return type(exc).__name__ != "ClosedResourceError"


def _install_sse_writer_noise_filter() -> None:
    """Attach :class:`_SseWriterNoiseFilter` to the mcp logger (idempotent)."""
    logger = logging.getLogger("mcp.server.streamable_http")
    if not any(isinstance(f, _SseWriterNoiseFilter) for f in logger.filters):
        logger.addFilter(_SseWriterNoiseFilter())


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


@contextlib.asynccontextmanager
async def _already_bound(url: str) -> AsyncGenerator[str]:
    """The spoke serve already bound, for one run: it stays up after the run."""
    yield url


@contextlib.asynccontextmanager
async def serve_cli_endpoint(c: Components) -> AsyncGenerator[str]:
    """Serve every verb to the CLI over loopback TCP for the body (cli-through-the-server).

    Gated by the CLI token, on an ephemeral port whose URL is written to ``cli.url`` once
    bound and removed when the body ends, so a CLI that finds the vault owned knows where
    to send its verb. Loopback only: a remote operator's CLI is a follow-on.
    """
    app = ServerTokenMiddleware(
        # JSON replies, not SSE, for the reason the spoke gives above.
        build_cli_server(c).http_app(path=MCP_PATH, host_origin_protection=False, json_response=True),
        resolve_cli_token(c.layout),
    )
    path = c.layout.cli_url_path
    write_verb_table()  # the fast path beside this server reads it (cli-fast-path D3)
    async with serve_mcp(app) as url:
        atomic_write_text(path, url)
        try:
            yield url
        finally:
            path.unlink(missing_ok=True)


# Bind addresses only this machine can reach. A server on one of these (or on stdio)
# necessarily shares a filesystem with its caller, which is what `file_path` requires
# (attachment-ingestion §2 / design D2). Anything else — `0.0.0.0`, a LAN or public
# address — may be reached from another machine, so the param is withheld.
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", ""})


def is_same_host(transport: str, host: str) -> bool:
    """Whether a caller of this server necessarily shares its filesystem.

    ADR 0034 clause 1 originally gated `file_path` on stdio alone. The owner-bridge
    shipped after that ADR and made loopback HTTP the primary local deployment — one
    long-lived daemon on `127.0.0.1:8000` with N sessions attached — so a stdio-only
    test would withhold the param from the configuration actually in daily use. The
    ADR's intent ("the file is already on the same machine") is what is preserved
    here; only the test for it widens.
    """
    return transport == "stdio" or host.strip().lower() in _LOOPBACK_HOSTS


def default_services(c: Components) -> tuple[Callable[[Any], Coroutine[Any, Any, None]], ...]:
    """The on-serve services a real server runs, in the frozen teardown order (Invariant D)."""
    return (
        make_job_trigger_service(c),
        make_fs_watcher_service(c),
        make_workspace_sweep_service(c),
        make_history_sync_service(c.admin_router.history_sync),
        # Never awaited before the lifespan yields: the handshake must not wait on the index.
        # Its threads finish before it returns, so the store close after it is safe.
        make_search_warm_service(c),
    )


def build_serve_server(
    c: Components,
    *,
    transport: str = "stdio",
    host: str = "127.0.0.1",
    enable_spoke: bool = False,
    services: Sequence[Callable[[Any], Coroutine[Any, Any, None]]] | None = None,
) -> FastMCP:
    """FastMCP server for ``c``: tools + entity resources + an on-serve lifespan.

    The lifespan (optionally) binds the internal spoke on a loopback port, then
    starts a2kay's on-serve services in the frozen order (job-trigger, then
    fs-watcher — Invariant D) as background tasks for the process lifetime. On
    shutdown it cancels+drains the services, stops the spoke server, and only
    then closes the graph/audit/search handles — so neither a service nor
    a loopback job ever races a closed store. When ``enable_spoke`` is ``False``
    the spoke is not bound and the job-trigger service is inert (the in-memory
    MCP-surface test path); real ``serve`` always enables it.

    ``services`` replaces :func:`default_services`: a test starts none, or only the one it
    drives. Boot recovery of the history is not a service and always runs.
    """
    if services is None:
        services = default_services(c)

    @contextlib.asynccontextmanager
    async def _lifespan(_server: FastMCP) -> AsyncGenerator[None]:
        # LIFO: the services are stopped, and waited for, before the spoke they call.
        async with ResourceScope() as scope:
            # `enter` is typed as returning the manager; it returns what the manager yields.
            internal_url = cast("str", await scope.enter(serve_internal_spoke(c))) if enable_spoke else None
            if internal_url is not None:
                # A job the owner runs by hand reaches the stores through the spoke too.
                c.admin_router.job_spoke = functools.partial(_already_bound, internal_url)
            # History first (server-owned-history D8): whatever a crash or a stopped server
            # left dirty is committed before any service or verb writes again.
            # LFS is configured in the vault's repository before anything commits, so no
            # binary is ever staged raw; a missing git-lfs is reported from the start.
            await asyncio.to_thread(c.history.lfs_ready)
            await recover_at_boot(c.write_scope, c.history)
            if enable_spoke:
                # After boot recovery, so a CLI write never races the commit of what a
                # crash left dirty.
                _ = await scope.enter(serve_cli_endpoint(c))
            ctx = SimpleNamespace(internal_url=internal_url, transport=transport)
            # Each service factory returns ``async def service(ctx)``, and now says so:
            # the scheduler's factory used to be annotated ``-> object``, which this cast
            # existed to undo (a2kay-98d).
            for svc in services:
                scope.spawn(svc(ctx))
            yield
        # Invariant D: services + spoke are down; only now release the store handles.
        c.graph.close()
        c.audit.close()
        c.search.close()

    server = fastmcp_server_from_components(
        c,
        instructions=resolve_instructions(c),
        lifespan=_lifespan,
        same_host=is_same_host(transport, host),
    )
    register_entity_resources(server, store=c.entity_store, ontology=c.ontology, graph=c.graph, intro=c.meta_router.intro, audit=c.emitter)
    return server


def build_agent_http_app(server: FastMCP, token: str) -> Any:
    """The agent-surface ASGI app: FastMCP Streamable HTTP behind the static token gate.

    Shared by :func:`serve` (run under uvicorn on a fixed port) and the owner-bridge
    e2e (run under ``serve_mcp``), so both drive the *same* wired surface. The
    server's own ``http_app`` carries the serve lifespan (spoke + services + Invariant-D
    teardown); ``host_origin_protection`` is left on (its default) for the agent surface.
    """
    return ServerTokenMiddleware(ResponseOnceMiddleware(server.http_app(path=MCP_PATH)), token)


def serve(
    instance: str = "default",
    *,
    transport: str = "stdio",
    host: str = "127.0.0.1",
    port: int = 8000,
    vault_root: Path | None = None,
    config_root: Path | None = None,
) -> None:
    """Build components over the vault and run the FastMCP server (blocking).

    ``vault_root`` names the vault to serve; when None it falls back to the current
    working directory (the stdio/CLI convention). Passing it explicitly is what lets
    the menu-bar app serve a fixed vault regardless of the process's cwd — a `.app`
    launches with cwd ``/``, and ``uv run --project`` moves cwd to the checkout.

    Always co-resides the internal spoke on an ephemeral loopback port so spawned
    jobs funnel back through the one core. ``build_components`` takes the owner
    lock and opens the sidecars eagerly; the caller (``a2kay.__main__``) translates an
    :class:`OwnerConflictError` into a clean "one session at a time" refusal, so
    this stays a thin build-then-run.
    """
    try:
        c = build_components(instance, vault_root=vault_root, config_root=config_root)
    except VaultFormatError as exc:
        # Not served, and said where the operator surfaces look (`a2kay status`, the menu bar), not only on stderr (ADR 0051).
        layout = VaultLayout.resolve(instance, vault_root or Path.cwd(), config_root)
        record_format_refusal(layout.history_status_path, str(exc))
        raise
    server = build_serve_server(c, transport=transport, host=host, enable_spoke=True)
    if transport == "stdio":
        server.run(transport="stdio")
    else:
        # The shared server: many sessions attach over loopback TCP, gated by the
        # per-instance static token (loopback is same-host-reachable, so unix perms
        # do not gate it). uvicorn runs the token-wrapped app so the gate sits in
        # front of the MCP surface; the serve lifespan rides ``http_app``.
        import uvicorn  # noqa: PLC0415 — heavy; only the http serve side pays for it

        _install_sse_writer_noise_filter()  # frequent probe disconnects would otherwise flood the log
        token = resolve_server_token(c.layout)
        uvicorn.run(build_agent_http_app(server, token), host=host, port=port, log_level="warning")


__all__ = [
    "build_agent_http_app",
    "build_serve_server",
    "default_services",
    "is_same_host",
    "resolve_instructions",
    "serve",
    "serve_cli_endpoint",
]
