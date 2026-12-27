"""Tests for VaultLayout — portable `.a2kay/` + derived-data split (ADR 0014/0017)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType, IdSpec
from a2kay.core.vault.layout import VaultLayout
from a2kay.services.graph.indexer import index_vault
from a2kay.services.graph.store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from tests._vault import install_plugin

if TYPE_CHECKING:
    from pathlib import Path


def _layout(tmp_path: Path) -> VaultLayout:
    return VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")


def test_derived_paths_live_outside_vault(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    for p in (layout.graph_db, layout.owner_lock, layout.audit_log, layout.runs_db, layout.cache_dir, layout.tokens_path):
        assert tmp_path / "config" in p.parents
        assert tmp_path / "vault" not in p.parents


def test_scaffold_creates_subtree_and_prompt(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    created = layout.scaffold_config()
    assert layout.ontology_dir.is_dir()
    assert not (layout.dot_a2kay / "skills").exists()
    assert layout.jobs_dir.is_dir()
    assert layout.prompt_path.exists()
    assert ".a2kay/prompt.md" in created


def test_git_files_written_and_ignore_duckdb(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    layout.vault_root.mkdir(parents=True)
    written = layout.ensure_git_files()
    assert {".gitignore", ".gitattributes"} == set(written)
    assert "*.duckdb" in layout.gitignore_path.read_text(encoding="utf-8")
    assert "filter=lfs" in layout.gitattributes_path.read_text(encoding="utf-8")


def test_rewriting_the_gitignore_region_is_idempotent(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    layout.vault_root.mkdir(parents=True)
    layout.gitignore_path.write_text("Assets/*\n", encoding="utf-8")
    layout.ensure_git_files()
    first = layout.gitignore_path.read_text(encoding="utf-8")

    written = layout.ensure_git_files()

    assert ".gitignore" not in written
    assert layout.gitignore_path.read_text(encoding="utf-8") == first


def test_cloned_vault_reregisters_without_rebootstrap(tmp_path: Path) -> None:
    """A synced `.a2kay/ontology/` is authoritative — no overwrite, no re-bootstrap."""
    layout = _layout(tmp_path)
    install_plugin(layout, plugin="numbered")
    # Simulate a synced user edit.
    proj = layout.ontology_dir / "project.yml"
    proj.write_text(
        "name: project\nid: {type: number}\nfile_pattern: Initiatives/{id}-{slug}/README.md\nshape: container\n",
        encoding="utf-8",
    )

    # Re-init against the clone (non-force install).
    install_plugin(layout, plugin="numbered")
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    assert store.get("project").file_pattern == "Initiatives/{id}-{slug}/README.md"


def test_derived_graph_rebuilds_from_vault(tmp_path: Path) -> None:
    """Deleting graph.sqlite loses nothing: reindex rebuilds it from vault files."""
    layout = _layout(tmp_path)
    layout.ensure_derived()
    note_dir = layout.vault_root / "Notes"
    note_dir.mkdir(parents=True)
    (note_dir / "hello.md").write_text("---\nid: hello\ntype: note\n---\nbody\n", encoding="utf-8")
    schemas = {"note": EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf")}

    with GraphStore.open(str(layout.graph_db)) as store:
        index_vault(layout.vault_root, schemas, store)
        assert store.get_node("kay://entity/note/hello") is not None

    layout.graph_db.unlink()  # simulate derived-data loss
    assert not layout.graph_db.exists()

    with GraphStore.open(str(layout.graph_db)) as store:
        index_vault(layout.vault_root, schemas, store)
        assert store.get_node("kay://entity/note/hello") is not None
