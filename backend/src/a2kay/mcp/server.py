"""The a2kay MCP server: the shelf's `verbs.App` over the wired routers, plus a2kay's own middleware.

A verb is declared once on its router (`routers/_base.py`: `verbs.read` / `verbs.write`). This module builds one `verbs.App`
over a composition's routers and reads every server from it: the agent surface (`fastmcp_server_from_components`), the
job spoke and the CLI endpoint (the same verbs under their registry names, `<router>_<verb>`), and the owner API (HTTP).
What stays here is a2kay's own: the agent's tool names and shapes (off-host, sensitivity, read-only), and the middleware that
adds its notices, its lean reply and its HTML.
"""

from __future__ import annotations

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
from a2kay.services.asks import AskNotices, open_count_line
from a2kay.services.audit.middleware import bridged_session
from a2kay.services.history.migration_notice import take as take_migration_notice
from a2kay.services.history.sync import stop_line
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

#: The arguments that name a file on the server's own filesystem, left out of the schema off-host: the param must be ABSENT
#: from the tool schema (mcp-surface: "A local-file attach is registered only when the server and the caller share a host"),
#: not present-and-rejected, so the model never sees a param whose only effect would be to read the *server's* filesystem.
_LOCAL_PATH_PARAMS = frozenset({"attach", "body_file"})
_LOCAL_PATH_VERBS = frozenset({"create", "update"})
#: The tools that take the opt-in to private and restricted content, and the argument: a vault that does not
#: enforce sensitivity (ADR 0077) leaves it out of their schema and the sentences that explain it out of their text.
_SENSITIVE_VERBS = frozenset({"find", "read"})
_SENSITIVE_PARAM = "sensitive"
#: Parameters only a job or the operator may send, never shown to an agent: a job reads an
#: attachment bounded by the store cap. An agent does not.
_SPOKE_ONLY_PARAMS: dict[str, frozenset[str]] = {
    "attachment": frozenset({"bound"}),
    "read": frozenset({"full"}),
}
#: The agent's name for a verb whose registry name is not `<router>_<name>`: the graph router's `query` is `find`.
_AGENT_NAMES = {"graph_query": "find"}

#: What to do instead of an argument a tool lacks but another has: a `fields` on a `read`, which only `find` takes.
_INSTEAD: dict[tuple[str, str], str] = {
    ("read", "fields"): (
        "trim a read with outline=true (outline, no body), section=<id> (one part) or aspect=<name> (a plugin's fields alone); "
        "to change part of a body, update takes `edits`; "
        "if your client's tool list is stale, reconnect the MCP server (in Claude Code: /mcp)"
    ),
}


def _hint_for(tool: str, argument: str) -> str | None:
    """a2kay's own words for an argument at fault: what to send instead, and the shape of the `sensitive` opt-in."""
    if (instead := _INSTEAD.get((tool, argument))) is not None:
        return instead
    return SENSITIVE_SHAPE if argument.split(".", maxsplit=1)[0] == _SENSITIVE_PARAM else None


#: Where a rendering rides: the result's ``_meta``, never its structured content.
HTML_META_KEY = "a2kay/html"


class RenderMiddleware(Middleware):
    """Add the renderer's HTML to a successful result's ``_meta`` (mcp-surface).

    The structured content and the text stay exactly what they were; a failed call is never
    rendered.
    """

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
    """Make every call through this server a call by the CLI (cli-through-the-server).

    Mounted only on the CLI endpoint, which only the CLI token opens, so the principal
    follows the endpoint and never a client name.
    """

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        with via_cli_endpoint():
            return await call_next(context)


class LeanReplyMiddleware(Middleware):
    """Leave every empty value out of a successful result (a2kay-wl94.22): an absent key means empty.

    The one place a reply is pruned, for the structured content and for the text a client
    reads (JSON, the same pruned data). Outermost, so the renderer and the ask notice see the
    reply whole; the notice's own block, after the first, is left alone. An error is left as
    the error wire built it.

    ``keep_structured=False`` (the agent surface, a2kay-6cwt.17) sends a successful reply once, as that text: a
    structured copy is the same data again, 4-13% larger, and the CLI endpoint and the owner API read it, an agent
    does not. An error keeps both: its text leaves out ``retryable`` and cuts long details. ``tsv=True`` (the agent
    surface, a2kay-6cwt.9) sends a row list, in a find and in each question of a batch, as one TSV string.
    """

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
    """Append the ask notice, when there is one, to a tool result (asks).

    One text block after the result's own, so a client that reads the first block or
    the structured content is unaffected.
    """

    def __init__(self, notices: AskNotices) -> None:
        self._notices = notices

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        result = await call_next(context)
        line = self._notices.line(_session_of(context))
        if line is not None:
            result.content = [*result.content, TextContent(type="text", text=line)]
        return result


class SyncStopMiddleware(Middleware):
    """Append the sync stop line, while there is one, to every tool result: reads too, as a read leads into a write.

    One text block after the result's own, like the ask notice, so a client that reads the first block is unaffected.
    """

    def __init__(self, status_path: Path) -> None:
        self._status_path = status_path

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        result = await call_next(context)
        line = stop_line(self._status_path)
        if line is not None:
            result.content = [*result.content, TextContent(type="text", text=line)]
        return result


class MigrationNoticeMiddleware(Middleware):
    """Append the notice of an automatic migration to the first tool result an agent gets, then drop it (a2kay-0fw0.5).

    One text block after the result's own. Reading it is what drops it: a restart before then keeps it."""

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
    """Append the open-asks count to a CLI call's result as a text block after its own.

    A CLI call is one call long, so it has no session to remember a count in: every call
    says it while an ask is open, and the CLI prints it on stderr.
    """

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
    """The session a call belongs to: the one ``a2kay bridge`` names, whose proxy opens a fresh
    MCP session per request (a2kay-6x01.6); else the MCP session; one shared key when the
    transport has none."""
    bridged = bridged_session()
    if bridged is not None:
        return bridged
    ctx = context.fastmcp_context
    try:
        return ctx.session_id if ctx is not None else "local"
    except RuntimeError:
        return "local"


def _without_nested_local_paths(fn: Callable[..., Awaitable[object]], tool: str) -> Callable[..., Awaitable[object]]:
    """``fn`` refusing an ``attach`` or ``body_file`` inside a batch's ``items``: those are free-form
    objects, so dropping the top-level parameters from the schema does not keep them off-host, and
    silently dropping the file would change the entity without it."""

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


#: Said once, in place of the sentences that send an agent to arguments an off-host server does not offer.
_OFF_HOST_NOTE = "This server cannot read your files: send text in `body` or `transcript`; a file goes in the Import folder."


def _off_host_description(text: str) -> str:
    """``text`` (a create or update description) without the mention of ``attach`` and ``body_file``, which
    the schema leaves out off-host (:data:`_LOCAL_PATH_PARAMS`), and with the one note on where a file goes."""
    kept = [s for s in re.split(r"(?<=[.;]) ", text) if "`body_file` reads it" not in s and not s.startswith("body_sha256 is then")]
    plain = " ".join(kept).replace("`body` or `body_file`", "`body`").replace(", `attach` beside", " beside")
    return f"{plain} {_OFF_HOST_NOTE}"


def _without_sensitivity(text: str) -> str:
    """``text`` (a find or read description) without the sentences on withheld content and the ``sensitive`` opt-in,
    which a vault that does not enforce sensitivity has no use for."""
    return " ".join(s for s in re.split(r"(?<=[.;]) ", text) if not s.startswith(("Private and restricted", "`sensitive`")))


def _a2kay_version() -> str:
    """a2kay's own version for FastMCP's serverInfo — NOT FastMCP's framework version.

    Without an explicit ``version=`` FastMCP advertises *its own* version, which
    would make the loopback version handshake (:func:`a2kay...check_version`)
    compare a2kay against FastMCP. This is the **orderable build identity**
    (``{version}+{count}.g{sha}``) so an always-on server that outlived a ``git
    pull`` is detectable by an attaching client (owner bridge §5). The spoke's
    major-version check reads only the leading ``{version}``, so it is unaffected.
    Local import to avoid an import-time cycle.
    """
    from a2kay.transport.version import build_identity  # noqa: PLC0415

    return build_identity()


#: What the owner API drops from a call at each place a verb reads it: the ``sensitive`` opt-in (ADR 0077, a2kay-qh19). Only there:
#: a ``where`` filter on a field named ``sensitive`` is the caller's own query and stays.
_BATCHES = ("refs", "queries")


class OwnerCallMiddleware(Middleware):
    """The owner API reads at normal visibility: consent grants ``private`` to any caller with no prompt and the UI never asks
    for it, so the opt-in is dropped from the call, from each of ``refs`` and from each of ``queries``."""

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
    """The name an agent calls the verb by: `read` for `entity_read`, `find` for `graph_query`."""
    group = verbs.group_of(tool)
    return _AGENT_NAMES.get(tool.name) or (tool.name.removeprefix(f"{group}_") if group else tool.name)


def _agent_shape(*, same_host: bool, enforced: bool) -> Callable[[Tool], Tool | None]:
    """The agent surface's own shaping of a verb: its name, the arguments it is not shown, the text that explains them.

    `A2KAY_READ_ONLY` (ADR 0090) leaves a write verb out.
    """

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
    """The one `verbs.App` over `c`'s routers: every verb declared once, every server below read from it.

    ``same_host`` says whether the caller necessarily shares a filesystem with this server (stdio, or an HTTP bind that only its
    own machine can reach); when false, `attach` and `body_file` are dropped from `create` and `update`'s schema. It defaults
    true because every non-serve caller (the in-memory test path, the internal spoke) is by construction in-process.
    """
    app = verbs.App(
        "a2kay",
        version=_a2kay_version(),
        instructions=instructions,
        hint_for=_hint_for,
        shape=_agent_shape(same_host=same_host, enforced=c.emitter.sensitivity),
        wire=verbs.ErrorWire(UnexpectedDefect, trace_id=trace_of, logger=_LOG),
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
    """Compose the a2kay agent server: `verbs.App.build_server` over the routers, with a2kay's middleware.

    ``instructions`` sets the connect-time server-instructions pitch. ``lifespan`` is an async context-manager factory
    ``(server) -> AsyncIterator`` that FastMCP enters for the serve process: a2kay runs its ``serve_services`` there and tears
    them down *before* the store handles close (Invariant D). Both default to ``None`` so the in-memory test path stays trivial.
    ``renderer`` is the optional HTML hook: its output rides in a result's ``_meta["a2kay/html"]``, never in its structured content.
    """
    middleware: list[Middleware] = [
        LeanReplyMiddleware(keep_structured=False, tsv=True),
        AskNoticeMiddleware(AskNotices(graph=c.graph)),
        SyncStopMiddleware(c.layout.history_status_path),
        MigrationNoticeMiddleware(c.layout.history_status_path),
    ]
    if renderer is not None:
        middleware.append(RenderMiddleware(renderer))  # the optional HTML hook (mcp-surface): no renderer, no change to any result
    return build_app(c, instructions=instructions, same_host=same_host).build_server(middleware=middleware, lifespan=lifespan)


def build_internal_server(c: Components) -> FastMCP:
    """a2kay's **internal spoke** server: every verb on the `api` surface under its registry name (``entity_read``, ``graph_*``),
    which is what a loopback job's ``ctx`` reaches. It shares ``c``'s router instances and store handles, so a job's writes funnel
    back through the one single-writer core. No connect-time instructions and no service lifespan: it is not agent-facing."""
    return build_app(c).build_server(surface="api", name="a2kay-spoke")


def _fn_of(tool: Tool) -> Callable[..., Awaitable[object]]:
    """The function a verb's tool runs (every tool the app declares is a function tool)."""
    return cast("FunctionTool", tool).fn


def owner_shape(tool: Tool) -> Tool:
    """A verb as the owner API offers it: without the `sensitive` opt-in, which the owner's normal visibility makes moot."""
    taken = inspect.signature(_fn_of(tool)).parameters
    return verbs.drop_params(tool, _SENSITIVE_PARAM) if _SENSITIVE_PARAM in taken else tool


async def owner_api(c: Components, inner: ASGIApp) -> ASGIApp:
    """The owner API (ADR 0078) in front of ``inner``: the verbs on the `api` surface whose hints say read-only, as HTTP.

    A verb that writes is not offered, so the API refuses it as it does an unknown name. A verb declared `cache=False` (the
    `admin` reads: health, jobs, history) answers with no ETag, as the vault revision does not move for what it says. The
    owner reads at normal visibility, so the `sensitive` opt-in is left out of every verb.
    """

    return await build_app(c).api(
        # No token (ADR 0078): a page from elsewhere is refused by BrowserGuard in front of the whole port.
        auth=lambda routes: routes,
        etag=lambda: c.write_scope.guard.revision,
        errors=codes(A2KayError),
        read_only=True,
        shape=owner_shape,
        middleware=[LeanReplyMiddleware(), OwnerCallMiddleware()],
        fallback=inner,
    )


def build_cli_server(c: Components) -> FastMCP:
    """The server's **CLI endpoint** (cli-through-the-server): every verb on the CLI surface (operator ones included) under its
    registry name. While a server owns the vault, ``a2kay <router> <verb>`` calls it here instead of opening the vault itself.
    Each call is by principal ``cli`` (:class:`CliEndpointMiddleware`)."""
    return build_app(c).build_server(
        surface="cli",
        name="a2kay-cli",
        middleware=[
            LeanReplyMiddleware(),
            CliEndpointMiddleware(),
            CliAskNoticeMiddleware(c.graph),
            SyncStopMiddleware(c.layout.history_status_path),
        ],
    )
