from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import os
import sys
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast, override

from asgi_gate import ResponseOnceMiddleware
from async_scope import ResourceScope, to_thread_joined
from atomic_io import atomic_write_text

from a2kay.app import build_components
from a2kay.core import lock_drift
from a2kay.core.ports import DEFAULT_PORT
from a2kay.core.typed_errors import VaultFormatError
from a2kay.core.vault.config_home import default_vault_root
from a2kay.core.vault.layout import VaultLayout
from a2kay.core.vault.owner_lock import OwnerLock
from a2kay.core.web_base import WEB_URL_ENV, startup_web_url
from a2kay.core.writes.read_only import read_only
from a2kay.mcp.loopback import serve_internal_spoke
from a2kay.mcp.resources import register_entity_resources
from a2kay.mcp.server import build_cli_server, fastmcp_server_from_components, owner_api
from a2kay.services.discovery.sections import connect_pitch
from a2kay.services.history.commits import recover_at_boot
from a2kay.services.history.sweep import make_workspace_sweep_service
from a2kay.services.history.sync import MergeLock, make_history_sync_service, record_format_refusal
from a2kay.services.history.sync.server_setting import remember
from a2kay.services.history.sync.status import read_status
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
from a2kay.services.jobs.status_notes import StatusNotes, make_status_note_service, status_server_name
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
from a2kay.transport.stage_log import STARTUP_LOGGER, log_stages
from a2kay.transport.ui_static import UiStatic, ui_root
from a2kay.transport.version import build_identity
from a2kay.verb_surface.grammar import write_verb_table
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
OWNER_RELEASE_WAIT = 10.0


def resolve_instructions(_c: Components, *, web_url: str | None = None) -> str:
    return os.environ.get("A2KAY_MCP_INSTRUCTIONS") or connect_pitch(web_url)


class _SseWriterNoiseFilter(logging.Filter):
    _MESSAGES = frozenset({"Error in standalone SSE writer", "Error handling POST request"})

    @override
    def filter(self, record: logging.LogRecord) -> bool:
        if record.getMessage() not in self._MESSAGES:
            return True
        exc = record.exc_info[1] if record.exc_info else None
        return type(exc).__name__ != "ClosedResourceError"


def _install_sse_writer_noise_filter() -> None:
    logger = logging.getLogger("mcp.server.streamable_http")
    if not any(isinstance(f, _SseWriterNoiseFilter) for f in logger.filters):
        logger.addFilter(_SseWriterNoiseFilter())


@contextlib.asynccontextmanager
async def _already_bound(url: str) -> AsyncGenerator[str]:
    yield url


@contextlib.asynccontextmanager
async def serve_cli_endpoint(c: Components) -> AsyncGenerator[str]:
    app = build_cli_server(c).http_app(path=MCP_PATH, host_origin_protection=True, json_response=True)
    path = c.layout.cli_url_path
    await write_verb_table()
    async with serve_mcp(app) as url:
        atomic_write_text(path, url)
        try:
            yield url
        finally:
            path.unlink(missing_ok=True)


_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", ""})


def is_same_host(transport: str, host: str) -> bool:
    return transport == "stdio" or host.strip().lower() in _LOOPBACK_HOSTS


async def _drive(service: Awaitable[None]) -> None:
    await service


def default_services(
    c: Components, *, warm_after: Callable[[], Awaitable[object]] | None = None
) -> tuple[Callable[[SimpleNamespace], Awaitable[None]], ...]:
    return (
        make_job_trigger_service(c, job_flow=c.admin_router.job_flow),
        make_status_note_service(
            StatusNotes(c.layout.vault_root, status_server_name(c.layout.config_root), now=c.job_health.now),
            local=c.job_health.publishable_warnings,
            receive=c.job_health.set_peers,
            pending=lambda: read_status(c.layout.history_status_path).unpushed,
            affected=c.job_health.affected_files,
        ),
        make_fs_watcher_service(c),
        make_workspace_sweep_service(c),
        make_history_sync_service(c.admin_router.history_sync),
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
    if not read_only():
        remember(c.layout.vault_root)
    if services is None:
        services = default_services(c)

    @contextlib.asynccontextmanager
    async def _lifespan(_server: FastMCP) -> AsyncGenerator[None]:
        try:
            async with ResourceScope() as scope:
                internal_url = cast("str", await scope.enter(serve_internal_spoke(c))) if enable_spoke else None
                if internal_url is not None:
                    c.admin_router.job_spoke = functools.partial(_already_bound, internal_url)
                await asyncio.to_thread(c.history.lfs_ready)
                await recover_at_boot(c.write_scope, c.history)
                if enable_spoke:
                    _ = await scope.enter(serve_cli_endpoint(c))
                ctx = SimpleNamespace(internal_url=internal_url, transport=transport)
                for svc in services:
                    scope.spawn(_drive(svc(ctx)))
                yield
        finally:
            try:
                await c.retrieval.settle()
            finally:
                c.close()

    server = fastmcp_server_from_components(
        c,
        instructions=resolve_instructions(c, web_url=web_url),
        lifespan=_lifespan,
        same_host=is_same_host(transport, host),
    )
    register_entity_resources(server, store=c.entity_store, ontology=c.ontology, graph=c.graph, intro=c.meta_router.intro, audit=c.emitter)
    return server


def build_agent_http_app(server: FastMCP, hosts: Sequence[str] = ()) -> ResponseOnceMiddleware:
    return ResponseOnceMiddleware(server.http_app(path=MCP_PATH, host_origin_protection=True, allowed_hosts=list(hosts)))


def open_components(instance: str, vault_root: Path | None, config_root: Path | None) -> Components:
    try:
        return build_components(instance, vault_root=vault_root, config_root=config_root)
    except VaultFormatError as exc:
        layout = VaultLayout.resolve(instance, vault_root, config_root)
        record_format_refusal(layout.history_status_path, str(exc))
        raise


def conflict_lock_blocker(lock: MergeLock) -> Blocker:

    def held() -> Stage | None:
        if not lock.locked():
            return None
        files = lock.disclosure()
        return Stage("conflict_lock", f"conflict lock: {files.summary}; resolve them, then run `a2kay sync`", files=files.named)

    return held


def _rerank_details() -> dict[str, object]:
    models = rerank_models()
    return {"rerank": rerank.status(models), "search": search_status(models), "lock": lock_drift.current().to_json()}


class HttpServer:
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
        import uvicorn  # noqa: PLC0415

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
        self.server: uvicorn.Server = uvicorn.Server(uvicorn.Config(self.gate, host=host, port=port, log_level="warning", lifespan="on"))

    def run(self) -> None:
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
            with contextlib.suppress(BaseException):
                (await work).close()
            raise

    async def _pull_models(self, models: ModelCache) -> None:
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
        names = preimport.FIRST_REQUEST if models_faked() else (*preimport.MODEL_STACK, *preimport.FIRST_REQUEST)
        with self.readiness.stage("imports", "importing the model libraries and what the first request would"):
            await asyncio.to_thread(preimport.load, names)

    async def _parse_tokenizers(self) -> None:
        models = rerank_models()
        if models_faked() or not models:
            return
        with self.readiness.stage("tokenizers", "parsing the rerankers' tokenizers"):
            try:
                await asyncio.to_thread(rerank.load_tokenizers, models)
            except Exception:
                logging.getLogger(STARTUP_LOGGER).exception("tokenizers: failed; the warm-up loads the reranker and reports it")

    async def _fetch_vault(self) -> None:
        source = VaultSource.from_env(os.environ)
        source.require_key_for_remote()
        layout = VaultLayout.resolve(self._instance, self._vault_root, self._config_root)
        if source.ssh_key is not None:
            os.environ["GIT_SSH_COMMAND"] = install_deploy_key(source.ssh_key, layout.deploy_key_dir)
            logging.getLogger(STARTUP_LOGGER).info("deploy key: %s, for every git fetch and push", layout.deploy_key_dir / "deploy_key")
        if not is_empty(layout.vault_root):
            await asyncio.to_thread(fast_forward_older_vault, layout.vault_root)
            await self._migrate_older_vault(layout)
            return
        if source.remote is None:
            raise refuse_empty(layout.vault_root)
        with self.readiness.stage("cloning", f"cloning the vault from {REMOTE_ENV}"):
            await asyncio.to_thread(clone_vault, source.remote, layout.vault_root, progress=self.readiness.progress)

    async def _migrate_older_vault(self, layout: VaultLayout) -> None:
        try:
            await asyncio.to_thread(migrate_older_vault, layout, logging.getLogger(STARTUP_LOGGER).info)
        except VaultFormatError as exc:
            record_format_refusal(layout.history_status_path, str(exc))
            raise

    def _where(self) -> str:
        details = _rerank_details()
        rerank_state, search_state = (cast("dict[str, object]", details[k])["state"] for k in ("rerank", "search"))
        return f"{self.readiness.current().name}; rerank {rerank_state}, search {search_state}"

    async def _boot(self, publish: Callable[[ASGIApp], None]) -> None:
        layout = VaultLayout.resolve(self._instance, self._vault_root, self._config_root)
        with contextlib.ExitStack() as ownership:

            def acquire_owner() -> None:
                owner = OwnerLock.acquire(layout.owner_lock, vault=layout.vault_root, timeout=OWNER_RELEASE_WAIT)
                _ = ownership.callback(owner.release)

            with self.readiness.stage("ownership", f"waiting up to {OWNER_RELEASE_WAIT:g}s for the previous server to release the vault"):
                await to_thread_joined(acquire_owner)
            watchdog = LoopLagWatchdog(logging.getLogger(STARTUP_LOGGER), stage=self._where, threshold=self._lag_threshold)
            async with watchdog.watching():
                await self._boot_stages(publish)

    async def _boot_stages(self, publish: Callable[[ASGIApp], None]) -> None:
        await self._fetch_vault()
        if self._models is not None:
            await self._pull_models(self._models)
        await self._preimport()
        await self._parse_tokenizers()
        with self.readiness.stage("opening", "opening the vault and its derived stores"):
            c = await self._open()
        remove_blocker = self.readiness.add_blocker(
            conflict_lock_blocker(
                MergeLock(c.layout.vault_root, c.layout.history_status_path, graph=c.graph, schemas=lambda: c.ontology.schemas)
            )
        )
        booted = asyncio.Event()
        remove_listener = self.readiness.subscribe(lambda event, _stage: booted.set() if event == "ready" else None)
        try:
            c.search.progress = self.readiness.progress
            web_url = startup_web_url(self._host, self._port, override=os.environ.get(WEB_URL_ENV))
            services = default_services(c, warm_after=booted.wait)
            server = build_serve_server(c, transport="http", host=self._host, enable_spoke=True, web_url=web_url, services=services)
            http = server.http_app(path=MCP_PATH, host_origin_protection=True, allowed_hosts=list(self._hosts))
            async with contextlib.AsyncExitStack() as running:
                with self.readiness.stage("recovering", "committing what the last run left, starting the services"):
                    await running.enter_async_context(http.lifespan(http))
                surfaces = UiStatic(ResponseOnceMiddleware(await owner_api(c, http)), ui_root())
                publish(browser_guard(surfaces, self._hosts))
                with self.readiness.stage("indexing", "building the search index"):
                    try:
                        await c.retrieval.ensure_search(c.write_scope.guard)
                    except Exception:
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
    if transport == "stdio":
        c = open_components(instance, vault_root, config_root)
        build_serve_server(c, transport=transport, host=host, enable_spoke=True).run(transport="stdio")
        return
    _install_sse_writer_noise_filter()
    readiness = Readiness()
    undo = log_stages(readiness, sys.stdout, log_file=log_file)
    try:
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
