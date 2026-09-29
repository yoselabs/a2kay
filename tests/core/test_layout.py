"""Tests for VaultLayout — portable `.a2kay/` + derived-data split (ADR 0014/0017)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.schema import EntityType
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore

if TYPE_CHECKING:
    from pathlib import Path


def _layout(tmp_path: Path) -> VaultLayout:
    return VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")


def test_config_paths_live_in_vault_dot_a2kay(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    assert layout.ontology_dir == tmp_path / "vault" / ".a2kay" / "ontology"
    assert layout.templates_dir == tmp_path / "vault" / ".a2kay" / "templates"
    assert layout.prompt_path == tmp_path / "vault" / ".a2kay" / "prompt.md"
    assert layout.constitution_path == tmp_path / "vault" / ".a2kay" / "constitution.md"
    assert layout.validation_baseline == tmp_path / "vault" / ".a2kay" / "validation-baseline.yml"


def test_derived_paths_live_outside_vault(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    for p in (layout.graph_db, layout.activity_db, layout.audit_db, layout.cache_dir, layout.tokens_path):
        assert tmp_path / "config" in p.parents
        assert tmp_path / "vault" not in p.parents


def test_scaffold_creates_subtree_and_prompt(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    created = layout.scaffold_config()
    assert layout.ontology_dir.is_dir()
    assert layout.skills_dir.is_dir()
    assert layout.jobs_dir.is_dir()
    assert layout.prompt_path.exists()
    assert ".a2kay/prompt.md" in created


def test_scaffold_never_overwrites_synced_prompt(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    layout.scaffold_config()
    layout.prompt_path.write_text("MY SYNCED PITCH", encoding="utf-8")
    layout.scaffold_config()  # second run
    assert layout.prompt_path.read_text(encoding="utf-8") == "MY SYNCED PITCH"


def test_git_files_written_and_ignore_duckdb(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    layout.vault_root.mkdir(parents=True)
    written = layout.ensure_git_files()
    assert {".gitignore", ".gitattributes"} == set(written)
    assert "*.duckdb" in layout.gitignore_path.read_text(encoding="utf-8")
    assert "raw/**" in layout.gitattributes_path.read_text(encoding="utf-8")


def test_an_owners_gitignore_keeps_its_lines_and_gains_a2kays_region(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    layout.vault_root.mkdir(parents=True)
    layout.gitignore_path.write_text("# my blob store\nAssets/*\n", encoding="utf-8")

    written = layout.ensure_git_files()

    text = layout.gitignore_path.read_text(encoding="utf-8")
    assert ".gitignore" in written
    assert text.startswith("# my blob store\nAssets/*\n")
    for line in (".*.tmp", "*.conflict.*.md", ".a2kay/trash/", "*.distilled.md", "*.duckdb"):
        assert line in text.splitlines()


def test_rewriting_the_gitignore_region_is_idempotent(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    layout.vault_root.mkdir(parents=True)
    layout.gitignore_path.write_text("Assets/*\n", encoding="utf-8")
    layout.ensure_git_files()
    first = layout.gitignore_path.read_text(encoding="utf-8")

    written = layout.ensure_git_files()

    assert ".gitignore" not in written
    assert layout.gitignore_path.read_text(encoding="utf-8") == first


def test_the_gitattributes_file_is_still_written_only_when_absent(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    layout.vault_root.mkdir(parents=True)
    layout.gitattributes_path.write_text("user content\n", encoding="utf-8")
    assert ".gitattributes" not in layout.ensure_git_files()
    assert layout.gitattributes_path.read_text(encoding="utf-8") == "user content\n"


def test_cloned_vault_reregisters_without_rebootstrap(tmp_path: Path) -> None:
    """A synced `.a2kay/ontology/` is authoritative — no overwrite, no re-bootstrap."""
    layout = _layout(tmp_path)
    install_bootstrap(layout, pack="k")
    # Simulate a synced user edit.
    proj = layout.ontology_dir / "project.yml"
    proj.write_text("name: project\nfile_pattern: Initiatives/{id}-{slug}/README.md\n", encoding="utf-8")

    # Re-init against the clone (non-force install).
    install_bootstrap(layout, pack="k")
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    assert store.get("project").file_pattern == "Initiatives/{id}-{slug}/README.md"


def test_derived_graph_rebuilds_from_vault(tmp_path: Path) -> None:
    """Deleting graph.duckdb loses nothing: reindex rebuilds it from vault files."""
    layout = _layout(tmp_path)
    layout.ensure_derived()
    note_dir = layout.vault_root / "Notes"
    note_dir.mkdir(parents=True)
    (note_dir / "hello.md").write_text("---\nid: hello\ntype: note\n---\nbody\n", encoding="utf-8")
    schemas = {"note": EntityType(name="note", file_pattern="Notes/{slug}.md")}

    with GraphStore.open(str(layout.graph_db)) as store:
        index_vault(layout.vault_root, schemas, store)
        assert store.get_node("kay://entity/note/hello") is not None

    layout.graph_db.unlink()  # simulate derived-data loss
    assert not layout.graph_db.exists()

    with GraphStore.open(str(layout.graph_db)) as store:
        index_vault(layout.vault_root, schemas, store)
        assert store.get_node("kay://entity/note/hello") is not None
