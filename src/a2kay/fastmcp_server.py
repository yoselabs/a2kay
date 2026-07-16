"""The FastMCP composition path — a2kay on plain ``fastmcp.FastMCP``, no App.

This is the strangler seam for ``sunset-a2kit-dependency`` (Phase 3). It composes
the SAME wired :class:`~a2kay.app.Components` as :func:`a2kay.app.app_from_components`,
but onto a plain :class:`fastmcp.FastMCP` server instead of an ``a2kit.App``.

Why this is small: a2kay's routers take all their dependencies through their
**constructors** (``EntityRouter(ontology=..., graph=..., validation=...)``), so
each router's bound verb method already closes over its stores. There is no
a2kit DI container to resolve, no dispatch pipeline to fold — a bound verb method
is directly registerable as a FastMCP tool. Verb identity (canonical name +
exposed surfaces + bound callable) comes from a2kay's own
:func:`~a2kay.verb_derivation.derive_descriptors` (Phase 6a), no a2kit descriptor
machinery; the ``@a2kit.*`` decorators it still reads become an a2kay-owned marker
in Phase 7.

Phase 3.1 registers the tools; Phase 3.2 layers the result-wire + policy
middleware (error envelope, format routing, list-view, contamination guard).
"""

from __future__ import annotations

import functools
import inspect
from typing import TYPE_CHECKING, Any

from a2effect import AppError
from fastmcp import FastMCP
from fastmcp.tools import FunctionTool, ToolResult

from a2kay.verb_derivation import derive_descriptors

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.app import Components


def _error_wrap(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Render a raised :class:`AppError` as the frozen agent error wire (Invariant B).

    Mirrors the App path's error contract without a2kit's dispatch pipeline: the
    tool body's typed error becomes an ``is_error`` :class:`ToolResult` carrying
    prose in ``content`` (for the LLM) AND ``{"error": <envelope>}`` in
    ``structured_content`` (the machine-readable envelope skill self-correction
    reads). The envelope is the SAME ``AppError.to_envelope_dict()`` the App path
    serialized, so the frozen shape is preserved byte-for-byte. Non-``AppError``
    exceptions propagate unchanged (FastMCP renders them as masked ToolErrors).

    ``__signature__`` is copied from the wrapped verb so FastMCP's schema
    introspection still sees the real wire params (incl. the ``type``/``id``
    pydantic-``Field`` aliases); the wrapper itself takes ``**kwargs``.
    """

    @functools.wraps(fn)
    async def _wrapped(**kwargs: Any) -> Any:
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
    # keeps the type checker happy without a suppression (mirrors a2kit's own wrap).
    setattr(_wrapped, "__signature__", inspect.signature(fn))  # noqa: B010
    return _wrapped


def _descriptors_for(c: Components, surface: str) -> list[Any]:
    """Every verb across all routers mounted on the given network ``surface``.

    ``surface`` is ``"mcp"`` (the agent-facing twelve) or ``"api"`` (the wider
    internal/spoke set — every verb a loopback job's ``ctx`` reaches). Derived by
    a2kay's own :func:`~a2kay.verb_derivation.derive_descriptors` (Phase 6a) — no
    a2kit descriptor machinery — over each router's ``tools`` tuple; needs no DI
    container because a2kay verbs declare no injected params (all deps are on
    ``self``).
    """
    return [desc for router in c.routers for desc in derive_descriptors(router) if surface in desc.expose]


def fastmcp_server_from_components(
    c: Components,
    *,
    instructions: str | None = None,
    lifespan: Any = None,
) -> FastMCP:
    """Compose the a2kay MCP server on a plain ``fastmcp.FastMCP`` (no ``a2kit.App``).

    Registers each MCP-exposed router verb as a FastMCP tool under its canonical
    name (``entity_read``, ``search``, ...). The bound method already carries the
    verb's real deps, so the tool body IS the router method — identical behavior
    to the App path, one composition root (``build_components``).

    ``instructions`` sets the connect-time server-instructions pitch (the App path
    threads the same string through a2kit config). ``lifespan`` is an async
    context-manager factory ``(server) -> AsyncIterator`` that FastMCP enters for
    the serve process — a2kay uses it to run its ``serve_services`` and tear them
    down *before* the DuckDB handles close (Invariant D). Both default to ``None``
    so the in-memory test path (register-only, no serve) stays trivial.
    """
    server = FastMCP(name="a2kay", version=_a2kay_version(), instructions=instructions, lifespan=lifespan)
    for desc in _descriptors_for(c, "mcp"):
        server.add_tool(FunctionTool.from_function(_error_wrap(desc.fn), name=desc.name))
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
    from a2kay.serve_version import build_identity  # noqa: PLC0415

    return build_identity()


def build_internal_server(c: Components) -> FastMCP:
    """Compose a2kay's **internal spoke** server on a plain ``fastmcp.FastMCP``.

    Same machinery as :func:`fastmcp_server_from_components`, but registers the
    wider ``api`` surface — every verb a loopback job's ``ctx`` reaches
    (``entity_read``/``…_write_distilled``, ``meta_write_context_overlay``,
    ``graph_*``), not just the agent-facing twelve. It shares ``c``'s router
    instances and store handles, so a job's writes funnel back through the one
    single-writer core — no second DB open. Served over a Unix socket by
    :mod:`a2kay.net_transport` inside the serve lifespan (sunset).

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
