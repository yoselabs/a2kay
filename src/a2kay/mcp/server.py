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
from typing import TYPE_CHECKING, Any, override

from a2effect import AppError
from fastmcp import FastMCP
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools import FunctionTool, ToolResult
from mcp.types import TextContent

from a2kay.services.asks import AskNotices
from a2kay.verb_derivation import derive_descriptors

if TYPE_CHECKING:
    from collections.abc import Callable

    import mcp.types as mt

    from a2kay.app import Components


# Verbs carrying a server-reads-a-local-path param, and the param itself. Off-host
# the param must be ABSENT from the tool schema (attachment-ingestion §2 / design D2)
# — not present-and-rejected, so the model never sees a param whose only effect would
# be to read the *server's* filesystem.
_LOCAL_PATH_PARAM = "file_path"
_LOCAL_PATH_VERBS = frozenset({"entity_create", "entity_update"})


def _error_wrap(fn: Callable[..., Any], *, drop_params: frozenset[str] = frozenset()) -> Callable[..., Any]:
    """Render a raised :class:`AppError` as the frozen agent error wire (Invariant B).

    The tool body's typed error becomes an ``is_error`` :class:`ToolResult` carrying
    prose in ``content`` (for the LLM) AND ``{"error": <envelope>}`` in
    ``structured_content`` (the machine-readable envelope skill self-correction
    reads). The envelope is the SAME ``AppError.to_envelope_dict()`` the App path
    serialized, so the frozen shape is preserved byte-for-byte. Non-``AppError``
    exceptions propagate unchanged (FastMCP renders them as masked ToolErrors).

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
        except AppError as exc:
            # ToolResult wraps a plain string into a TextContent block — prose for
            # the LLM channel; the envelope rides structured_content for machines.
            return ToolResult(
                content=str(exc),
                structured_content={"error": exc.to_envelope_dict()},
                is_error=True,
            )

    # __signature__ is the PEP 362 introspection target FastMCP consults; setattr
    # keeps the type checker happy without a suppression.
    sig = inspect.signature(fn)
    if drop_params:
        sig = sig.replace(parameters=[p for name, p in sig.parameters.items() if name not in drop_params])
    setattr(_wrapped, "__signature__", sig)  # noqa: B010
    return _wrapped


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

    ``surface`` is ``"mcp"`` (the agent-facing twelve) or ``"api"`` (the wider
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
) -> FastMCP:
    """Compose the a2kay MCP server on a plain ``fastmcp.FastMCP``.

    Registers each MCP-exposed router verb as a FastMCP tool under its canonical
    name (``entity_read``, ``search``, ...). The bound method already carries the
    verb's real deps, so the tool body IS the router method — one composition root
    (``build_components``).

    ``instructions`` sets the connect-time server-instructions pitch. ``lifespan``
    is an async
    context-manager factory ``(server) -> AsyncIterator`` that FastMCP enters for
    the serve process — a2kay uses it to run its ``serve_services`` and tear them
    down *before* the DuckDB handles close (Invariant D). Both default to ``None``
    so the in-memory test path (register-only, no serve) stays trivial.

    ``same_host`` says whether the caller necessarily shares a filesystem with this
    server — stdio, or an HTTP bind that only its own machine can reach. When false,
    ``file_path`` is dropped from ``create``/``update``'s advertised schema (design
    D2). It defaults true because every non-serve caller (the in-memory test path,
    the internal spoke) is by construction in-process.
    """
    server = FastMCP(name="a2kay", version=_a2kay_version(), instructions=instructions, lifespan=lifespan)
    for desc in _descriptors_for(c, "mcp"):
        drop = frozenset() if same_host or desc.name not in _LOCAL_PATH_VERBS else frozenset({_LOCAL_PATH_PARAM})
        server.add_tool(FunctionTool.from_function(_error_wrap(desc.fn, drop_params=drop), name=desc.name))
    server.add_middleware(AskNoticeMiddleware(AskNotices(graph=c.graph)))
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
    (``entity_read``/``…_write_distilled``, ``meta_write_context_overlay``,
    ``graph_*``), not just the agent-facing twelve. It shares ``c``'s router
    instances and store handles, so a job's writes funnel back through the one
    single-writer core — no second DB open. Served over a Unix socket by
    :mod:`a2kay.transport.endpoint` inside the serve lifespan (sunset).

    No connect-time instructions and no a2kay service-lifespan: this server is
    not agent-facing, and its serve lifecycle is owned by ``serve.py`` (which
    tears it down before the store handles close — Invariant D). The verb params
    bind by their **wire alias** (``type``/``id``), same as the MCP surface; the
    loopback ``ctx`` maps its Python ``type_``/``id_`` onto those aliases.
    """
    server = FastMCP(name="a2kay-spoke", version=_a2kay_version())
    for desc in _descriptors_for(c, "api"):
        server.add_tool(FunctionTool.from_function(_error_wrap(desc.fn), name=desc.name))
    return server
