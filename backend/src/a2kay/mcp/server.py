from __future__ import annotations

import asyncio
import functools
import inspect
import json
import logging
import re
from typing import TYPE_CHECKING, cast, override

import verbs
from a2effect import UnexpectedDefect, codes
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from lean_wire import is_empty
from mcp.types import TextContent

from a2kay.core.calls.call_context import trace_of, via_cli_endpoint
from a2kay.core.lean_reply import lean, wire_json
from a2kay.core.typed_errors import A2KayError, UnknownArgumentError
from a2kay.core.writes.read_only import read_only
from a2kay.routers.job_health import JobHealth, JobNotices
from a2kay.services.asks import AskNotices, open_count_line
from a2kay.services.audit.middleware import bridged_session
from a2kay.services.history.migration_notice import take as take_migration_notice
from a2kay.services.history.sync import stop_line
from a2kay.services.jobs.history import JobErrorLog
from a2kay.wire.models import SENSITIVE_SHAPE

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from pathlib import Path

    import mcp.types as mt
    from fastmcp import FastMCP
    from fastmcp.tools import FunctionTool, Tool, ToolResult
    from starlette.types import ASGIApp

    from a2kay.app import Components
    from a2kay.services.graph.store import GraphReads

_LOG = logging.getLogger(__name__)

_LOCAL_PATH_PARAMS = frozenset({"attach", "body_file"})
_LOCAL_PATH_VERBS = frozenset({"create", "update"})
_SENSITIVE_VERBS = frozenset({"find", "read"})
_SENSITIVE_PARAM = "sensitive"
_SPOKE_ONLY_PARAMS: dict[str, frozenset[str]] = {
    "attachment": frozenset({"bound"}),
    "read": frozenset({"full"}),
}
_AGENT_NAMES = {"graph_query": "find"}

_INSTEAD: dict[tuple[str, str], str] = {
    ("read", "fields"): (
        "trim a read with outline=true (outline, no body), section=<id> (one part) or aspect=<name> (a plugin's fields alone); "
        "to change part of a body, update takes `edits`; "
        "if your client's tool list is stale, reconnect the MCP server (in Claude Code: /mcp)"
    ),
}


def _hint_for(tool: str, argument: str) -> str | None:
    if (instead := _INSTEAD.get((tool, argument))) is not None:
        return instead
    return SENSITIVE_SHAPE if argument.split(".", maxsplit=1)[0] == _SENSITIVE_PARAM else None


HTML_META_KEY = "a2kay/html"


class RenderMiddleware(Middleware):
    def __init__(self, renderer: Callable[[str, dict[str, object]], str | None]) -> None:
        self._render = renderer

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        result = await call_next(context)
        if result.is_error or not isinstance(result.structured_content, dict):
            return result
        html = self._render(context.message.name, result.structured_content)
        if html is not None:
            result.meta = {**(result.meta or {}), HTML_META_KEY: html}
        return result


class CliEndpointMiddleware(Middleware):
    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        with via_cli_endpoint():
            return await call_next(context)


class LeanReplyMiddleware(Middleware):
    def __init__(self, *, keep_structured: bool = True, tsv: bool = False) -> None:
        self._keep_structured = keep_structured
        self._tsv = tsv

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        result = await call_next(context)
        if result.is_error:
            return result
        if result.structured_content is not None:
            result.structured_content = lean(result.structured_content) if self._keep_structured else None
        first = result.content[0] if result.content else None
        if isinstance(first, TextContent):
            try:
                data = json.loads(first.text)
            except json.JSONDecodeError:
                return result
            text = wire_json(data, tsv=self._tsv)
            result.content = [TextContent(type="text", text=text), *result.content[1:]]
        return result


class AskNoticeMiddleware(Middleware):
    def __init__(self, notices: AskNotices) -> None:
        self._notices = notices

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        result = await call_next(context)
        line = await asyncio.to_thread(self._notices.line, _session_of(context))
        if line is not None:
            result.content = [*result.content, TextContent(type="text", text=line)]
        return result


class SyncStopMiddleware(Middleware):
    def __init__(self, status_path: Path, health: JobHealth | None = None) -> None:
        self._status_path = status_path
        self._health = health

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        result = await call_next(context)
        line = stop_line(self._status_path)
        if self._health is not None:
            warnings = await asyncio.to_thread(self._health.warnings)
            sync = next((w for w in warnings if w.subject == "sync" and w.code == "sync_stopped"), None)
            if sync is not None:
                line = f"STOP, the sync is failing: {sync.message}. Do not write or update until a person has resolved it."
        if line is not None:
            result.content = [*result.content, TextContent(type="text", text=line)]
        return result


class JobNoticeMiddleware(Middleware):
    def __init__(self, notices: JobNotices) -> None:
        self._notices = notices

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        result = await call_next(context)
        line = await asyncio.to_thread(self._notices.line, _session_of(context))
        if line is not None:
            result.content = [*result.content, TextContent(type="text", text=line)]
        return result


class MigrationNoticeMiddleware(Middleware):
    def __init__(self, status_path: Path) -> None:
        self._status_path = status_path

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        result = await call_next(context)
        text = take_migration_notice(self._status_path)
        if text is not None:
            result.content = [*result.content, TextContent(type="text", text=f"Notice: {text}")]
        return result


class CliAskNoticeMiddleware(Middleware):
    def __init__(self, graph: GraphReads) -> None:
        self._graph = graph

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        result = await call_next(context)
        line = open_count_line(self._graph)
        if line is not None:
            result.content = [*result.content, TextContent(type="text", text=line)]
        return result


def _session_of(context: MiddlewareContext[mt.CallToolRequestParams]) -> str:
    bridged = bridged_session()
    if bridged is not None:
        return bridged
    ctx = context.fastmcp_context
    try:
        return ctx.session_id if ctx is not None else "local"
    except RuntimeError:
        return "local"


def _without_nested_local_paths(fn: Callable[..., Awaitable[object]], tool: str) -> Callable[..., Awaitable[object]]:

    @functools.wraps(fn)
    async def _checked(**kwargs: object) -> object:
        for i, item in enumerate(cast("list[object]", kwargs.get("items") or [])):
            for name in sorted(_LOCAL_PATH_PARAMS):
                if isinstance(item, dict) and not is_empty(cast("dict[str, object]", item).get(name)):
                    argument = f"items.{i}.{name}"
                    msg = f"unknown_argument: {argument} is not offered: the server cannot read this caller's files"
                    raise UnknownArgumentError(msg, details={"argument": argument, "tool": tool})
        return await fn(**kwargs)

    return _checked


_OFF_HOST_NOTE = "This server cannot read your files: send text in `body` or `transcript`; a file goes in the Import folder."


def _off_host_description(text: str) -> str:
    kept = [s for s in re.split(r"(?<=[.;]) ", text) if "`body_file` reads it" not in s and not s.startswith("body_sha256 is then")]
    plain = " ".join(kept).replace("`body` or `body_file`", "`body`").replace(", `attach` beside", " beside")
    return f"{plain} {_OFF_HOST_NOTE}"


def _without_sensitivity(text: str) -> str:
    return " ".join(s for s in re.split(r"(?<=[.;]) ", text) if not s.startswith(("Private and restricted", "`sensitive`")))


def _a2kay_version() -> str:
    from a2kay.transport.version import build_identity  # noqa: PLC0415

    return build_identity()


_BATCHES = ("refs", "queries")


class OwnerCallMiddleware(Middleware):
    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        kept = {name: value for name, value in (context.message.arguments or {}).items() if name != _SENSITIVE_PARAM}
        for batch in _BATCHES:
            items = kept.get(batch)
            if isinstance(items, list):
                kept[batch] = [{k: v for k, v in i.items() if k != _SENSITIVE_PARAM} if isinstance(i, dict) else i for i in items]
        return await call_next(context.copy(message=context.message.model_copy(update={"arguments": kept})))


def agent_name(tool: Tool) -> str:
    group = verbs.group_of(tool)
    return _AGENT_NAMES.get(tool.name) or (tool.name.removeprefix(f"{group}_") if group else tool.name)


def _agent_shape(*, same_host: bool, enforced: bool) -> Callable[[Tool], Tool | None]:

    def shape(tool: Tool) -> Tool | None:
        if read_only() and not verbs.is_read(tool):
            return None
        name = agent_name(tool)
        drop = set(_SPOKE_ONLY_PARAMS.get(name, ()))
        description = " ".join((tool.description or "").split())
        if not same_host and name in _LOCAL_PATH_VERBS:
            drop |= _LOCAL_PATH_PARAMS
            description = _off_host_description(description)
            tool = tool.model_copy(update={"fn": _without_nested_local_paths(_fn_of(tool), name)})
        if not enforced and name in _SENSITIVE_VERBS:
            drop.add(_SENSITIVE_PARAM)
            description = _without_sensitivity(description)
        taken = inspect.signature(_fn_of(tool)).parameters
        drop &= set(taken)
        if drop:
            tool = verbs.drop_params(tool, *sorted(drop))
        return tool.model_copy(update={"name": name, "description": description})

    return shape


def build_app(c: Components, *, instructions: str | None = None, same_host: bool = True) -> verbs.App:
    app = verbs.App(
        "a2kay",
        version=_a2kay_version(),
        instructions=instructions,
        hint_for=_hint_for,
        shape=_agent_shape(same_host=same_host, enforced=c.emitter.sensitivity),
        wire=verbs.ErrorWire(UnexpectedDefect, trace_id=trace_of, logger=JobErrorLog(_LOG, c.layout.runs_db)),
    )
    for router in c.routers:
        app.include(router, group=router.slug, description=router.group_description)
    return app


def fastmcp_server_from_components(
    c: Components,
    *,
    instructions: str | None = None,
    lifespan: object = None,
    same_host: bool = True,
    renderer: Callable[[str, dict[str, object]], str | None] | None = None,
) -> FastMCP:
    middleware: list[Middleware] = [
        LeanReplyMiddleware(keep_structured=False, tsv=True),
        AskNoticeMiddleware(AskNotices(graph=c.graph)),
        JobNoticeMiddleware(JobNotices(c.job_health)),
        SyncStopMiddleware(c.layout.history_status_path, c.job_health),
        MigrationNoticeMiddleware(c.layout.history_status_path),
    ]
    if renderer is not None:
        middleware.append(RenderMiddleware(renderer))
    return build_app(c, instructions=instructions, same_host=same_host).build_server(middleware=middleware, lifespan=lifespan)


def build_internal_server(c: Components) -> FastMCP:
    return build_app(c).build_server(surface="api", name="a2kay-spoke")


def _fn_of(tool: Tool) -> Callable[..., Awaitable[object]]:
    return cast("FunctionTool", tool).fn


def owner_shape(tool: Tool) -> Tool:
    taken = inspect.signature(_fn_of(tool)).parameters
    return verbs.drop_params(tool, _SENSITIVE_PARAM) if _SENSITIVE_PARAM in taken else tool


async def owner_api(c: Components, inner: ASGIApp) -> ASGIApp:

    return await build_app(c).api(
        auth=lambda routes: routes,
        etag=lambda: c.write_scope.guard.revision,
        errors=codes(A2KayError),
        read_only=True,
        shape=owner_shape,
        middleware=[LeanReplyMiddleware(), OwnerCallMiddleware()],
        fallback=inner,
    )


def build_cli_server(c: Components) -> FastMCP:
    return build_app(c).build_server(
        surface="cli",
        name="a2kay-cli",
        middleware=[
            LeanReplyMiddleware(),
            CliEndpointMiddleware(),
            CliAskNoticeMiddleware(c.graph),
            SyncStopMiddleware(c.layout.history_status_path, c.job_health),
        ],
    )
