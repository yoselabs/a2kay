"""Phase 4 (sunset-a2kit-dependency): a2kay's own FastMCP serve path.

`build_serve_server(c)` is the serve-side strangler seam — the SAME wired
`Components` the App path serves, but on a plain `fastmcp.FastMCP`, with a2kay's
on-serve services + entity resources re-homed off a2kit. These tests pin the
serve-time behavior end-to-end through an in-memory `fastmcp.Client` (which runs
the server lifespan on connect/disconnect):

  * tools + entity resources are both served (the App path registered resources
    on `app.mcp`; here they land on the plain server);
  * the lifespan tears down the on-serve services BEFORE closing the DuckDB
    sidecars, and closes them in the frozen graph→audit→search order (Invariant D);
  * the connect-time instructions honor the env override (ADR 0022 parity).
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

import pytest
from anyio import ClosedResourceError
from fastmcp import Client, FastMCP

from a2kay.serve import (
    _install_sse_writer_noise_filter,
    _SseWriterNoiseFilter,
    build_agent_http_app,
    build_serve_server,
    resolve_instructions,
)
from a2kay.services.discovery.sections import connect_pitch
from a2kay.transport.endpoint import serve_mcp
from a2kay.transport.response_once import ResponseOnceMiddleware
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from starlette.types import Message, Receive, Scope, Send

    from a2kay.app import Components

# mcp-surface (mcp-wire-v2): exactly these eight, with no router prefix.
_FROZEN_MCP_TOOLS = {"read", "find", "create", "update", "delete", "attachment", "intro", "feedback"}


def _components(tmp_path: Path) -> Components:
    return init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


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
    # The entity index + browse resources are served (the template is a resource
    # template, so it surfaces via read, not the static list).
    assert {"kay://entity", "kay://intro"} <= resources
    assert "# a2kay entities" in index_text


def test_lifespan_stops_services_before_closing_stores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Invariant D: on shutdown, on-serve services stop, THEN the DuckDB sidecars
    close — in graph→audit→search order — so no service races a closed handle.
    """
    events: list[str] = []

    async def _forever(_ctx: object) -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            events.append("service-stopped")
            raise

    # Replace both on-serve services with a never-returning probe that records its
    # own cancellation, so the ordering against store-close is observable.
    monkeypatch.setattr("a2kay.serve.make_job_trigger_service", lambda _c: _forever)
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
            pass  # connect then disconnect → lifespan startup + shutdown

    asyncio.run(_session())

    # Both probe services were cancelled before any store closed; stores then
    # closed graph→audit→search.
    assert events == ["service-stopped", "service-stopped", "close-graph", "close-audit", "close-search"]


def test_instructions_env_wins_over_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _components(tmp_path)
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    assert resolve_instructions(c) == connect_pitch()
    monkeypatch.setenv("A2KAY_MCP_INSTRUCTIONS", "custom pitch")
    assert resolve_instructions(c) == "custom pitch"


def _sse_record(msg: str, exc: BaseException | None) -> logging.LogRecord:
    """A LogRecord as mcp's streamable-HTTP logger would emit it."""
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
    # mcp logs a full ERROR traceback every time a client's SSE stream closes cleanly
    # (the owner-daemon health probe opens+closes a session each poll). The filter drops
    # exactly that one benign record and lets every other error through.
    f = _SseWriterNoiseFilter()

    try:
        raise ClosedResourceError
    except ClosedResourceError as exc:
        benign = _sse_record("Error in standalone SSE writer", exc)
    assert f.filter(benign) is False  # the benign close race is suppressed

    try:
        msg = "boom"
        raise RuntimeError(msg)
    except RuntimeError as exc:
        real = _sse_record("Error in standalone SSE writer", exc)  # same msg, real cause
    assert f.filter(real) is True  # a non-benign cause is never hidden
    assert f.filter(_sse_record("some other failure", None)) is True  # unrelated record survives


def test_install_attaches_the_filter_once_to_the_mcp_logger() -> None:
    logger = logging.getLogger("mcp.server.streamable_http")
    saved = list(logger.filters)
    try:
        logger.filters = []
        _install_sse_writer_noise_filter()
        _install_sse_writer_noise_filter()  # idempotent: re-running serve must not stack filters
        assert sum(isinstance(fl, _SseWriterNoiseFilter) for fl in logger.filters) == 1
    finally:
        logger.filters = saved  # restore global logging state for other tests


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
    """a2kay-cy4v: the owner daemon's probe opens a session, sends ``initialized`` and closes it
    at once; the SDK answers the notification 202, then fails to hand it to the closed session
    and sends a 500 on top, so every poll logged an ASGI "response already completed" traceback.
    Asserted for both ways a session can be gone: a clean answer and an empty error log."""
    import httpx  # noqa: PLC0415 — test-only transport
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
                await transport.terminate()  # the SDK's own 404: "Session has been terminated"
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

    # no response went out yet: the error is the caller's to see
    with pytest.raises(ClosedResourceError):
        asyncio.run(ResponseOnceMiddleware(early_failure)({"type": "http"}, never, record))
