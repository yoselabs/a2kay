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

_EXPECTED = {
    "ontology": {"list_kinds", "describe", "register", "update", "delete_kind", "validate_kind"},
    "entity": {"read", "exists", "list_", "next_id", "create", "update", "delete", "move", "convert"},
    "graph": {"backlinks", "broken_refs", "contains", "contained_in", "walk", "validate_vault", "proposed_edges"},
    "admin": {"health", "instance_info", "reindex", "reconcile", "audit_log", "profile_get", "profile_set", "export_vault"},
    "meta": {"intro"},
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


def test_admin_verbs_are_cli_only(tmp_path: Path) -> None:
    # a2kit 0.43 has a real operator surface: surfaces=("cli",) mounts a verb on
    # the CLI ONLY — off the MCP (claude.ai agent) surface AND off the HTTP API.
    # Operator verbs must never reach an agent or a remote API caller.
    # `t.expose` is the derived mounted-surfaces tuple over the *remote* surfaces
    # (mcp/api); the CLI is a separate projection that mounts every runtime verb
    # regardless. So surfaces=("cli",) reads as expose==() here — off every remote
    # surface, which IS the CLI-only signal.
    for t in _tools(tmp_path):
        if t.router.slug == "admin":
            # reconcile is deliberately all-surfaces (a2kay-reactive-reconcile): a
            # running server must be reconcilable in-process so out-of-band
            # divergence events reach the in-serve trigger dispatcher. synchronize is
            # likewise agent-callable (a2kay-sync): the one safe composite git action
            # the agent can run on the sync-health hint.
            if t.name.removeprefix("admin_") in ("reconcile", "synchronize"):
                continue
            assert "mcp" not in t.expose, f"{t.name} must not be on the MCP agent surface"
            assert "api" not in t.expose, f"{t.name} must not be on the HTTP API surface"
            assert t.expose == (), f"{t.name} should be CLI-only (no remote surface), got {t.expose}"


def test_reconcile_is_on_the_remote_surface(tmp_path: Path) -> None:
    # a2kay-reactive-reconcile widens reconcile from CLI-only so a running server
    # can reconcile in-process and fire triggers on out-of-band (git-pulled) edits.
    reconcile = next(t for t in _tools(tmp_path) if t.name.removeprefix("admin_") == "reconcile")
    assert "mcp" in reconcile.expose, f"reconcile should be on the MCP surface, got {reconcile.expose}"


def test_data_verbs_are_on_mcp(tmp_path: Path) -> None:
    for t in _tools(tmp_path):
        if t.router.slug in {"ontology", "entity", "graph", "meta"}:
            assert "mcp" in t.expose, f"{t.name} should be on MCP"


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
