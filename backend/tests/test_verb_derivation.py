"""a2kay-native verb derivation (fastmcp-native-composition, mcp-wire-v2 D2).

`mcp.server._descriptors_for` composes the FastMCP servers off each router verb: its spoke
`name` (`<router>_<leaf>`), its MCP name (`mcp_name`, else the leaf), the network `expose`
surfaces, its MCP hints, and the bound `fn`. These tests pin:

  * the derived surface matches the frozen golden (spoke name → (MCP name, expose)) for
    every verb — the durable guarantee that the `@read/@write/@list_` markers reproduce
    the exact verb surface;
  * each `fn` is bound to its router instance (closes over its stores);
  * the CLI names a verb by its leaf, whatever its MCP name.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.routers import _base as verb
from a2kay.verb_derivation import derive_cli_verbs, derive_descriptors
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components

# The full derived surface: spoke name → the network surfaces it is exposed on
# (`cli`-only admin/ontology verbs expose nothing).
_GOLDEN: dict[str, list[str]] = {
    "admin_audit_log": [],
    "graph_activity": ["api"],
    "graph_kind_links": ["api"],
    "graph_overview": ["api"],
    "admin_baseline_validation": [],
    "admin_export_vault": [],
    "admin_feedback_list": [],
    "admin_health": ["api"],
    "admin_check_duplicates": [],
    "admin_history_push": [],
    "admin_sync": [],
    "admin_verify_attachments": [],
    "admin_history_status": ["api"],
    "admin_instance_info": ["api"],
    "admin_job_status": ["api"],
    "admin_list_jobs": ["api"],
    "admin_locate": [],
    "admin_profile_get": [],
    "admin_profile_set": [],
    "admin_reconcile": [],
    "admin_reindex": [],
    "admin_resync_link_names": [],
    "admin_run_job": [],
    "admin_trust_vault": [],
    "admin_untrust_vault": [],
    "entity_attachment": ["mcp", "api"],
    "entity_create": ["mcp", "api"],
    "entity_delete": ["mcp", "api"],
    "entity_read": ["mcp", "api"],
    "entity_review": ["api"],
    "entity_split": ["api"],
    "entity_update": ["mcp", "api"],
    "entity_write_distilled": ["api"],
    "entity_write_projection": ["api"],
    "graph_backlinks": ["api"],
    "graph_broken_refs": ["api"],
    "graph_contained_in": ["api"],
    "graph_contains": ["api"],
    "graph_doctor": ["api"],
    "graph_mention_clusters": [],
    "graph_edges": ["api"],
    "graph_pending": ["api"],
    "graph_recent": ["api"],
    "graph_query": ["mcp", "api"],
    "graph_validate_vault": ["api"],
    "graph_walk": ["api"],
    "meta_feedback": ["mcp", "api"],
    "meta_intro": ["mcp", "api"],
    "meta_suggest_profile": [],
    "ontology_constitution_set": [],
    "ontology_delete_type": [],
    "ontology_describe": [],
    "ontology_list_types": ["api"],
    "ontology_register": [],
    "ontology_ui": ["api"],
    "ontology_update": [],
    "ontology_validate_type": [],
    "search_search": ["api"],
}

#: The MCP names that differ from the leaf.
_MCP_NAMES = {"graph_query": "find"}


def _components(tmp_path: Path) -> Components:
    return init_and_build("derive-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def test_derivation_matches_the_frozen_golden(tmp_path: Path) -> None:
    c = _components(tmp_path)
    derived = {d.name: list(d.expose) for router in c.routers for d in derive_descriptors(router)}
    assert derived == _GOLDEN


def test_every_verb_a_router_declares_is_mounted(tmp_path: Path) -> None:
    """A method marked as a verb but missing from ``router.tools`` answers 404 'not a verb' (the dashboard's graph_activity did)."""
    c = _components(tmp_path)
    for router in c.routers:
        declared = {name for name in dir(type(router)) if hasattr(getattr(type(router), name, None), verb.VERB_MARKER_ATTR)}
        mounted = {leaf for leaf, _fn in derive_cli_verbs(router)}
        assert declared == mounted, router.slug


def test_fn_is_bound_to_its_router(tmp_path: Path) -> None:
    c = _components(tmp_path)
    for router in c.routers:
        for d in derive_descriptors(router):
            # A bound method, which is the point: `fn` closes over this router's stores.
            assert getattr(d.fn, "__self__", None) is router


def test_mcp_name_is_the_leaf_unless_the_verb_declares_one(tmp_path: Path) -> None:
    c = _components(tmp_path)
    for router in c.routers:
        for d in derive_descriptors(router):
            leaf = d.name.removeprefix(f"{router.slug}_")
            assert d.mcp_name == _MCP_NAMES.get(d.name, leaf), d.name


def test_the_cli_names_a_verb_by_its_leaf(tmp_path: Path) -> None:
    c = _components(tmp_path)
    leaves = {leaf for leaf, _fn in derive_cli_verbs(c.graph_router)}
    assert "query" in leaves
    assert "find" not in leaves


def test_a_write_carries_its_hints(tmp_path: Path) -> None:
    c = _components(tmp_path)
    by_name = {d.name: d for router in c.routers for d in derive_descriptors(router)}
    assert by_name["entity_create"].hints == verb.ADDS
    assert by_name["entity_delete"].hints == verb.CHANGES
    assert by_name["entity_read"].hints == verb.READ_HINTS
