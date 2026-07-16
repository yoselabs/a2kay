"""a2kay-native verb derivation (sunset-a2kit-dependency Phase 6a).

`fastmcp_server._descriptors_for` composes the FastMCP server off three fields per
router verb: the canonical `name`, the network `expose` surfaces, and the bound
`fn`. Phase 6a replaces a2kit's `_build_descriptors` with a2kay's own
`derive_descriptors` over the routers' `tools` tuples. These tests pin:

  * the derived surface matches the frozen golden (name → expose) for all 45 verbs
    — durable, survives a2kit's removal in Phase 7;
  * the derivation is byte-for-byte equivalent to a2kit's `_build_descriptors`
    (name + expose + the *same bound method*) — the migration parity guard,
    retired with a2kit in Phase 7;
  * each `fn` is bound to its router instance (closes over its stores).
"""

from __future__ import annotations

from pathlib import Path

from a2kay.app import Components, build_components
from a2kay.verb_derivation import derive_descriptors

# The full derived surface: canonical name → the network surfaces it is exposed on
# (`cli`-only admin/ontology verbs expose nothing). Captured from a2kit's
# `_build_descriptors` before the swap; the durable contract for the native path.
_GOLDEN: dict[str, list[str]] = {
    "admin_audit_log": [],
    "admin_baseline_validation": [],
    "admin_export_vault": [],
    "admin_health": [],
    "admin_install_precommit_hook": [],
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
    "entity_list_": ["api"],
    "entity_move": ["mcp", "api"],
    "entity_read": ["mcp", "api"],
    "entity_update": ["mcp", "api"],
    "entity_write_distilled": ["api"],
    "graph_backlinks": ["api"],
    "graph_broken_refs": ["api"],
    "graph_contained_in": [],
    "graph_contains": [],
    "graph_pending": ["api"],
    "graph_proposed_edges": [],
    "graph_query": ["mcp", "api"],
    "graph_validate_vault": ["mcp", "api"],
    "graph_walk": ["api"],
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
    "sync": ["mcp", "api"],
}


def _components(tmp_path: Path) -> Components:
    return build_components("derive-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def test_derivation_matches_the_frozen_golden(tmp_path: Path) -> None:
    c = _components(tmp_path)
    derived = {d.name: list(d.expose) for router in c.routers for d in derive_descriptors(router)}
    assert derived == _GOLDEN


def test_derivation_is_equivalent_to_a2kit(tmp_path: Path) -> None:
    """Native derivation reproduces a2kit's `_build_descriptors` exactly.

    Same name, same `expose`, and the SAME bound method object — so repointing
    `_descriptors_for` off a2kit is a behavior-preserving swap. Imports a2kit; this
    is the migration parity guard, deleted with a2kit in Phase 7.
    """
    from a2kit.tool import _build_descriptors  # noqa: PLC0415 — migration-only parity import

    c = _components(tmp_path)
    for router in c.routers:
        a2kit_map = {d.name: (d.expose, d.fn) for d in _build_descriptors(router, None)}
        native_map = {d.name: (d.expose, d.fn) for d in derive_descriptors(router)}
        assert native_map.keys() == a2kit_map.keys(), f"{router.slug}: verb-set drift"
        for name, (expose, fn) in native_map.items():
            a2kit_expose, a2kit_fn = a2kit_map[name]
            assert expose == a2kit_expose, f"{name}: expose {expose} != {a2kit_expose}"
            # Same underlying function, both bound to the same router instance.
            assert fn.__func__ is a2kit_fn.__func__, f"{name}: different callable"
            assert fn.__self__ is router, f"{name}: not bound to its router"


def test_fn_is_bound_to_its_router(tmp_path: Path) -> None:
    c = _components(tmp_path)
    for router in c.routers:
        for d in derive_descriptors(router):
            assert d.fn.__self__ is router  # closes over this router's stores
