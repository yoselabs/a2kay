"""a2kay-native verb derivation — one name per surface, derived in one place.

A verb has three names (fastmcp-native-composition, mcp-wire-v2 D2):

- MCP (agents): the leaf alone, or the ``mcp_name`` the verb declares (``find`` for the
  graph router's ``query``);
- CLI (operator): ``a2kay <router> <leaf>``;
- the internal job spoke: ``<router>_<leaf>``, because the job SDK addresses verbs
  across routers.

The marker the ``@read/@write/@list_`` decorators stamp carries the MCP name, the mounted
surfaces and the MCP hints; everything else (``router.slug``, ``router.tools``,
``fn.__name__``) is read directly off the router.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from a2kay.routers._base import READ_HINTS, VERB_MARKER_ATTR, Hints

if TYPE_CHECKING:
    from collections.abc import Callable


@dataclass(frozen=True)
class VerbDescriptor:
    """The verb identity a2kay's FastMCP composition needs.

    ``name`` is the spoke name (``entity_read``), ``mcp_name`` the agent-facing one
    (``read``). a2kay verbs take every dependency via ``self`` (constructor injection),
    so the composition needs no DI resolution.
    """

    name: str
    mcp_name: str
    expose: tuple[str, ...]
    fn: Callable[..., Any]
    hints: Hints = READ_HINTS


def derive_descriptors(router: Any) -> list[VerbDescriptor]:
    """Every verb a2kay declares on ``router.tools``.

    * ``name`` = ``f"{router.slug}_{leaf}"`` — the spoke name, unchanged by any MCP name.
    * ``mcp_name`` = the marker's ``mcp_name``, else the leaf.
    * ``expose`` = the mounted network surfaces minus ``cli``, in ``mcp, api`` order.
    * ``fn`` = the method bound to this router instance (closes over its stores).

    A verb with no marker (not expected) is mounted on ``mcp`` and ``api`` with read hints.
    """
    out: list[VerbDescriptor] = []
    for raw in router.tools:
        marker = getattr(raw, VERB_MARKER_ATTR, None)
        leaf = raw.__name__
        mounted = marker.expose if marker is not None else ("mcp", "api")
        out.append(
            VerbDescriptor(
                name=f"{router.slug}_{leaf}",
                mcp_name=(marker.mcp_name if marker is not None else None) or leaf,
                expose=tuple(s for s in mounted if s != "cli"),
                fn=getattr(router, leaf),
                hints=marker.hints if marker is not None else READ_HINTS,
            )
        )
    return out


def derive_cli_verbs(router: Any) -> list[tuple[str, Callable[..., Any]]]:
    """``(leaf-command-name, bound fn)`` for every verb on ``router.tools``.

    The CLI mounts verbs two-level as ``<slug> <leaf>``; the leaf is the bare method
    name (trailing ``_`` kept, so ``list_`` stays ``list_``). An MCP name never renames
    a CLI command.
    """
    return [(raw.__name__, getattr(router, raw.__name__)) for raw in router.tools]


def derive_cli_aliases(routers: Any) -> dict[str, tuple[str, str]]:
    """``mcp name -> (router slug, leaf)`` for every verb an agent reaches over MCP.

    The CLI takes an agent's MCP spelling as a top-level command (``a2kay find`` is
    ``a2kay graph query``), because ``intro`` writes its routes in that spelling
    (a2kay-6x01.19). A name that is also a router slug stays the router.
    """
    slugs = {r.slug for r in routers}
    out: dict[str, tuple[str, str]] = {}
    for router in routers:
        for desc in derive_descriptors(router):
            if "mcp" in desc.expose and desc.mcp_name not in slugs:
                out.setdefault(desc.mcp_name, (router.slug, desc.fn.__name__))
    return out
