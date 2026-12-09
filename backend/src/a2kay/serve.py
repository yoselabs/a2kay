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
import sys
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast, override

from async_scope import ResourceScope
from atomic_io import atomic_write_text

from a2kay.app import build_components
from a2kay.cli.verbs import write_verb_table
from a2kay.core import lock_drift
from a2kay.core.config_home import default_vault_root
from a2kay.core.layout import VaultLayout
from a2kay.core.ports import DEFAULT_PORT
from a2kay.core.typed_errors import VaultFormatError
from a2kay.core.web_base import WEB_URL_ENV, startup_web_url
from a2kay.mcp.resources import register_entity_resources
from a2kay.mcp.server import build_cli_server, build_internal_server, fastmcp_server_from_components, owner_api
from a2kay.services.discovery.sections import connect_pitch
from a2kay.services.history.commits import recover_at_boot
from a2kay.services.history.sweep import make_workspace_sweep_service
from a2kay.services.history.sync import MergeLock, make_history_sync_service, record_format_refusal
from a2kay.services.history.vault_clone import (
    REMOTE_ENV,
    VaultSource,
    clone_vault,
    fast_forward_older_vault,
    install_deploy_key,
    is_empty,
    refuse_empty,
)
from a2kay.services.history.watcher import make_fs_watcher_service
from a2kay.services.jobs.scheduler import make_job_trigger_service
from a2kay.services.search import rerank
from a2kay.services.search.embed import models_faked
from a2kay.services.search.model_cache import ModelCache
from a2kay.services.search.warm import make_search_warm_service, rerank_models
from a2kay.services.search.warm import status as search_status
from a2kay.transport import preimport
from a2kay.transport.agent_surface import allowed_hosts
from a2kay.transport.browser_guard import browser_guard
from a2kay.transport.endpoint import MCP_PATH, serve_mcp
from a2kay.transport.healthz import HEALTHZ_PATH, ReadinessGate
from a2kay.transport.loop_lag import LoopLagWatchdog, lag_threshold
from a2kay.transport.readiness import Readiness, Stage
from a2kay.transport.response_once import ResponseOnceMiddleware
from a2kay.transport.spoke_auth import LeaseTokenMiddleware
from a2kay.transport.stage_log import STARTUP_LOGGER, log_stages
from a2kay.transport.ui_static import UiStatic, ui_root
from a2kay.transport.version import build_identity
from a2kay_migrations.auto import migrate_older_vault

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
    from pathlib import Path

    import uvicorn
    from fastmcp import FastMCP
    from starlette.types import ASGIApp

    from a2kay.app import Components
    from a2kay.transport.readiness import Blocker

_log = logging.getLogger(__name__)


def resolve_instructions(_c: Components, *, web_url: str | None = None) -> str:
    """Capabilities only by default; an explicit operator environment override wins (ADR 0022).

    ``web_url``: where this server's web UI is reached, which the pitch turns into the entity link pattern (ADR 0089).
    """
    return os.environ.get("A2KAY_MCP_INSTRUCTIONS") or connect_pitch(web_url)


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

    On an ephemeral port whose URL is written to ``cli.url`` once bound and removed when the
    body ends, so a CLI that finds the vault owned knows where to send its verb. Loopback only:
    a remote operator's CLI is a follow-on. The endpoint carries every operator verb (ontology,
    trust, export) and holds no token, so Host/Origin protection is on: a DNS-rebound page
    cannot reach it.
    """
    # JSON replies, not SSE, for the reason the spoke gives above.
    app = build_cli_server(c).http_app(path=MCP_PATH, host_origin_protection=True, json_response=True)
    path = c.layout.cli_url_path
    await write_verb_table()  # the fast path beside this server reads it (cli-fast-path D3)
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
    long-lived daemon on `127.0.0.1:7842` with N sessions attached — so a stdio-only
    test would withhold the param from the configuration actually in daily use. The
    ADR's intent ("the file is already on the same machine") is what is preserved
    here; only the test for it widens.
    """
    return transport == "stdio" or host.strip().lower() in _LOOPBACK_HOSTS


async def _drive(service: Awaitable[None]) -> None:
    """A service's awaitable as the coroutine ``ResourceScope.spawn`` takes."""
    await service


def default_services(
    c: Components, *, warm_after: Callable[[], Awaitable[object]] | None = None
) -> tuple[Callable[[SimpleNamespace], Awaitable[None]], ...]:
    """The on-serve services a real server runs, in the frozen teardown order (Invariant D).

    ``warm_after`` holds the search warm-up until it returns: HTTP serve passes its boot's readiness."""
    return (
        make_job_trigger_service(c),
        make_fs_watcher_service(c),
        make_workspace_sweep_service(c),
        make_history_sync_service(c.admin_router.history_sync),
        # Never awaited before the lifespan yields: the handshake must not wait on the index.
        # Its threads finish before it returns, so the store close after it is safe.
        make_search_warm_service(c, after=warm_after),
    )


def build_serve_server(
    c: Components,
    *,
    transport: str = "stdio",
    host: str = "127.0.0.1",
    enable_spoke: bool = False,
    services: Sequence[Callable[[SimpleNamespace], Awaitable[None]]] | None = None,
    web_url: str | None = None,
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
                scope.spawn(_drive(svc(ctx)))
            yield
        # Invariant D: services + spoke are down, and no index build is left running; only now
        # release the store handles.
        await c.retrieval.settle()
        c.graph.close()
        c.audit.close()
        c.search.close()

    server = fastmcp_server_from_components(
        c,
        instructions=resolve_instructions(c, web_url=web_url),
        lifespan=_lifespan,
        same_host=is_same_host(transport, host),
    )
    register_entity_resources(server, store=c.entity_store, ontology=c.ontology, graph=c.graph, intro=c.meta_router.intro, audit=c.emitter)
    return server


def build_agent_http_app(server: FastMCP, hosts: Sequence[str] = ()) -> ResponseOnceMiddleware:
    """The agent-surface ASGI app: FastMCP Streamable HTTP with Host/Origin protection.

    Shared by :func:`serve` (run under uvicorn on a fixed port) and the owner-bridge
    e2e (run under ``serve_mcp``), so both drive the *same* wired surface. The
    server's own ``http_app`` carries the serve lifespan (spoke + services + Invariant-D
    teardown). There is no token: the network is the boundary (ADR 0066).

    Host/Origin protection is set here because fastmcp's default is off:
    a request whose ``Host`` is not loopback, the address it reached, or one of ``hosts`` is
    refused 421, and a browser ``Origin`` from elsewhere 403, so a DNS-rebound page cannot
    drive verbs.
    """
    return ResponseOnceMiddleware(server.http_app(path=MCP_PATH, host_origin_protection=True, allowed_hosts=list(hosts)))


def open_components(instance: str, vault_root: Path | None, config_root: Path | None) -> Components:
    """:func:`build_components` for a server: a vault in another format is refused, and the
    refusal recorded where the operator surfaces look (`a2kay status`, the menu bar), not
    only on stderr (ADR 0051)."""
    try:
        return build_components(instance, vault_root=vault_root, config_root=config_root)
    except VaultFormatError as exc:
        layout = VaultLayout.resolve(instance, vault_root, config_root)
        record_format_refusal(layout.history_status_path, str(exc))
        raise


def conflict_lock_blocker(lock: MergeLock) -> Blocker:
    """The conflict lock as a readiness blocker: while a merge waits on a person, every verb
    refuses, so the server is not ready; it names the conflicted files."""

    def held() -> Stage | None:
        if not lock.locked():
            return None
        files = lock.conflicted()
        return Stage("conflict_lock", f"conflict lock on {len(files)} file(s): resolve them, then run `a2kay sync`", files=files)

    return held


def _rerank_details() -> dict[str, object]:
    """What ``/healthz`` adds after ready: ``rerank`` (a find is fused until ``ready``) and ``search`` (every model, embedder too)."""
    models = rerank_models()
    return {"rerank": rerank.status(models), "search": search_status(models), "lock": lock_drift.current().to_json()}


class HttpServer:
    """The shared server over HTTP: ``/healthz`` from its first second, the vault behind it.

    uvicorn binds the port before the vault is opened, so a deployment that must first
    clone the vault or pull models answers ``/healthz`` throughout (ADR 0066 decision 5).
    Those stages go in :meth:`_boot` before ``opening``, each as a ``readiness.stage``.
    A boot that fails stops the server, and :meth:`run` raises what failed.

    ``models`` is the model cache the ``models`` stage fills where a file is missing; ``None``
    skips the stage (a process whose models are fake loads none).
    """

    def __init__(
        self,
        instance: str,
        *,
        readiness: Readiness,
        host: str = "127.0.0.1",
        port: int = DEFAULT_PORT,
        vault_root: Path | None = None,
        config_root: Path | None = None,
        models: ModelCache | None = None,
    ) -> None:
        import uvicorn  # noqa: PLC0415 — heavy; only the http serve side pays for it

        self.readiness = readiness
        self._instance, self._host, self._port = instance, host, port
        self._vault_root, self._config_root = vault_root, config_root
        self._hosts = allowed_hosts(os.environ)
        self._lag_threshold = lag_threshold(os.environ)
        self._models = models
        self._version = build_identity()
        self.gate = ReadinessGate(
            readiness, self._boot, version=self._version, on_failure=lambda _exc: self.stop(), details=_rerank_details
        )
        # uvicorn's own log stays at warning: the access log of every probe is noise.
        self.server: uvicorn.Server = uvicorn.Server(uvicorn.Config(self.gate, host=host, port=port, log_level="warning", lifespan="on"))

    def run(self) -> None:
        """Serve until stopped (a signal, :meth:`stop`); raise what refused the start, if anything did."""
        log = logging.getLogger(STARTUP_LOGGER)
        vault = self._vault_root or default_vault_root()
        log.info("version %s, vault %s (instance %s)", self._version, vault, self._instance)
        drift = lock_drift.current()
        (log.warning if drift.state == "drift" else log.info)("%s", drift.summary())
        log.info("listening on http://%s:%s, %s answers from now on", self._host, self._port, HEALTHZ_PATH)
        self.server.run()
        if self.gate.failure is not None:
            raise self.gate.failure

    def stop(self) -> None:
        self.server.should_exit = True

    async def _open(self) -> Components:
        work = asyncio.ensure_future(asyncio.to_thread(open_components, self._instance, self._vault_root, self._config_root))
        try:
            return await asyncio.shield(work)
        except asyncio.CancelledError:
            # Stopped while opening: what the thread opened is closed, the owner lock released.
            with contextlib.suppress(BaseException):
                (await work).close()
            raise

    async def _pull_models(self, models: ModelCache) -> None:
        """The ``models`` stage: pull the files missing from the cache; skipped, and said so, when none is.

        A failed pull raises, which refuses the start: the process exits non-zero and the
        next start (the container's restart) pulls again, keeping what was verified."""
        log = logging.getLogger(STARTUP_LOGGER)
        missing = await asyncio.to_thread(models.missing)
        if not missing:
            await asyncio.to_thread(models.pin_main)
            log.info("models: present at their pinned revisions in %s", models.cache)
            return
        size = sum(f.size for f in missing)
        with self.readiness.stage("models", f"pulling {len(missing)} model file(s), {size / 1_000_000:.1f} MB, into {models.cache}"):
            await asyncio.to_thread(models.pull, missing, progress=self.readiness.progress, say=lambda line: log.info("models: %s", line))

    async def _preimport(self) -> None:
        """The ``imports`` stage: import, before any agent call can arrive, what the first request would.

        The model libraries (onnxruntime, llama.cpp) and FastMCP's first-request modules each hold the GIL
        while they load, so a find or the warm-up that imported them stalled the loop for every client
        (a2kay-6x01.48). Fake models load no library, so their stack is left out. A library that will not
        import is reported by ``preimport.load`` and left to the code that uses it, which fails loud there."""
        names = preimport.FIRST_REQUEST if models_faked() else (*preimport.MODEL_STACK, *preimport.FIRST_REQUEST)
        with self.readiness.stage("imports", "importing the model libraries and what the first request would"):
            await asyncio.to_thread(preimport.load, names)

    async def _parse_tokenizers(self) -> None:
        """The ``tokenizers`` stage: parse the rerankers' tokenizers before any agent call can arrive.

        Each parse holds the GIL for 0.6 to 0.8 s, whatever thread runs it, so it stalls /healthz and
        any MCP call that lands during it. Here nothing but /healthz is published yet, and the stage log
        says how long it took (a2kay-6x01.48). A missing file is left for the warm-up to report."""
        models = rerank_models()
        if models_faked() or not models:
            return
        with self.readiness.stage("tokenizers", "parsing the rerankers' tokenizers"):
            try:
                await asyncio.to_thread(rerank.load_tokenizers, models)
            except Exception:
                logging.getLogger(STARTUP_LOGGER).exception("tokenizers: failed; the warm-up loads the reranker and reports it")

    async def _fetch_vault(self) -> None:
        """The deployment's vault (ADR 0066 decision 3): its deploy key put in place, an empty
        folder cloned from ``A2KAY_VAULT_REMOTE`` (the ``cloning`` stage) or refused."""
        source = VaultSource.from_env(os.environ)
        source.require_key_for_remote()
        layout = VaultLayout.resolve(self._instance, self._vault_root, self._config_root)
        if source.ssh_key is not None:
            # Into the process environment: git-porcelain builds every child's env from it and only
            # defaults GIT_SSH_COMMAND, which beats core.sshCommand, so the clone, sync's fetch and
            # push and their LFS halves all go over the key.
            os.environ["GIT_SSH_COMMAND"] = install_deploy_key(source.ssh_key, layout.deploy_key_dir)
            logging.getLogger(STARTUP_LOGGER).info("deploy key: %s, for every git fetch and push", layout.deploy_key_dir / "deploy_key")
        if not is_empty(layout.vault_root):
            # Before the format guard: another machine may have migrated this vault already (a2kay-sk1e).
            await asyncio.to_thread(fast_forward_older_vault, layout.vault_root)
            await self._migrate_older_vault(layout)
            return
        if source.remote is None:
            raise refuse_empty(layout.vault_root)
        with self.readiness.stage("cloning", f"cloning the vault from {REMOTE_ENV}"):
            await asyncio.to_thread(clone_vault, source.remote, layout.vault_root, progress=self.readiness.progress)

    async def _migrate_older_vault(self, layout: VaultLayout) -> None:
        """An older vault is migrated here when that loses nothing (a2kay-0fw0.4), else refused as before, recorded for the surfaces."""
        try:
            await asyncio.to_thread(migrate_older_vault, layout, logging.getLogger(STARTUP_LOGGER).info)
        except VaultFormatError as exc:
            record_format_refusal(layout.history_status_path, str(exc))
            raise

    def _where(self) -> str:
        """Where the server stands, for a stall report: the readiness stage and the model warm-up."""
        details = _rerank_details()
        rerank_state, search_state = (cast("dict[str, object]", details[k])["state"] for k in ("rerank", "search"))
        return f"{self.readiness.current().name}; rerank {rerank_state}, search {search_state}"

    async def _boot(self, publish: Callable[[ASGIApp], None]) -> None:
        # The loop watches itself for stalls from the first second (a2kay-6x01.48).
        watchdog = LoopLagWatchdog(logging.getLogger(STARTUP_LOGGER), stage=self._where, threshold=self._lag_threshold)
        async with watchdog.watching():
            await self._boot_stages(publish)

    async def _boot_stages(self, publish: Callable[[ASGIApp], None]) -> None:
        # The vault first: a deployment that cannot have one is refused before gigabytes of models.
        await self._fetch_vault()
        if self._models is not None:
            await self._pull_models(self._models)
        await self._preimport()
        await self._parse_tokenizers()
        with self.readiness.stage("opening", "opening the vault and its derived stores"):
            c = await self._open()
        remove_blocker = self.readiness.add_blocker(conflict_lock_blocker(MergeLock(c.layout.vault_root, c.layout.history_status_path)))
        # The warm-up waits for the boot's own indexing stage, which builds the index and names its progress.
        booted = asyncio.Event()
        remove_listener = self.readiness.subscribe(lambda event, _stage: booted.set() if event == "ready" else None)
        try:
            c.search.progress = self.readiness.progress
            web_url = startup_web_url(self._host, self._port, override=os.environ.get(WEB_URL_ENV))
            services = default_services(c, warm_after=booted.wait)
            server = build_serve_server(c, transport="http", host=self._host, enable_spoke=True, web_url=web_url, services=services)
            # Host/Origin protection on in either mode; fastmcp's default is off (build_agent_http_app).
            http = server.http_app(path=MCP_PATH, host_origin_protection=True, allowed_hosts=list(self._hosts))
            async with contextlib.AsyncExitStack() as running:
                # The serve lifespan: boot recovery of the history, the spoke, the services.
                with self.readiness.stage("recovering", "committing what the last run left, starting the services"):
                    await running.enter_async_context(http.lifespan(http))
                # No surface carries a token (ADR 0066, ADR 0078): local only, or behind the operator's own proxy.
                # The owner API and the UI answer ahead of `http`, so its Host/Origin protection never sees them:
                # one guard in front of the whole port refuses a page from elsewhere (a2kay-qh19).
                surfaces = UiStatic(ResponseOnceMiddleware(await owner_api(c, http)), ui_root())
                publish(browser_guard(surfaces, self._hosts))
                # Sessions are served from here on: the handshake never waits on the index.
                with self.readiness.stage("indexing", "building the search index"):
                    try:
                        await c.retrieval.ensure_search(c.write_scope.guard)
                    except Exception:
                        # The first `search` retries the build; a failed one must not end serve.
                        logging.getLogger(STARTUP_LOGGER).exception("indexing failed; the first search builds the index")
                self.readiness.ready()
                await asyncio.Event().wait()
        finally:
            remove_listener()
            remove_blocker()
            c.close()


def serve(
    instance: str = "default",
    *,
    transport: str = "stdio",
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
    vault_root: Path | None = None,
    config_root: Path | None = None,
    log_file: Path | None = None,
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
    if transport == "stdio":
        # stdout is the MCP channel here: no startup log, no /healthz.
        c = open_components(instance, vault_root, config_root)
        build_serve_server(c, transport=transport, host=host, enable_spoke=True).run(transport="stdio")
        return
    # The shared server: many sessions attach over TCP; /healthz answers from the first second,
    # and the startup is told on stdout.
    _install_sse_writer_noise_filter()  # frequent probe disconnects would otherwise flood the log
    readiness = Readiness()
    undo = log_stages(readiness, sys.stdout, log_file=log_file)  # stdout always; the file too when the tray names one
    try:
        # Missing models are pulled before the vault opens; a process whose models are fake loads none.
        models = None if models_faked() else ModelCache.from_env()
        HttpServer(instance, readiness=readiness, host=host, port=port, vault_root=vault_root, config_root=config_root, models=models).run()
    finally:
        undo()


__all__ = [
    "HttpServer",
    "build_agent_http_app",
    "build_serve_server",
    "conflict_lock_blocker",
    "default_services",
    "is_same_host",
    "open_components",
    "resolve_instructions",
    "serve",
    "serve_cli_endpoint",
]
