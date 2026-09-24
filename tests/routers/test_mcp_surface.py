"""The lean MCP surface invariant (lean-mcp-surface, mcp-surface capability).

Pins the agent-facing MCP tool set to exactly thirteen so an accidental
re-exposure (or a dropped demotion) fails CI. ``download`` rejoins the surface
(entity-attachments) and ``fetch_resource`` is added (surface-hardening): both are
node-/uri-scoped and vault-boundary-checked, so they are safe on the agent surface;
``feedback`` is the 13th (feedback-loop) — an in-band friction write.
Reads a2kay's own verb-marker surface metadata off each router's ``tools`` tuple.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from a2kay.routers._base import VERB_MARKER_ATTR
from a2kay.routers.admin import AdminRouter
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.routers.meta import MetaRouter
from a2kay.routers.ontology import OntologyRouter
from a2kay.routers.search import SearchRouter

if TYPE_CHECKING:
    from collections.abc import Callable

_ROUTERS = (EntityRouter, GraphRouter, MetaRouter, OntologyRouter, SearchRouter, AdminRouter)


def _tool_name(fn: Callable[..., Any]) -> str:
    """The canonical leaf command name: the marker's override, else the method name."""
    marker = getattr(fn, VERB_MARKER_ATTR)
    name: str = marker.canonical_name_override or fn.__name__
    return name


_EXPECTED_MCP = frozenset(
    {
        "create",
        "update",
        "delete",
        "move",
        "read",
        "search",
        "query",
        "validate_vault",
        "sync",
        "intro",
        "feedback",
        "download",
        "fetch_resource",
    },
)


def _surface_split() -> tuple[set[str], set[str]]:
    """Return (mcp_visible_tool_names, cli_only_tool_names) across all routers."""
    mcp: set[str] = set()
    cli: set[str] = set()
    for router in _ROUTERS:
        for fn in router.tools:
            marker = getattr(fn, VERB_MARKER_ATTR)
            (mcp if "mcp" in marker.expose else cli).add(_tool_name(fn))
    return mcp, cli


def test_mcp_surface_is_exactly_the_lean_thirteen() -> None:
    mcp, _ = _surface_split()
    assert mcp == set(_EXPECTED_MCP), f"MCP surface drifted: extra={sorted(mcp - _EXPECTED_MCP)} missing={sorted(_EXPECTED_MCP - mcp)}"


def test_operator_verbs_are_cli_only() -> None:
    mcp, cli = _surface_split()
    for verb in ("reconcile", "list_types", "backlinks", "contains"):
        assert verb in cli, f"{verb} should be CLI-only"
        assert verb not in mcp, f"{verb} must not be MCP-visible"


def test_removed_verbs_do_not_exist() -> None:
    # `upload` is removed outright (ADR 0033): superseded by create(file=) + projection.
    for router in _ROUTERS:
        names = {_tool_name(fn) for fn in router.tools}
        assert "next_id" not in names
        assert "exists" not in names
        assert "convert" not in names
        assert "upload" not in names
