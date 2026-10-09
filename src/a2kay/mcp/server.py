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
from typing import TYPE_CHECKING, Any, override

from a2effect import AppError, UnexpectedDefect
from fastmcp import FastMCP
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools import FunctionTool, ToolResult
from mcp.types import TextContent, ToolAnnotations
from mcp_arg_errors import ArgumentErrorMiddleware, ArgumentFault

from a2kay.core.call_context import trace_of, via_cli_endpoint
from a2kay.core.typed_errors import InvalidArgumentError, UnknownArgumentError
from a2kay.services.asks import AskNotices
from a2kay.verb_derivation import derive_descriptors

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    import mcp.types as mt

    from a2kay.app import Components


# Verbs carrying a server-reads-a-local-path param, and the param itself. Off-host
# the param must be ABSENT from the tool schema (mcp-surface: "A local-file attach is
# registered only when the server and the caller share a host") — not
# present-and-rejected, so the model never sees a param whose only effect would be to
# read the *server's* filesystem.
_LOG = logging.getLogger(__name__)

_LOCAL_PATH_PARAM = "attach"
_LOCAL_PATH_VERBS = frozenset({"create", "update"})
#: Parameters only a job or the operator may send, never shown to an agent: a job writes
#: an entity's projection state through `update` and reads an attachment bounded by the
#: store cap. An agent does neither.
_SPOKE_ONLY_PARAMS: dict[str, frozenset[str]] = {
    "update": frozenset({"projection"}),
    "attachment": frozenset({"bound"}),
}


def error_result(exc: Exception) -> ToolResult:
    """Any exception a tool body raised, as the agent error wire (envelope v2).

    An ``is_error`` :class:`ToolResult` whose ``content`` is the envelope's ``message``
    and whose ``structured_content`` is ``{"error": <envelope>}`` — the two channels
    cannot disagree. A typed error renders as itself. Anything else is a defect: it is
    logged with its trace id and the caller gets ``internal_error`` carrying only that
    id — never the original exception's text. A typed ``bug`` gets the same trace id, so
    the log line and the envelope point at each other.
    """
    if isinstance(exc, AppError) and exc.kind != "bug":
        envelope = exc.to_envelope_dict()
    else:
        trace_id = trace_of(exc)
        _LOG.error("internal_error trace_id=%s", trace_id, exc_info=exc)
        typed = exc if isinstance(exc, AppError) else UnexpectedDefect(f"internal error; trace_id={trace_id}")
        envelope = typed.to_envelope_dict()
        envelope["details"] = {**envelope["details"], "trace_id": trace_id}
    return ToolResult(content=error_text(envelope), structured_content={"error": envelope}, is_error=True)


#: The most of ``details`` an error's text carries; the envelope keeps them whole.
ERROR_DETAILS_CHARS = 2_000


def error_text(envelope: Mapping[str, Any]) -> str:
    """What an agent reads of an error: the message, the hint, and the details as JSON.

    Claude Code shows the text of a failed call and drops ``structured_content``, so the
    details (who links to an entity a delete refused, the valid values, the current version)
    never reached the agent (a2kay-p0h0.87). Long details are cut here, never in the envelope.
    """
    lines = [str(envelope["message"])]
    if envelope.get("hint"):
        lines.append(f"Hint: {envelope['hint']}")
    if envelope.get("details"):
        details = json.dumps(envelope["details"], ensure_ascii=False, default=str, separators=(",", ":"))
        if len(details) > ERROR_DETAILS_CHARS:
            details = details[:ERROR_DETAILS_CHARS] + "… (cut; the structured error holds all of it)"
        lines.append(f"Details: {details}")
    return "\n".join(lines)


def _error_wrap(fn: Callable[..., Any], *, drop_params: frozenset[str] = frozenset()) -> Callable[..., Any]:
    """Render whatever a tool body raised as the agent error wire (:func:`error_result`).

    No failure reaches the MCP client as FastMCP's masked tool error: a typed error is
    its own envelope, anything else is ``internal_error`` (mcp-surface).

    ``__signature__`` is copied from the wrapped verb so FastMCP's schema
    introspection still sees the real wire params (incl. the ``type``/``id``
    pydantic-``Field`` aliases); the wrapper itself takes ``**kwargs``.

    ``drop_params`` removes names from that advertised signature, which is how a
    param is made *schema-absent* on a given binding. The runtime strip is a
    belt-and-braces pair to the schema omission: FastMCP already validates against
    the advertised schema, but a param that must not be reachable off-host should
    not depend on that validation alone.
    """

    @functools.wraps(fn)
    async def _wrapped(**kwargs: Any) -> Any:
        for name in drop_params:
            kwargs.pop(name, None)
        try:
            return await fn(**kwargs)
        except Exception as exc:  # noqa: BLE001 — the boundary: every failure leaves as an envelope
            return error_result(exc)

    # __signature__ is the PEP 362 introspection target FastMCP consults; setattr
    # keeps the type checker happy without a suppression.
    sig = inspect.signature(fn)
    if drop_params:
        sig = sig.replace(parameters=[p for name, p in sig.parameters.items() if name not in drop_params])
    setattr(_wrapped, "__signature__", sig)  # noqa: B010
    return _wrapped


def _argument_result(fault: ArgumentFault) -> ToolResult:
    """A call whose arguments do not fit the tool's schema, as the agent error wire.

    FastMCP validates the arguments before the tool body runs, so :func:`_error_wrap` never
    sees that failure (mcp-surface: every failure carries a catalogue code). An argument the
    tool does not have is ``unknown_argument``, with the reconnect hint: the client's tool
    list is stale. Anything else is ``invalid_argument`` naming the argument at fault.
    """
    details = {"argument": fault.argument, "tool": fault.tool}
    if fault.unknown:
        return error_result(UnknownArgumentError(f"unknown_argument: {fault.message}", hint=fault.hint, details=details))
    return error_result(InvalidArgumentError(f"invalid_argument: {fault.argument} — {fault.reason}", details={"argument": fault.argument}))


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


def _session_of(context: MiddlewareContext[Any]) -> str:
    """The MCP session a call belongs to; one shared key when the transport has none."""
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
    ``attach`` is dropped from ``create``/``update``'s advertised schema. It defaults
    true because every non-serve caller (the in-memory test path, the internal spoke)
    is by construction in-process.

    ``renderer`` is the optional HTML hook: its output rides in a result's
    ``_meta["a2kay/html"]``, never in its structured content.
    """
    server = FastMCP(name="a2kay", version=_a2kay_version(), instructions=instructions, lifespan=lifespan)
    seen: dict[str, str] = {}
    for desc in _descriptors_for(c, "mcp"):
        if desc.mcp_name in seen:
            msg = f"two verbs share the MCP name {desc.mcp_name!r}: {seen[desc.mcp_name]} and {desc.name}"
            raise ValueError(msg)
        seen[desc.mcp_name] = desc.name
        drop = _SPOKE_ONLY_PARAMS.get(desc.mcp_name, frozenset())
        if not same_host and desc.mcp_name in _LOCAL_PATH_VERBS:
            drop |= {_LOCAL_PATH_PARAM}
        annotations = ToolAnnotations(
            readOnlyHint=desc.hints.read_only,
            destructiveHint=desc.hints.destructive,
            idempotentHint=desc.hints.idempotent,
            openWorldHint=False,
        )
        wrapped = _error_wrap(desc.fn, drop_params=drop)
        server.add_tool(FunctionTool.from_function(wrapped, name=desc.mcp_name, annotations=annotations, output_schema=None))
    server.add_middleware(ArgumentErrorMiddleware(_argument_result))
    server.add_middleware(AskNoticeMiddleware(AskNotices(graph=c.graph)))
    if renderer is not None:
        # The optional HTML hook (mcp-surface): no renderer, no change to any result.
        server.add_middleware(RenderMiddleware(renderer))
    return server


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
        server.add_tool(FunctionTool.from_function(_error_wrap(desc.fn), name=desc.name))
    server.add_middleware(ArgumentErrorMiddleware(_argument_result))
    return server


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
            server.add_tool(FunctionTool.from_function(_error_wrap(desc.fn), name=desc.name, output_schema=None))
    server.add_middleware(CliEndpointMiddleware())
    server.add_middleware(ArgumentErrorMiddleware(_argument_result))
    return server
