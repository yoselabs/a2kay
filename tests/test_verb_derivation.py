"""a2kay-native verb derivation (sunset-a2kit-dependency Phase 6a).

`mcp.server._descriptors_for` composes the FastMCP server off three fields per
router verb: the canonical `name`, the network `expose` surfaces, and the bound
`fn`. Phase 6a replaces a2kit's `_build_descriptors` with a2kay's own
`derive_descriptors` over the routers' `tools` tuples. These tests pin:

  * the derived surface matches the frozen golden (name → expose) for every verb
    — the durable guarantee that a2kay's own `@read/@write/@list_` markers (Phase 7.1)
    reproduce the exact verb surface;
  * each `fn` is bound to its router instance (closes over its stores).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.verb_derivation import derive_descriptors
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components

# The full derived surface: canonical name → the network surfaces it is exposed on
# (`cli`-only admin/ontology verbs expose nothing). Captured from a2kit's
# `_build_descriptors` before the swap; the durable contract for the native path.
_GOLDEN: dict[str, list[str]] = {
    "admin_audit_log": [],
    "admin_baseline_validation": [],
    "admin_dismiss_evidence_proposal": [],
    "admin_export_vault": [],
    "admin_feedback_list": [],
    "admin_health": [],
    "admin_history_push": [],
    "admin_sync": [],
    "admin_verify_attachments": [],
    "admin_history_status": [],
    "admin_list_evidence_proposals": [],
    "admin_instance_info": [],
    "admin_job_status": [],
    "admin_list_jobs": [],
    "admin_profile_get": [],
    "admin_profile_set": [],
    "admin_reconcile": [],
    "admin_reindex": [],
    "admin_resync_link_names": [],
    "admin_run_job": [],
    "admin_trust_vault": [],
    "admin_untrust_vault": [],
    "entity_create": ["mcp", "api"],
    "entity_delete": ["mcp", "api"],
    "entity_download": ["mcp", "api"],
    "entity_fetch_resource": ["mcp", "api"],
    "entity_move": ["mcp", "api"],
    "entity_read": ["mcp", "api"],
    "entity_update": ["mcp", "api"],
    "entity_write_distilled": ["api"],
    "graph_backlinks": ["api"],
    "graph_broken_refs": ["api"],
    "graph_contained_in": [],
    "graph_contains": [],
    "graph_doctor": [],
    "graph_mention_clusters": [],
    "graph_edges": ["api"],
    "graph_pending": ["api"],
    "graph_query": ["mcp", "api"],
    "graph_validate_vault": ["mcp", "api"],
    "graph_walk": ["api"],
    "meta_feedback": ["mcp", "api"],
    "meta_intro": ["mcp", "api"],
    "meta_suggest_profile": [],
    "meta_write_context_overlay": ["api"],
    "ontology_delete_type": [],
    "ontology_describe": [],
    "ontology_list_types": [],
    "ontology_register": [],
    "ontology_update": [],
    "ontology_validate_type": [],
    "search": ["mcp", "api"],
}


def _components(tmp_path: Path) -> Components:
    return init_and_build("derive-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def test_derivation_matches_the_frozen_golden(tmp_path: Path) -> None:
    c = _components(tmp_path)
    derived = {d.name: list(d.expose) for router in c.routers for d in derive_descriptors(router)}
    assert derived == _GOLDEN


def test_fn_is_bound_to_its_router(tmp_path: Path) -> None:
    c = _components(tmp_path)
    for router in c.routers:
        for d in derive_descriptors(router):
            # A bound method, which is the point: `fn` closes over this router's stores.
            assert getattr(d.fn, "__self__", None) is router
