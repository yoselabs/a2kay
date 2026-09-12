"""AdminRouter.synchronize — the one deliberate sync verb (a2kay-sync).

Against a REAL git repo + bare remote, with the vault wired through AdminRouter.
"""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.app import build_components
from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import GitError, SyncValidationError
from a2kay.routers.admin import AdminRouter
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService
from a2kay.verb_derivation import derive_descriptors
from tests._helpers import run

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.git


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _setup(tmp_path: Path) -> tuple[AdminRouter, EntityRouter, VaultLayout, Path]:
    vault = tmp_path / "vault"
    layout = VaultLayout.resolve("kay-test", vault, tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    layout.ensure_git_files()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph, baseline_path=layout.dot_a2kay / "validation-baseline.yml")
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    admin = AdminRouter(layout=layout, ontology=ontology, graph=graph, validation=validation)
    # Make the vault a git repo wired to a bare remote.
    origin = tmp_path / "origin.git"
    origin.mkdir()
    _git(origin, "init", "-q", "--bare", "-b", "main")
    _git(vault, "init", "-q", "-b", "main")
    _git(vault, "config", "user.email", "t@e.com")
    _git(vault, "config", "user.name", "T")
    _git(vault, "add", "-A")
    _git(vault, "commit", "-qm", "seed")
    _git(vault, "remote", "add", "origin", str(origin))
    _git(vault, "push", "-q", "-u", "origin", "main")
    return admin, entity, layout, origin


def test_full_synchronize_commits_pulls_pushes(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MODE", "full")
    admin, entity, _layout, origin = _setup(tmp_path)
    run(entity.create(type_="note", id_="orient", slug="orient", frontmatter={"title": "Orient"}))
    out = run(admin.synchronize(message="add orient note"))
    assert out.committed is True
    assert out.pushed is True
    assert out.reconciled is True
    assert "add orient note" in _git(origin, "log", "--oneline")


def test_off_mode_is_a_noop(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MODE", "off")
    admin, entity, _layout, _origin = _setup(tmp_path)
    run(entity.create(type_="note", id_="x", slug="x", frontmatter={"title": "X"}))
    out = run(admin.synchronize())
    assert out.disabled is True
    assert out.committed is False


def test_dry_run_reports_plan_and_mutates_nothing(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MODE", "full")
    admin, entity, layout, origin = _setup(tmp_path)
    run(entity.create(type_="note", id_="plan", slug="plan", frontmatter={"title": "Plan"}))
    head_before = _git(layout.vault_root, "rev-parse", "HEAD")
    origin_before = _git(origin, "rev-parse", "HEAD")
    out = run(admin.synchronize(dry_run=True))
    assert out.dry_run is True
    assert out.committed is False
    assert any(n.type == "note" and n.id == "plan" for n in out.would_commit)
    assert _git(layout.vault_root, "rev-parse", "HEAD") == head_before  # no commit
    assert _git(origin, "rev-parse", "HEAD") == origin_before  # remote untouched


def test_synchronize_not_a_repo_raises(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MODE", "full")
    # A vault that was never git-init'd.
    layout = VaultLayout.resolve("kay-test", tmp_path / "v2", tmp_path / "c2")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    admin = AdminRouter(layout=layout, ontology=ontology, graph=graph)
    try:
        run(admin.synchronize())
        msg = "expected GitError"
        raise AssertionError(msg)
    except GitError:
        pass


def test_synchronize_is_on_the_mcp_surface_as_sync(tmp_path: Path) -> None:
    # lean-mcp-surface D-3: the synchronize verb is exposed on MCP under the
    # canonical name `sync` (canonical_name_override), mirroring how search does it.
    c = build_components("kay-test", tmp_path / "vault", tmp_path / "config")
    tools = {d.name: d for d in derive_descriptors(c.admin_router)}
    assert "sync" in tools, "the git composite must be MCP-visible as `sync`"
    assert "admin_synchronize" not in tools, "the slug-prefixed name must not also be registered"
    assert "mcp" in tools["sync"].expose


def _break_frontmatter(vault: Path, rel: str) -> None:
    """Out-of-band edit that corrupts a node's YAML frontmatter (frontmatter_parse block)."""
    (vault / rel).parent.mkdir(parents=True, exist_ok=True)
    (vault / rel).write_text("---\nkind: note\ntitle: [broken\n", encoding="utf-8")  # unclosed fence


def test_synchronize_blocks_on_out_of_band_new_violation(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MODE", "full")
    admin, _entity, layout, origin = _setup(tmp_path)
    _break_frontmatter(layout.vault_root, "Notes/rotten.md")
    head_before = _git(layout.vault_root, "rev-parse", "HEAD")
    origin_before = _git(origin, "rev-parse", "HEAD")

    try:
        run(admin.synchronize())
        msg = "expected SyncValidationError"
        raise AssertionError(msg)
    except SyncValidationError as exc:
        pairs = {(v["path"], v["check"]) for v in exc.details["violations"]}
        assert ("Notes/rotten.md", "frontmatter_parse") in pairs

    # Nothing committed or pushed; the working tree is left dirty.
    assert _git(layout.vault_root, "rev-parse", "HEAD") == head_before
    assert _git(origin, "rev-parse", "HEAD") == origin_before
    assert sync_status_dirty(layout.vault_root)


def sync_status_dirty(vault: Path) -> bool:
    return bool(_git(vault, "status", "--porcelain").strip())


def test_baseline_validation_grandfathers_and_unblocks_sync(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MODE", "full")
    admin, _entity, layout, origin = _setup(tmp_path)
    _break_frontmatter(layout.vault_root, "Notes/rotten.md")

    # Seed the baseline: accept the current messy state.
    res = run(admin.baseline_validation())
    assert res.nodes == 1
    assert res.checks >= 1
    baseline_file = layout.dot_a2kay / "validation-baseline.yml"
    assert baseline_file.exists()
    assert "Notes/rotten.md" in baseline_file.read_text(encoding="utf-8")

    # A sync of that same (still-broken) node is no longer blocked.
    out = run(admin.synchronize(message="commit grandfathered"))
    assert out.committed is True
    assert out.pushed is True
    assert "commit grandfathered" in _git(origin, "log", "--oneline")


def test_gitignore_excludes_distilled_overlays(tmp_path: Path) -> None:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_git_files()
    assert "*.distilled.md" in layout.gitignore_path.read_text(encoding="utf-8")
