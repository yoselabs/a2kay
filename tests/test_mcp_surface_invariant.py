"""The MCP surface freeze (mcp-surface, mcp-wire-v2 D1/D2).

The agent-facing MCP surface is exactly eight prefix-free tools. This test enumerates every
router's MCP-visible verb (``"mcp" in descriptor.expose``) via a2kay's own
``verb_derivation`` over ``build_components`` and asserts the set of MCP names equals the
frozen eight, so an accidental re-exposure fails CI. It also asserts the folded and demoted
verbs are off MCP, that the spoke keeps what loopback jobs call, and that the removed verbs
no longer exist on any surface.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.verb_derivation import VerbDescriptor, derive_descriptors
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

_FROZEN_MCP_TOOLS = {"intro", "find", "read", "create", "update", "delete", "attachment", "feedback"}


def _tools(tmp_path: Path) -> list[tuple[str, VerbDescriptor]]:
    """Every verb as ``(router-slug, VerbDescriptor)`` — a2kay's own registry."""
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    return [(router.slug, d) for router in c.routers for d in derive_descriptors(router)]


def test_mcp_surface_is_exactly_the_lean_eight(tmp_path: Path) -> None:
    mcp_visible = {d.mcp_name for _slug, d in _tools(tmp_path) if "mcp" in d.expose}
    assert mcp_visible == _FROZEN_MCP_TOOLS, f"MCP surface drift: {mcp_visible ^ _FROZEN_MCP_TOOLS}"


def test_mcp_names_are_unique(tmp_path: Path) -> None:
    names = [d.mcp_name for _slug, d in _tools(tmp_path) if "mcp" in d.expose]
    assert len(names) == len(set(names))


def test_one_verb_has_three_names(tmp_path: Path) -> None:
    """fastmcp-native-composition: `read` on MCP, `entity_read` on the spoke; `find` is `graph_query`."""
    by_spoke = {d.name: d for _slug, d in _tools(tmp_path)}
    assert by_spoke["entity_read"].mcp_name == "read"
    assert by_spoke["graph_query"].mcp_name == "find"
    assert by_spoke["search_search"].mcp_name == "search"


# Every demoted operator verb is absent from the agent MCP surface.
_DEMOTED = {
    "entity_write_distilled",
    "graph_backlinks",
    "graph_broken_refs",
    "graph_contains",
    "graph_contained_in",
    "graph_walk",
    "graph_mention_clusters",
    "graph_pending",
    "graph_edges",
    "graph_validate_vault",
    "search_search",
    "meta_suggest_profile",
    "ontology_list_types",
    "ontology_describe",
    "ontology_register",
    "ontology_update",
    "ontology_delete_type",
    "ontology_validate_type",
    "admin_reconcile",
    "admin_locate",
}

# The subset that in-process loopback jobs (ADR-0029) invoke over the internal spoke. These
# stay on the ``api`` surface; they are STILL absent from the agent MCP surface.
_SPOKE_CALLABLE = {
    "entity_write_distilled",
    "graph_backlinks",
    "graph_broken_refs",
    "graph_walk",
    "graph_pending",
    "graph_edges",
    "search_search",
}


def test_operator_verbs_are_off_mcp(tmp_path: Path) -> None:
    by_name = {d.name: d for _slug, d in _tools(tmp_path)}
    for name in _DEMOTED:
        tool = by_name.get(name)
        assert tool is not None, f"{name} should still exist (demoted, not deleted)"
        assert "mcp" not in tool.expose, f"{name} must be off the MCP surface"


def test_fully_cli_only_verbs_are_off_every_remote_surface(tmp_path: Path) -> None:
    by_name = {d.name: d for _slug, d in _tools(tmp_path)}
    for name in _DEMOTED - _SPOKE_CALLABLE:
        tool = by_name[name]
        assert tool.expose == (), f"{name} should be fully CLI-only (no remote surface), got {tool.expose}"


def test_loopback_spoke_verbs_stay_callable_on_api_but_off_mcp(tmp_path: Path) -> None:
    by_name = {d.name: d for _slug, d in _tools(tmp_path)}
    for name in _SPOKE_CALLABLE:
        tool = by_name[name]
        assert "api" in tool.expose, f"{name} must stay callable on the internal spoke (api), got {tool.expose}"
        assert "mcp" not in tool.expose, f"{name} must stay off the MCP surface"


def test_removed_verbs_are_gone(tmp_path: Path) -> None:
    names = {d.name for _slug, d in _tools(tmp_path)}
    for leaf in ("exists", "next_id", "convert", "upload", "download", "fetch_resource", "move", "write_context_overlay"):
        assert not any(n.endswith(f"_{leaf}") for n in names), f"{leaf} must be removed from every surface"
    # History is the server's own (server-owned-history D13): no sync verb on a network surface.
    assert not any(n in {"sync", "admin_synchronize"} or n.endswith("synchronize") for n in names), "sync must be on no surface"
    assert not any(n.endswith("install_precommit_hook") for n in names), "the pre-commit hook verb is gone"
