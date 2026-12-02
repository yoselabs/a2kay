"""The FastMCP composition path — a2kay on plain ``fastmcp.FastMCP``.

It composes the wired :class:`~a2kay.app.Components` onto a plain
:class:`fastmcp.FastMCP` server.

Why this is small: a2kay's routers take all their dependencies through their
**constructors** (``EntityRouter(ontology=..., graph=..., validation=...)``), so
each router's bound verb method already closes over its stores. There is no DI
container to resolve, no dispatch pipeline to fold — a bound verb method is
directly registerable as a FastMCP tool. Verb identity (canonical name + exposed
surfaces + bound callable) comes from :func:`~a2kay.verb_derivation.derive_descriptors`,
which reads the ``@read/@write/@list_`` marker.
"""

from __future__ import annotations

import functools
import inspect
import json
import logging
import re
from typing import TYPE_CHECKING, Any, cast, override

import mcp_http
from a2effect import UnexpectedDefect, codes
from fastmcp import FastMCP
from fastmcp.exceptions import NotFoundError as ToolNotFoundError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools import FunctionTool, ToolResult
from lean_wire import is_empty
from mcp.types import TextContent, ToolAnnotations
from mcp_arg_errors import ArgumentErrorMiddleware, ArgumentFault, ErrorWire

from a2kay.core.call_context import trace_of, via_cli_endpoint
from a2kay.core.lean_reply import lean, wire_json
from a2kay.core.read_only import read_only
from a2kay.core.typed_errors import A2KayError, InvalidArgumentError, NotFoundError, UnknownArgumentError
from a2kay.services.asks import AskNotices, open_count_line
from a2kay.services.audit.middleware import bridged_session
from a2kay.services.history.migration_notice import take as take_migration_notice
from a2kay.services.history.sync import stop_line
from a2kay.transport.owner_api import OwnerApi
from a2kay.verb_derivation import derive_descriptors
from a2kay.wire.models import SENSITIVE_SHAPE

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    import mcp.types as mt

    from a2kay.app import Components
    from a2kay.services.graph.store import GraphReads
    from a2kay.transport.owner_api import ASGIApp


# Verbs carrying a server-reads-a-local-path param, and the param itself. Off-host
# the param must be ABSENT from the tool schema (mcp-surface: "A local-file attach is
# registered only when the server and the caller share a host") — not
# present-and-rejected, so the model never sees a param whose only effect would be to
# read the *server's* filesystem.
_LOG = logging.getLogger(__name__)

#: The arguments that name a file on the server's own filesystem, left out of the schema off-host.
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
}


#: Whatever a tool body raised, as the agent error wire (envelope v2, mcp-surface): a typed
#: error renders as itself; anything else is logged with its trace id and the caller gets
#: ``internal_error`` carrying only that id. The text is message, hint and details, cut.
_WIRE = ErrorWire(UnexpectedDefect, trace_id=trace_of, logger=_LOG)


#: The arguments each tool of the agent surface takes, by name, set as the surface is composed: an unknown argument
#: is refused naming them, so the agent sees what the tool does take (a2kay-ba8o.51).
_TOOL_ARGUMENTS: dict[str, tuple[str, ...]] = {}
#: What to do instead of an argument a tool lacks but another has: a `fields` on a `read`, which only `find` takes.
_INSTEAD: dict[tuple[str, str], str] = {
    ("read", "fields"): (
        "trim a read with outline=true (outline, no body), section=<id> (one part) or aspect=<name> (a plugin's fields alone); "
        "to change part of a body, update takes `edits`"
    ),
}


def _argument_result(fault: ArgumentFault) -> ToolResult:
    """A call whose arguments do not fit the tool's schema, as the agent error wire.

    FastMCP validates the arguments before the tool body runs, so ``_WIRE.guard`` never
    sees that failure (mcp-surface: every failure carries a catalogue code). An argument the
    tool does not have is ``unknown_argument``, with the reconnect hint: the client's tool
    list is stale. Anything else is ``invalid_argument`` naming the argument at fault.
    """
    details = {"argument": fault.argument, "tool": fault.tool}
    if fault.unknown:
        takes = _TOOL_ARGUMENTS.get(fault.tool)
        message = f"unknown_argument: {fault.message}" + (f"; it takes {', '.join(takes)}" if takes else "")
        instead = _INSTEAD.get((fault.tool, fault.argument))
        hint = (
            f"{instead}. Or, if your client's tool list is stale, reconnect the MCP server (in Claude Code: /mcp)"
            if instead
            else fault.hint
        )
        return _WIRE.result(UnknownArgumentError(message, hint=hint, details=details))
    shape = f"; {SENSITIVE_SHAPE}" if fault.argument.split(".")[0] == _SENSITIVE_PARAM else ""
    return _WIRE.result(
        InvalidArgumentError(f"invalid_argument: {fault.argument} — {fault.reason}{shape}", details={"argument": fault.argument})
    )


#: Where a rendering rides: the result's ``_meta``, never its structured content.
HTML_META_KEY = "a2kay/html"


class RenderMiddleware(Middleware):
    """Add the renderer's HTML to a successful result's ``_meta`` (mcp-surface).

    The structured content and the text stay exactly what they were; a failed call is never
    rendered.
    """

    def __init__(self, renderer: Callable[[str, dict[str, Any]], str | None]) -> None:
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


class UnknownToolMiddleware(Middleware):
    """A call to a tool this server does not have names the ones it does (a2kay-ba8o.54).

    FastMCP's own refusal is ``Unknown tool: 'x'`` and nothing else. An agent whose client lists ``intro`` and
    gets that is talking through a list of another server or a prefixed one; the names here are what it can send.
    """

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        try:
            return await call_next(context)
        except ToolNotFoundError:
            tools = sorted(_TOOL_ARGUMENTS)
            name = context.message.name
            error = NotFoundError(
                f"not_found: this server has no tool {name!r}; it has {', '.join(tools)}",
                hint=(
                    "send the bare tool name, as listed here (find, not a2kay_find or mcp__a2kay__find); if your client "
                    "showed this name, its tool list is another server's or stale: reconnect, or use the connection that answers"
                ),
                details={"tool": name, "tools": tools},
            )
            return _WIRE.result(error)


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


def _session_of(context: MiddlewareContext[Any]) -> str:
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


def _descriptors_for(c: Components, surface: str) -> list[Any]:
    """Every verb across all routers mounted on the given network ``surface``.

    ``surface`` is ``"mcp"`` (the agent-facing eight) or ``"api"`` (the wider
    internal/spoke set — every verb a loopback job's ``ctx`` reaches). Derived by
    :func:`~a2kay.verb_derivation.derive_descriptors` over each router's ``tools``
    tuple; needs no DI container because a2kay verbs declare no injected params
    (all deps are on ``self``).
    """
    return [desc for router in c.routers for desc in derive_descriptors(router) if surface in desc.expose]


def fastmcp_server_from_components(
    c: Components,
    *,
    instructions: str | None = None,
    lifespan: Any = None,
    same_host: bool = True,
    renderer: Callable[[str, dict[str, Any]], str | None] | None = None,
) -> FastMCP:
    """Compose the a2kay MCP server on a plain ``fastmcp.FastMCP``.

    Registers each MCP-exposed router verb as a FastMCP tool under its MCP name
    (``read``, ``find``, ...) with its docstring as the description, its hints as MCP
    annotations, and no output schema (mcp-wire-v2 D18: results still carry structured
    content; the schemas were 57 % of the tool list). Two verbs with one MCP name refuse
    to compose. The bound method already carries the verb's real deps, so the tool body
    IS the router method — one composition root (``build_components``).

    ``instructions`` sets the connect-time server-instructions pitch. ``lifespan``
    is an async
    context-manager factory ``(server) -> AsyncIterator`` that FastMCP enters for
    the serve process — a2kay uses it to run its ``serve_services`` and tear them
    down *before* the store handles close (Invariant D). Both default to ``None``
    so the in-memory test path (register-only, no serve) stays trivial.

    ``same_host`` says whether the caller necessarily shares a filesystem with this
    server — stdio, or an HTTP bind that only its own machine can reach. When false,
    ``attach`` and ``body_file`` are dropped from ``create``/``update``'s advertised schema. It defaults
    true because every non-serve caller (the in-memory test path, the internal spoke)
    is by construction in-process.

    ``renderer`` is the optional HTML hook: its output rides in a result's
    ``_meta["a2kay/html"]``, never in its structured content.
    """
    server = FastMCP(name="a2kay", version=_a2kay_version(), instructions=instructions, lifespan=lifespan)
    seen: dict[str, str] = {}
    for desc in _descriptors_for(c, "mcp"):
        if read_only() and not desc.hints.read_only:
            continue  # A2KAY_READ_ONLY: the write tools are not offered (ADR 0090)
        if desc.mcp_name in seen:
            msg = f"two verbs share the MCP name {desc.mcp_name!r}: {seen[desc.mcp_name]} and {desc.name}"
            raise ValueError(msg)
        seen[desc.mcp_name] = desc.name
        drop = _SPOKE_ONLY_PARAMS.get(desc.mcp_name, frozenset())
        if not same_host and desc.mcp_name in _LOCAL_PATH_VERBS:
            drop |= _LOCAL_PATH_PARAMS
        enforced = c.emitter.sensitivity
        if not enforced and desc.mcp_name in _SENSITIVE_VERBS:
            drop |= {_SENSITIVE_PARAM}
        annotations = ToolAnnotations(
            readOnlyHint=desc.hints.read_only,
            destructiveHint=desc.hints.destructive,
            idempotentHint=desc.hints.idempotent,
            openWorldHint=False,
        )
        fn = desc.fn if same_host or desc.mcp_name not in _LOCAL_PATH_VERBS else _without_nested_local_paths(desc.fn, desc.mcp_name)
        wrapped = _WIRE.guard(fn, drop_params=drop)
        description = _one_line(desc.fn)
        if not same_host and desc.mcp_name in _LOCAL_PATH_VERBS:
            description = _off_host_description(description)
        if not enforced and desc.mcp_name in _SENSITIVE_VERBS:
            description = _without_sensitivity(description)
        tool = FunctionTool.from_function(wrapped, name=desc.mcp_name, description=description, annotations=annotations, output_schema=None)
        shown = tool.model_copy(update={"parameters": _open_nested(_without_null_defaults(tool.parameters))})
        _TOOL_ARGUMENTS[desc.mcp_name] = tuple(shown.parameters.get("properties", {}))
        server.add_tool(shown)
    server.add_middleware(LeanReplyMiddleware(keep_structured=False, tsv=True))
    server.add_middleware(UnknownToolMiddleware())
    server.add_middleware(ArgumentErrorMiddleware(_argument_result))
    server.add_middleware(AskNoticeMiddleware(AskNotices(graph=c.graph)))
    server.add_middleware(SyncStopMiddleware(c.layout.history_status_path))
    server.add_middleware(MigrationNoticeMiddleware(c.layout.history_status_path))
    if renderer is not None:
        # The optional HTML hook (mcp-surface): no renderer, no change to any result.
        server.add_middleware(RenderMiddleware(renderer))
    return server


def _without_nested_local_paths(fn: Callable[..., Any], tool: str) -> Callable[..., Any]:
    """``fn`` refusing an ``attach`` or ``body_file`` inside a batch's ``items``: those are free-form
    objects, so dropping the top-level parameters from the schema does not keep them off-host, and
    silently dropping the file would change the entity without it."""

    @functools.wraps(fn)
    async def _checked(**kwargs: Any) -> Any:
        for i, item in enumerate(kwargs.get("items") or []):
            for name in sorted(_LOCAL_PATH_PARAMS):
                if isinstance(item, dict) and not is_empty(cast("dict[str, Any]", item).get(name)):
                    argument = f"items.{i}.{name}"
                    msg = f"unknown_argument: {argument} is not offered: the server cannot read this caller's files"
                    raise UnknownArgumentError(msg, details={"argument": argument, "tool": tool})
        return await fn(**kwargs)

    return _checked


def _one_line(fn: Callable[..., Any]) -> str:
    """A verb's docstring as its tool description, its line breaks spaces: a docstring wraps at the
    code's line length, and each break cost the tool list an escaped ``\\n`` of its budget."""
    return " ".join((inspect.getdoc(fn) or "").split())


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


def _without_null_defaults(schema: object) -> object:
    """``schema`` without ``"default": null`` (an argument left out is ``None`` already; the note cost the
    tool list 15 bytes per optional argument, 600 of its 12,288, a2kay-6x01.1), without
    ``"additionalProperties": true`` (JSON Schema's own default; 33 bytes on each free-form object) and without
    the ``null`` alternative of an optional argument (an argument left out is ``None`` already, and the
    function still accepts an explicit null; 28 bytes on each of the ~50, a2kay-p9q)."""
    if isinstance(schema, dict):
        members = cast("dict[str, object]", schema)
        alternatives = members.get("anyOf")
        if isinstance(alternatives, list):
            kept = [a for a in cast("list[object]", alternatives) if a != _NULL]
            if len(kept) < len(alternatives):
                rest = {k: v for k, v in members.items() if k != "anyOf"}
                merged = kept[0] if len(kept) == 1 else {"anyOf": kept}
                return _without_null_defaults({**cast("dict[str, object]", merged), **rest} if isinstance(merged, dict) else rest)
        return {k: _without_null_defaults(v) for k, v in members.items() if not _is_implied(k, v)}
    if isinstance(schema, list):
        return [_without_null_defaults(v) for v in cast("list[object]", schema)]
    return schema


def _open_nested(schema: object) -> object:
    """``schema`` with the ``"additionalProperties": false`` of every object inside an argument left out (28 bytes each, on
    ten of them, a2kay-sdz9). The tool's own is kept, and the server still refuses an unknown key: the schema only
    stops saying so, and a stray key is named by that refusal."""

    def strip(node: object) -> object:
        if isinstance(node, dict):
            members = cast("dict[str, object]", node)
            return {k: strip(v) for k, v in members.items() if not (k == "additionalProperties" and v is False)}
        if isinstance(node, list):
            return [strip(v) for v in cast("list[object]", node)]
        return node

    if not isinstance(schema, dict):
        return schema
    members = cast("dict[str, object]", schema)
    return {k: (strip(v) if k in {"properties", "$defs"} else v) for k, v in members.items()}


_NULL: dict[str, str] = {"type": "null"}


def _is_implied(key: str, value: object) -> bool:
    """A schema member that says what its absence says: a ``null`` default, an open object, a ``false`` default
    (a boolean left out is false; 16 bytes on each of the eight, a2kay-sdz9)."""
    return (key == "default" and (value is None or value is False)) or (key == "additionalProperties" and value is True)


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


def build_internal_server(c: Components) -> FastMCP:
    """Compose a2kay's **internal spoke** server on a plain ``fastmcp.FastMCP``.

    Same machinery as :func:`fastmcp_server_from_components`, but registers the
    wider ``api`` surface — every verb a loopback job's ``ctx`` reaches
    (``entity_read``/``…_write_distilled``, ``graph_*``), under their spoke names,
    not just the agent-facing eight. It shares ``c``'s router
    instances and store handles, so a job's writes funnel back through the one
    single-writer core — no second DB open. Served over a Unix socket by
    :mod:`a2kay.transport.endpoint` inside the serve lifespan (sunset).

    No connect-time instructions and no a2kay service-lifespan: this server is
    not agent-facing, and its serve lifecycle is owned by ``serve.py`` (which
    tears it down before the store handles close — Invariant D). The verb params
    bind by their **wire alias** (``type``), same as the MCP surface; the loopback
    ``ctx`` maps its Python ``type_`` onto that alias.
    """
    server = FastMCP(name="a2kay-spoke", version=_a2kay_version())
    for desc in _descriptors_for(c, "api"):
        server.add_tool(FunctionTool.from_function(_WIRE.guard(desc.fn), name=desc.name))
    server.add_middleware(ArgumentErrorMiddleware(_argument_result))
    return server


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


def owner_server(verbs: list[Any]) -> FastMCP:
    """A server of ``verbs`` under their spoke names: built like the agent surface (no output schema, the lean reply, the verb's
    hints as annotations), so a verb answers the owner's browser with the shape it gives an agent. ``sensitive`` is left out of the
    schema. The owner API serves the reads only; a test serves the writes too, to see that none leaves a read stale."""
    server = FastMCP(name="a2kay-owner-api", version=_a2kay_version())
    for desc in verbs:
        hints = desc.hints
        annotations = ToolAnnotations(
            readOnlyHint=hints.read_only, destructiveHint=hints.destructive, idempotentHint=hints.idempotent, openWorldHint=False
        )
        wrapped = _WIRE.guard(desc.fn, drop_params=frozenset({_SENSITIVE_PARAM}))
        server.add_tool(FunctionTool.from_function(wrapped, name=desc.name, annotations=annotations, output_schema=None))
    server.add_middleware(LeanReplyMiddleware())
    server.add_middleware(OwnerCallMiddleware())
    server.add_middleware(ArgumentErrorMiddleware(_argument_result))
    return server


async def owner_api(c: Components, inner: ASGIApp) -> ASGIApp:
    """The owner API (ADR 0078) in front of ``inner``: the verbs whose hints say read-only, projected to HTTP by mcp-http.

    A verb that writes is not registered, so the API refuses it as it does an unknown name. The ``admin`` reads say how the
    running server is (health, jobs, history), which the vault revision does not move, so they answer with no ETag.
    """
    reads = [d for d in _descriptors_for(c, "api") if d.hints.read_only]
    live = [d for d in reads if d.name.startswith("admin_")]
    errors, version, title = codes(A2KayError), _a2kay_version(), "a2kay owner API"
    vault = await mcp_http.mount(
        owner_server([d for d in reads if d not in live]),
        etag=lambda: c.write_scope.guard.revision,
        errors=errors,
        title=title,
        version=version,
    )
    running = await mcp_http.mount(owner_server(live), errors=errors, title=title, version=version)
    return OwnerApi(
        inner,
        vault,
        running,
        spec=await mcp_http.document(owner_server(reads), title=title, version=version),
        live_verbs=[d.name for d in live],
    )


def build_cli_server(c: Components) -> FastMCP:
    """Compose the server's **CLI endpoint** (cli-through-the-server).

    Every verb on every router, CLI-only ones included, under its ``<router>_<verb>`` name:
    while a server owns the vault, ``a2kay <router> <verb>`` calls it here instead of
    opening the vault itself. Each call is by principal ``cli`` (:class:`CliEndpointMiddleware`).
    No output schema, like the agent surface: a result still carries structured content.
    """
    server = FastMCP(name="a2kay-cli", version=_a2kay_version())
    for router in c.routers:
        for desc in derive_descriptors(router):
            server.add_tool(FunctionTool.from_function(_WIRE.guard(desc.fn), name=desc.name, output_schema=None))
    server.add_middleware(LeanReplyMiddleware())
    server.add_middleware(CliEndpointMiddleware())
    server.add_middleware(ArgumentErrorMiddleware(_argument_result))
    server.add_middleware(CliAskNoticeMiddleware(c.graph))
    server.add_middleware(SyncStopMiddleware(c.layout.history_status_path))
    return server
