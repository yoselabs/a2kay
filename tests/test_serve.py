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
from typing import TYPE_CHECKING, Any

from anyio import ClosedResourceError
from fastmcp import Client

from a2kay.app import _INTRO_PITCH
from a2kay.serve import (
    _install_sse_writer_noise_filter,
    _resolve_instructions,
    _SseWriterNoiseFilter,
    build_serve_server,
)
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

_FROZEN_MCP_TOOLS = {
    "entity_create",
    "entity_update",
    "entity_delete",
    "entity_move",
    "entity_read",
    "search",
    "graph_query",
    "graph_validate_vault",
    "meta_intro",
    "meta_feedback",
    "entity_download",
    "entity_fetch_resource",
}


def _components(tmp_path: Path) -> Any:
    return init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def test_serve_server_serves_tools_and_entity_resources(tmp_path: Path) -> None:
    c = _components(tmp_path)
    server = build_serve_server(c)

    async def _drive() -> tuple[set[str], set[str], str]:
        async with Client(server) as client:
            await client.call_tool(
                "entity_create",
                {"type": "project", "id": "p1", "slug": "p1", "frontmatter": {"title": "First"}},
            )
            tools = {t.name for t in await client.list_tools()}
            resources = {str(r.uri) for r in await client.list_resources()}
            index = await client.read_resource("kay://entity")
            index_text = getattr(index[0], "text", "") if index else ""
            return tools, resources, index_text

    tools, resources, index_text = asyncio.run(_drive())
    assert tools == _FROZEN_MCP_TOOLS
    # The entity index + browse resources are served (the template is a resource
    # template, so it surfaces via read, not the static list).
    assert "kay://entity" in resources
    assert "# a2kay entities" in index_text


def test_lifespan_stops_services_before_closing_stores(tmp_path: Path, monkeypatch: Any) -> None:
    """Invariant D: on shutdown, on-serve services stop, THEN the DuckDB sidecars
    close — in graph→audit→search order — so no service races a closed handle.
    """
    events: list[str] = []

    async def _forever(_ctx: Any) -> None:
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

        def _spy(original: Any = original, name: str = name) -> Any:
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


def test_instructions_env_wins_over_default(monkeypatch: Any) -> None:
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    assert _resolve_instructions() == _INTRO_PITCH
    monkeypatch.setenv("A2KAY_MCP_INSTRUCTIONS", "custom pitch")
    assert _resolve_instructions() == "custom pitch"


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
