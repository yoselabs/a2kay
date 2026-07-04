"""CLI parity — every router verb is a CLI peer; admin stays CLI-only (ADR 0010)."""

from __future__ import annotations

from pathlib import Path

import a2kit
from a2kit.runtime import build

from a2kay.app import build_app
from a2kay.core.typed_errors import (
    CardinalityError,
    NotFoundError,
    ValidationError,
    VersionConflictError,
)

# Every verb still EXISTS after the lean-surface freeze (it demotes, it does not
# delete, except exists/next_id). The CLI mounts every runtime verb regardless of
# surfaces=, so this is a whole-registration existence check; per-surface MCP
# visibility is asserted in test_mcp_surface_invariant.py.
_EXPECTED = {
    "ontology": {"list_kinds", "describe", "register", "update", "delete_kind", "validate_kind"},
    "entity": {"read", "list_", "create", "update", "delete", "move", "write_distilled", "convert", "upload", "download"},
    "graph": {"query", "backlinks", "broken_refs", "contains", "contained_in", "walk", "validate_vault", "proposed_edges"},
    "admin": {"health", "instance_info", "reindex", "reconcile", "audit_log", "profile_get", "profile_set", "export_vault"},
    "meta": {"intro", "suggest_profile", "write_context_overlay"},
}


def _tools(tmp_path: Path) -> list:
    app = build_app("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    return list(app.tools())


def test_every_expected_verb_is_registered(tmp_path: Path) -> None:
    # a2kit 0.43 names tools by their slug-qualified canonical name
    # (e.g. `ontology_describe`); strip the `<slug>_` prefix to compare leaves.
    by_router: dict[str, set[str]] = {}
    for t in _tools(tmp_path):
        slug = t.router.slug
        by_router.setdefault(slug, set()).add(t.name.removeprefix(f"{slug}_"))
    for slug, names in _EXPECTED.items():
        assert names <= by_router.get(slug, set()), f"{slug} missing {names - by_router.get(slug, set())}"


def test_removed_verbs_are_gone(tmp_path: Path) -> None:
    # exists + next_id are the only true deletions (lean-mcp-surface D-2/D-4).
    names = {t.name for t in _tools(tmp_path)}
    assert not any(n.endswith("exists") for n in names)
    assert not any(n.endswith("next_id") for n in names)


def test_admin_verbs_are_cli_only(tmp_path: Path) -> None:
    # surfaces=("cli",) mounts a verb on the CLI ONLY — off the MCP agent surface
    # AND off the HTTP API. `t.expose` is the derived mounted-surfaces tuple over
    # the *remote* surfaces (mcp/api); the CLI is a separate projection that mounts
    # every runtime verb regardless, so surfaces=("cli",) reads as expose==() here.
    # sync (the synchronize verb under canonical_name_override="sync") is the one
    # agent-callable admin verb — the single safe composite git action.
    for t in _tools(tmp_path):
        if t.router.slug == "admin":
            if t.name == "sync":
                continue  # the frozen git surface — agent-callable
            assert "mcp" not in t.expose, f"{t.name} must not be on the MCP agent surface"
            assert "api" not in t.expose, f"{t.name} must not be on the HTTP API surface"
            assert t.expose == (), f"{t.name} should be CLI-only (no remote surface), got {t.expose}"


def test_reconcile_is_cli_only(tmp_path: Path) -> None:
    # Lean surface: agents call `sync` (which reconciles internally); `reconcile` is
    # demoted to CLI-only. The reactive-reconcile spoke calls the method DIRECTLY
    # (not via MCP), so demotion is surface-only and does not break it.
    reconcile = next(t for t in _tools(tmp_path) if t.name == "admin_reconcile")
    assert "mcp" not in reconcile.expose, f"reconcile should be CLI-only, got {reconcile.expose}"
    assert reconcile.expose == ()


def test_frozen_data_verbs_are_on_mcp(tmp_path: Path) -> None:
    # The frozen MCP data/read verbs stay agent-facing.
    frozen = {
        "entity_read",
        "entity_create",
        "entity_update",
        "entity_delete",
        "entity_move",
        "graph_query",
        "graph_validate_vault",
        "meta_intro",
    }
    on_mcp = {t.name for t in _tools(tmp_path) if "mcp" in t.expose}
    assert frozen <= on_mcp, f"frozen data verbs missing from MCP: {frozen - on_mcp}"


def test_runtime_builds_against_composed_surfaces(tmp_path: Path) -> None:
    # Guards the surfaces= contract by running the REAL build() validation
    # (compose_default_surfaces -> runtime.build), which app.tools() introspection
    # skips. This is the path that rejects a surfaces= naming an unknown surface
    # AND enforces global canonical-name uniqueness (_assert_unique_canonical_names),
    # the backstop that makes the ontology.update / entity.update collision fail
    # loud instead of silently shadowing on MCP.
    app = build_app("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    build(app, surfaces=a2kit.compose_default_surfaces())  # raises on bad surfaces= or dup canonical names


def test_typed_errors_carry_a2effect_kind() -> None:
    # Exit-code mapping (ADR 0004) keys off the a2effect `kind` class attr.
    assert NotFoundError.kind == "input"
    assert ValidationError.kind == "input"
    assert CardinalityError.kind == "policy"
    assert VersionConflictError.kind == "policy"
