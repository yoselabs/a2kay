from __future__ import annotations

import asyncio
import logging
import threading
from typing import TYPE_CHECKING, override

import pytest
from anyio import ClosedResourceError
from asgi_gate import ResponseOnceMiddleware
from fastmcp import Client, FastMCP
from git_porcelain.testing import git
from process_lock import ProcessLock, probe

from a2kay.core.vault.layout import VaultLayout
from a2kay.serve import (
    HttpServer,
    _install_sse_writer_noise_filter,
    _SseWriterNoiseFilter,
    build_agent_http_app,
    build_serve_server,
    resolve_instructions,
)
from a2kay.services.discovery.sections import connect_pitch
from a2kay.transport.endpoint import serve_mcp
from a2kay.transport.readiness import Readiness
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from starlette.types import Message, Receive, Scope, Send

    from a2kay.app import Components

_FROZEN_MCP_TOOLS = {"read", "find", "create", "update", "delete", "attachment", "intro", "feedback"}


def test_http_startup_owns_the_vault_before_boot_work_and_releases_it_on_failure(tmp_path: Path) -> None:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")

    class FailingServer(HttpServer):
        @override
        async def _boot_stages(self, publish: object) -> None:
            assert probe(layout.owner_lock).held
            msg = "startup failed"
            raise ValueError(msg)

    server = FailingServer("kay-test", readiness=Readiness(), vault_root=layout.vault_root, config_root=tmp_path / "config")
    with pytest.raises(ValueError, match="startup failed"):
        asyncio.run(server._boot(lambda _app: None))
    assert not probe(layout.owner_lock).held


def test_cancelling_http_startup_while_waiting_does_not_leave_a_late_owner_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    server = HttpServer("kay-test", readiness=Readiness(), vault_root=layout.vault_root, config_root=tmp_path / "config")
    waiting, release = threading.Event(), threading.Event()
    acquire = ProcessLock.acquire

    def take(cls: type[ProcessLock], path: Path, *, timeout: float = 0.0) -> ProcessLock:
        assert timeout == 10
        waiting.set()
        assert release.wait(1.0)
        return acquire(path)

    monkeypatch.setattr(ProcessLock, "acquire", classmethod(take))

    async def cancel() -> None:
        task = asyncio.create_task(server._boot(lambda _app: None))
        try:
            assert await asyncio.to_thread(waiting.wait, 1.0)
            task.cancel()
        finally:
            release.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel())
    assert not probe(layout.owner_lock).held


def _components(tmp_path: Path) -> Components:
    return init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def test_server_records_its_merge_setting_and_removes_it_when_disabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _components(tmp_path)
    git(c.layout.vault_root, "init", "-q")
    marker = c.layout.vault_root / ".git/a2kay-sync-merge"
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    build_serve_server(c, services=())
    assert marker.read_text() == "records\n"
    monkeypatch.delenv("A2KAY_SYNC_MERGE")
    build_serve_server(c, services=())
    assert not marker.exists()


def test_serve_server_serves_tools_and_entity_resources(tmp_path: Path) -> None:
    c = _components(tmp_path)
    server = build_serve_server(c)

    async def _drive() -> tuple[set[str], set[str], str]:
        async with Client(server) as client:
            await client.call_tool("create", {"type": "project", "body": "Notes.\n", "id": "p1", "title": "First"})
            tools = {t.name for t in await client.list_tools()}
            resources = {str(r.uri) for r in await client.list_resources()}
            index = await client.read_resource("kay://entity")
            index_text = getattr(index[0], "text", "") if index else ""
            return tools, resources, index_text

    tools, resources, index_text = asyncio.run(_drive())
    assert tools == _FROZEN_MCP_TOOLS
    assert {"kay://entity", "kay://intro"} <= resources
    assert "# a2kay entities" in index_text


def test_lifespan_stops_services_before_closing_stores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []

    async def _forever(_ctx: object) -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            events.append("service-stopped")
            raise

    monkeypatch.setattr("a2kay.serve.make_job_trigger_service", lambda _c, *, job_flow=None: _forever)
    monkeypatch.setattr("a2kay.serve.make_fs_watcher_service", lambda _c: _forever)

    c = _components(tmp_path)
    for store, name in ((c.graph, "graph"), (c.audit, "audit"), (c.search, "search")):
        original = store.close

        def _spy(original: Callable[[], object] = original, name: str = name) -> object:
            events.append(f"close-{name}")
            return original()

        monkeypatch.setattr(store, "close", _spy)

    server = build_serve_server(c)

    async def _session() -> None:
        async with Client(server):
            pass

    asyncio.run(_session())

    assert events == ["service-stopped", "service-stopped", "close-graph", "close-audit", "close-search"]


def test_instructions_env_wins_over_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _components(tmp_path)
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    assert resolve_instructions(c) == connect_pitch()
    monkeypatch.setenv("A2KAY_MCP_INSTRUCTIONS", "custom pitch")
    assert resolve_instructions(c) == "custom pitch"


def _sse_record(msg: str, exc: BaseException | None) -> logging.LogRecord:
    return logging.LogRecord(
        name="mcp.server.streamable_http",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg=msg,
        args=(),
        exc_info=(type(exc), exc, exc.__traceback__) if exc else None,
    )


def test_sse_writer_noise_filter_drops_only_the_benign_close_race() -> None:
    f = _SseWriterNoiseFilter()

    try:
        raise ClosedResourceError
    except ClosedResourceError as exc:
        benign = _sse_record("Error in standalone SSE writer", exc)
    assert f.filter(benign) is False

    try:
        msg = "boom"
        raise RuntimeError(msg)
    except RuntimeError as exc:
        real = _sse_record("Error in standalone SSE writer", exc)
    assert f.filter(real) is True
    assert f.filter(_sse_record("some other failure", None)) is True


def test_install_attaches_the_filter_once_to_the_mcp_logger() -> None:
    logger = logging.getLogger("mcp.server.streamable_http")
    saved = list(logger.filters)
    try:
        logger.filters = []
        _install_sse_writer_noise_filter()
        _install_sse_writer_noise_filter()
        assert sum(isinstance(fl, _SseWriterNoiseFilter) for fl in logger.filters) == 1
    finally:
        logger.filters = saved


_JSON_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
_INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "probe", "version": "1"}},
}


@pytest.mark.net
@pytest.mark.parametrize("close_how", ["stream-closed-mid-request", "session-terminated"])
def test_a_post_to_a_session_that_just_ended_logs_no_traceback(close_how: str, caplog: pytest.LogCaptureFixture) -> None:
    import httpx  # noqa: PLC0415
    from fastmcp.server.http import StreamableHTTPASGIApp  # noqa: PLC0415
    from starlette.applications import Starlette  # noqa: PLC0415
    from starlette.routing import Route  # noqa: PLC0415

    app = build_agent_http_app(FastMCP("probe"))
    headers = _JSON_HEADERS
    initialized = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    logger = logging.getLogger("mcp.server.streamable_http")
    saved = list(logger.filters)

    async def scenario() -> tuple[int, int]:
        async with serve_mcp(app) as url, httpx.AsyncClient() as http:
            opened = await http.post(url, headers=headers, json=_INITIALIZE)
            session = {"mcp-session-id": opened.headers["mcp-session-id"], "mcp-protocol-version": "2025-06-18"}
            inner = app._app
            assert isinstance(inner, Starlette)
            route = inner.routes[0]
            assert isinstance(route, Route)
            handler = route.app
            assert isinstance(handler, StreamableHTTPASGIApp)
            manager = handler.session_manager
            assert manager is not None
            transport = manager._server_instances[session["mcp-session-id"]]
            if close_how == "stream-closed-mid-request":
                assert transport._read_stream_writer is not None
                await transport._read_stream_writer.aclose()
            else:
                await transport.terminate()
            late = await http.post(url, headers={**headers, **session}, json=initialized)
            again = await http.post(url, headers={**headers, **session}, json={**initialized, "id": 2, "method": "tools/list"})
            return late.status_code, again.status_code

    try:
        logger.filters = []
        _install_sse_writer_noise_filter()
        with caplog.at_level(logging.ERROR):
            late, again = asyncio.run(scenario())
    finally:
        logger.filters = saved

    assert late in {202, 404}
    assert again in {202, 404}
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == []


def test_response_once_drops_a_second_response_and_the_closed_stream_error_after_it() -> None:
    sent: list[str] = []

    async def late_failure(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 202, "headers": []})
        await send({"type": "http.response.body", "body": b""})
        await send({"type": "http.response.start", "status": 500, "headers": []})
        await send({"type": "http.response.body", "body": b"boom"})
        raise ClosedResourceError

    async def record(message: Message) -> None:
        sent.append(f"{message['type']}:{message.get('status', message.get('body'))}")

    async def never() -> Message:
        raise AssertionError

    asyncio.run(ResponseOnceMiddleware(late_failure)({"type": "http"}, never, record))
    assert sent == ["http.response.start:202", "http.response.body:b''"]

    async def early_failure(scope: Scope, receive: Receive, send: Send) -> None:
        raise ClosedResourceError

    with pytest.raises(ClosedResourceError):
        asyncio.run(ResponseOnceMiddleware(early_failure)({"type": "http"}, never, record))
