"""The FastMCP composition path — a2kay on plain ``fastmcp.FastMCP``, no App.

This is the strangler seam for ``sunset-a2kit-dependency`` (Phase 3). It composes
the SAME wired :class:`~a2kay.app.Components` as :func:`a2kay.app.app_from_components`,
but onto a plain :class:`fastmcp.FastMCP` server instead of an ``a2kit.App``.

Why this is small: a2kay's routers take all their dependencies through their
**constructors** (``EntityRouter(ontology=..., graph=..., validation=...)``), so
each ``router.bound_tools()`` method already closes over its stores. There is no
a2kit DI container to resolve, no dispatch pipeline to fold — a bound verb method
is directly registerable as a FastMCP tool. We reuse a2kit's *derivation* only
(``_build_descriptors`` gives each verb's canonical name, exposed surfaces,
return type, and static encoding plan); the decorators + descriptor machinery die
with the App in Phase 7.

Phase 3.1 registers the tools; Phase 3.2 layers the result-wire + policy
middleware (error envelope, format routing, list-view, contamination guard).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

# a2kit is still a dependency until Phase 7 — we lean on its *derivation* helpers
# (name/surface/return-type), never its App/DI/dispatch runtime.
from a2kit.tool import _build_descriptors
from fastmcp import FastMCP
from fastmcp.tools import FunctionTool

if TYPE_CHECKING:
    from a2kay.app import Components


def _mcp_descriptors(c: Components) -> list[Any]:
    """Every verb across all routers that is mounted on the ``mcp`` surface.

    Derived App-free: ``_build_descriptors(router, None)`` needs no DI container
    because a2kay verbs declare no injected params (all deps are on ``self``).
    """
    return [desc for router in c.routers for desc in _build_descriptors(router, None) if "mcp" in desc.expose]


def fastmcp_server_from_components(c: Components) -> FastMCP:
    """Compose the a2kay MCP server on a plain ``fastmcp.FastMCP`` (no ``a2kit.App``).

    Registers each MCP-exposed router verb as a FastMCP tool under its canonical
    name (``entity_read``, ``search``, ...). The bound method already carries the
    verb's real deps, so the tool body IS the router method — identical behavior
    to the App path, one composition root (``build_components``).
    """
    server = FastMCP(name="a2kay")
    for desc in _mcp_descriptors(c):
        server.add_tool(FunctionTool.from_function(desc.fn, name=desc.name))
    return server
