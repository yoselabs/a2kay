"""CLI parity — every router verb is a CLI peer; admin stays CLI-only (ADR 0010).

Re-specced over a2kay's **own** registry (`verb_derivation.derive_descriptors`) for
sunset-a2kit-dependency Phase 6b.1 — no `app.tools()`, no `a2kit.runtime.build`, no
`compose_default_surfaces`. The native CLI mounts every runtime verb across all
routers regardless of `surfaces=` (the CLI is a separate projection); these tests
pin the invariants that survive the a2kit CLI's removal:

  * every expected verb is registered under its canonical name;
  * admin verbs are CLI-only (`expose == ()`) except `sync`;
  * the frozen data verbs stay on the MCP agent surface;
  * canonical names are globally unique (the backstop against an
    entity.update / ontology.update collision silently shadowing on MCP);
  * typed errors carry the a2effect `kind` the CLI maps to an exit code (ADR 0004).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.cli import verb_table, verbs
from a2kay.core.typed_errors import NotFoundError, ValidationFailedError, VersionConflictError
from a2kay.verb_derivation import VerbDescriptor, derive_descriptors
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from verb_cli import FlagSpec

    from a2kay.app import Components

# Every verb still EXISTS after the lean-surface freeze (it demotes, it does not
# delete, except exists/next_id). The CLI mounts every runtime verb regardless of
# surfaces=; per-surface MCP visibility is asserted below via `expose`.
_EXPECTED: dict[str, set[str]] = {
    "ontology": {"list_types", "ui", "describe", "register", "update", "delete_type", "validate_type"},
    "entity": {"read", "create", "update", "delete", "write_distilled", "attachment"},
    "graph": {"query", "backlinks", "broken_refs", "contains", "contained_in", "walk", "validate_vault", "mention_clusters", "pending"},
    "admin": {"health", "instance_info", "reindex", "reconcile", "audit_log", "profile_get", "profile_set", "export_vault"},
    "meta": {"intro", "suggest_profile", "feedback"},
}


def _components(tmp_path: Path) -> Components:
    return init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def _registry(tmp_path: Path) -> list[tuple[str, VerbDescriptor]]:
    """Every CLI-mounted verb as (router-slug, descriptor) — a2kay's own registry."""
    c = _components(tmp_path)
    return [(router.slug, d) for router in c.routers for d in derive_descriptors(router)]


def test_every_expected_verb_is_registered(tmp_path: Path) -> None:
    # Canonical names are slug-qualified (`ontology_describe`); strip the `<slug>_`
    # prefix to compare leaves against the per-router expectation.
    by_router: dict[str, set[str]] = {}
    for slug, d in _registry(tmp_path):
        by_router.setdefault(slug, set()).add(d.name.removeprefix(f"{slug}_"))
    for slug, names in _EXPECTED.items():
        assert names <= by_router.get(slug, set()), f"{slug} missing {names - by_router.get(slug, set())}"


def test_removed_verbs_are_gone(tmp_path: Path) -> None:
    # exists + next_id are the only true deletions (lean-mcp-surface D-2/D-4).
    names = {d.name for _, d in _registry(tmp_path)}
    assert not any(n.endswith("exists") for n in names)
    assert not any(n.endswith("next_id") for n in names)


def test_admin_verbs_are_cli_only(tmp_path: Path) -> None:
    # surfaces=("cli",) mounts a verb on the CLI ONLY — off MCP AND off the API.
    # `expose` is the derived mounted *remote* surfaces (mcp/api); the CLI mounts
    # every runtime verb regardless, so surfaces=("cli",) reads as expose==() here.
    # History is the server's own business (server-owned-history D13): no admin verb,
    # git or otherwise, is agent-callable.
    # The exception: five reads of the instance's own state are on the `api` surface for the owner's
    # web UI (ADR 0078), read-only and never on MCP.
    owner_reads = {"admin_health", "admin_history_status", "admin_instance_info", "admin_list_jobs", "admin_job_status"}
    for slug, d in _registry(tmp_path):
        if slug == "admin":
            want = ("api",) if d.name in owner_reads else ()
            assert d.expose == want, f"{d.name} should expose {want}, got {d.expose}"


def test_reconcile_is_cli_only(tmp_path: Path) -> None:
    # Lean surface: `reconcile` is CLI-only (the fs watcher drives it under serve). The reactive-reconcile spoke calls the method DIRECTLY
    # (not via MCP), so demotion is surface-only and does not break it.
    reconcile = next(d for _, d in _registry(tmp_path) if d.name == "admin_reconcile")
    assert reconcile.expose == (), f"reconcile should be CLI-only, got {reconcile.expose}"


def test_frozen_data_verbs_are_on_mcp(tmp_path: Path) -> None:
    # The frozen MCP data/read verbs stay agent-facing.
    frozen = {
        "entity_read",
        "entity_create",
        "entity_update",
        "entity_delete",
        "entity_attachment",
        "graph_query",
        "meta_intro",
        "meta_feedback",
    }
    on_mcp = {d.name for _, d in _registry(tmp_path) if "mcp" in d.expose}
    assert frozen <= on_mcp, f"frozen data verbs missing from MCP: {frozen - on_mcp}"


def test_canonical_names_are_globally_unique(tmp_path: Path) -> None:
    # The backstop the old `a2kit.runtime.build` ran (_assert_unique_canonical_names):
    # a duplicate canonical name (e.g. two `update`s colliding) would silently shadow
    # on MCP. The native CLI enforces this itself.
    names = [d.name for _, d in _registry(tmp_path)]
    dupes = {n for n in names if names.count(n) > 1}
    assert not dupes, f"canonical-name collision: {dupes}"


def test_typed_errors_carry_a2effect_kind() -> None:
    # Exit-code mapping (ADR 0004) keys off the a2effect `kind` class attr.
    assert NotFoundError.kind == "input"
    assert ValidationFailedError.kind == "input"
    assert VersionConflictError.kind == "policy"


def test_the_cached_verb_table_equals_a_fresh_walk_of_the_routers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The fast path rebuilds a verb's flags from the table, so the table must say what the routers say."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    _, dispatch = verbs._build_parser()
    assert dispatch
    for (slug, leaf), fresh in dispatch.items():
        cached = verb_table.specs_for(slug, leaf)
        assert cached is not None, f"{slug} {leaf} is missing from the table"
        assert [_shape(s) for s in cached] == [_shape(s) for s in fresh], f"{slug} {leaf}"


def _shape(spec: FlagSpec) -> tuple[object, ...]:
    base = "json" if spec.needs_json else spec.base
    return (spec.dest, spec.flag, base, spec.required, spec.default, spec.help)
