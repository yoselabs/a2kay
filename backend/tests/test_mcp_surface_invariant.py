"""The MCP surface's derived shape (mcp-surface, mcp-wire-v2 D1/D2).

That the served surface is exactly the eight tools is pinned by the contract
``tests/contracts/test_mcp_tool_list.py``. This file enumerates every router's verbs via
a2kay's own ``verb_derivation`` over ``build_components`` and asserts what the tool list
cannot show: MCP names are unique, the folded and demoted verbs still exist off MCP, the
spoke keeps what loopback jobs call, and the removed verbs exist on no surface.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests._vault import init_and_build
from tests._verbs import Verb, verbs_of

if TYPE_CHECKING:
    from pathlib import Path


def _tools(tmp_path: Path) -> list[tuple[str, Verb]]:
    """Every verb as ``(router-slug, Verb)`` — a2kay's own registry."""
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    return [(d.group or "", d) for d in verbs_of(c)]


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
    "ontology_ui",
    "ontology_describe",
    "ontology_register",
    "ontology_update",
    "ontology_delete_type",
    "ontology_validate_type",
    "admin_reconcile",
    "admin_locate",
}

# The subset that in-process loopback jobs (ADR-0029) and the owner's web UI (ADR 0078) reach over
# the ``api`` surface. They are STILL absent from the agent MCP surface.
_SPOKE_CALLABLE = {
    "entity_write_distilled",
    "graph_backlinks",
    "graph_broken_refs",
    "graph_walk",
    "graph_pending",
    "graph_edges",
    "graph_validate_vault",
    "search_search",
    "ontology_list_types",
    "ontology_ui",
    "graph_contains",
    "graph_contained_in",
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


def test_no_tool_is_registered_except_through_verbs_read_or_write() -> None:
    """`python -m verbs.lint src`: a raw `.tool(`, `add_tool(`, `from_function(` or `.registry` access skips the four hints."""
    from pathlib import Path  # noqa: PLC0415

    from verbs.lint import scan  # noqa: PLC0415

    assert scan(Path(__file__).resolve().parents[1] / "src") == []
