"""The MCP surface freeze (mcp-surface capability, lean-mcp-surface).

The agent-facing MCP surface is exactly twelve tools. This test enumerates every
router's MCP-visible verb (``"mcp" in descriptor.expose``) via a2kay's own
``verb_derivation`` over ``build_components`` and asserts the set equals the frozen
twelve, so an accidental re-exposure fails CI. ``download`` rejoins the surface
(entity-attachments) and ``fetch_resource`` is added (surface-hardening): both are
node-/uri-scoped and vault-boundary-checked, so they are safe on the agent surface;
``meta_feedback`` is the 12th (feedback-loop) — an in-band friction write.
It also asserts the folded/demoted operator verbs are off MCP and that the removed
verbs ``exists``/``next_id``/``convert``/``sync`` no longer exist on any surface.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.verb_derivation import VerbDescriptor, derive_descriptors
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

# The frozen surface (design "Surface invariant"). Canonical verb names: router
# verbs carry a ``<slug>_`` prefix; ``search`` pins a bare name via
# ``canonical_name_override``.
_FROZEN_MCP_TOOLS = {
    "entity_create",
    "entity_update",
    "entity_delete",
    "entity_move",
    "entity_read",
    "search",
    "graph_query",
    "graph_validate_vault",
    "meta_intro",
    "meta_feedback",
    "entity_download",
    "entity_fetch_resource",
}

# The human-facing verb leaves the frozen set maps to (create/update/.../download/fetch_resource).
_FROZEN_LEAVES = {
    "create",
    "update",
    "delete",
    "move",
    "read",
    "search",
    "query",
    "validate_vault",
    "intro",
    "feedback",
    "download",
    "fetch_resource",
}


def _tools(tmp_path: Path) -> list[tuple[str, VerbDescriptor]]:
    """Every verb as ``(router-slug, VerbDescriptor)`` — a2kay's own registry."""
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    return [(router.slug, d) for router in c.routers for d in derive_descriptors(router)]


def test_mcp_surface_is_exactly_the_lean_twelve(tmp_path: Path) -> None:
    mcp_visible = {d.name for _slug, d in _tools(tmp_path) if "mcp" in d.expose}
    assert mcp_visible == _FROZEN_MCP_TOOLS, f"MCP surface drift: {mcp_visible ^ _FROZEN_MCP_TOOLS}"


def test_mcp_surface_maps_to_exactly_the_twelve_leaves(tmp_path: Path) -> None:
    # Strip the slug prefix (search/sync are already bare) to compare leaves.
    leaves = set()
    for slug, d in _tools(tmp_path):
        if "mcp" not in d.expose:
            continue
        leaves.add(d.name.removeprefix(f"{slug}_"))
    assert leaves == _FROZEN_LEAVES, f"leaf drift: {leaves ^ _FROZEN_LEAVES}"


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
    "meta_suggest_profile",
    "meta_write_context_overlay",
    "ontology_list_types",
    "ontology_describe",
    "ontology_register",
    "ontology_update",
    "ontology_delete_type",
    "ontology_validate_type",
    "admin_reconcile",
}

# The subset that in-process loopback jobs (ADR-0029) invoke over the internal UDS
# spoke. These stay UNLISTED (callable, hidden) on the ``api`` surface so the job
# transport keeps working; they are STILL absent from the agent MCP surface. Every
# other demoted verb is fully CLI-only (off both remote surfaces).
_SPOKE_CALLABLE = {
    "entity_write_distilled",
    "graph_backlinks",
    "graph_broken_refs",
    "graph_walk",
    "graph_pending",
    "graph_edges",
    "meta_write_context_overlay",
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
    # The loopback job transport is the internal HTTP/spoke surface (``api``): these
    # verbs must remain callable there (UNLISTED), while never re-entering MCP.
    by_name = {d.name: d for _slug, d in _tools(tmp_path)}
    for name in _SPOKE_CALLABLE:
        tool = by_name[name]
        assert "api" in tool.expose, f"{name} must stay callable on the internal spoke (api), got {tool.expose}"
        assert "mcp" not in tool.expose, f"{name} must stay off the MCP surface"


def test_removed_verbs_are_gone(tmp_path: Path) -> None:
    names = {d.name for _slug, d in _tools(tmp_path)}
    assert not any(n.endswith("exists") for n in names), "exists must be removed from every surface"
    assert not any(n.endswith("next_id") for n in names), "next_id must be removed from every surface"
    assert not any(n.endswith("convert") for n in names), "convert must be removed from every surface"
    # `upload` is superseded by create(file=) + projection (ADR 0033) — gone everywhere.
    assert not any(n.endswith("upload") for n in names), "upload must be removed from every surface"
    # History is the server's own (server-owned-history D13): no sync verb, no hook installer.
    assert not any(n in {"sync", "admin_synchronize"} or n.endswith("synchronize") for n in names), "sync must be on no surface"
    assert not any(n.endswith("install_precommit_hook") for n in names), "the pre-commit hook verb is gone"
