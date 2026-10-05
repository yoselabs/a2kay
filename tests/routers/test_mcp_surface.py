"""The lean MCP surface invariant (mcp-surface: "The MCP tool surface is exactly the lean set").

Pins the agent-facing MCP tool set to exactly eight so an accidental re-exposure (or a
dropped demotion) fails CI. Reads a2kay's own verb-marker metadata off each router's
``tools`` tuple; a verb's MCP name is its marker's ``mcp_name``, else its leaf.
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

_EXPECTED_MCP = frozenset({"intro", "find", "read", "create", "update", "delete", "attachment", "feedback"})


def _mcp_name(fn: Callable[..., Any]) -> str:
    marker = getattr(fn, VERB_MARKER_ATTR)
    name: str = marker.mcp_name or fn.__name__
    return name


def _surface_split() -> tuple[set[str], set[str]]:
    """(MCP names of the MCP-visible verbs, leaves of every other verb) across all routers."""
    mcp: set[str] = set()
    off: set[str] = set()
    for router in _ROUTERS:
        for fn in router.tools:
            marker = getattr(fn, VERB_MARKER_ATTR)
            if "mcp" in marker.expose:
                mcp.add(_mcp_name(fn))
            else:
                off.add(fn.__name__)
    return mcp, off


def test_mcp_surface_is_exactly_the_lean_eight() -> None:
    mcp, _ = _surface_split()
    assert mcp == set(_EXPECTED_MCP), f"MCP surface drifted: extra={sorted(mcp - _EXPECTED_MCP)} missing={sorted(_EXPECTED_MCP - mcp)}"


def test_operator_verbs_are_off_mcp() -> None:
    mcp, off = _surface_split()
    for leaf in ("validate_vault", "search", "reconcile", "list_types", "backlinks", "contains", "feedback_list", "locate"):
        assert leaf in off, f"{leaf} should be off the MCP surface"
        assert leaf not in mcp, f"{leaf} must not be MCP-visible"


def test_removed_verbs_do_not_exist() -> None:
    for router in _ROUTERS:
        names = {fn.__name__ for fn in router.tools}
        for removed in ("next_id", "exists", "convert", "upload", "download", "fetch_resource", "move", "write_context_overlay"):
            assert removed not in names, f"{router.__name__}.{removed} must not exist on any surface"
