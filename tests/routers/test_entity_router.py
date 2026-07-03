"""Tests for EntityRouter — the single write path (entity-crud spec)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.frontmatter_io import read as frontmatter_io_read
from a2kay.core.layout import VaultLayout
from a2kay.core.schema import KindSchema
from a2kay.core.typed_errors import NotFoundError, ValidationError, VersionConflictError
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout, OntologyStore]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout)
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    router = EntityRouter(
        vault_root=layout.vault_root,
        ontology=ontology,
        validation=validation,
        graph=graph,
        instance="kay-test",
    )
    return router, layout, ontology


def _run(coro):
    return asyncio.run(coro)


def test_create_project_makes_folder_readme_and_timeline(tmp_path: Path) -> None:
    router, layout, _ = _setup(tmp_path)
    out = _run(router.create(kind="project", id="137", slug="example", frontmatter={"title": "Example"}))
    vault = layout.vault_root
    assert (vault / "Projects" / "137-example" / "README.md").exists()
    assert (vault / "Projects" / "137-example" / "timeline.md").exists()
    assert out.uri == "kay://entity/project/137"
    assert len(out.version) == 64
    assert any("timeline.md" in e for e in out.emitted)


def test_create_id_collision_fails(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(kind="project", id="137", slug="example", frontmatter={"title": "X"}))
    with pytest.raises(ValidationError) as exc:
        _run(router.create(kind="project", id="137", slug="other", frontmatter={"title": "Y"}))
    assert exc.value.details["reason"] == "id_exists"


def test_read_returns_version_and_backlinks(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(kind="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    out = _run(router.read(kind="project", id="136"))
    assert out.frontmatter["title"] == "a2kay"
    assert len(out.version) == 64
    # The emitted timeline is contained_in the project → shows as a backlink.
    assert any("timeline" in b for b in out.backlinks)


def test_read_missing_is_not_found(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    with pytest.raises(NotFoundError):
        _run(router.read(kind="project", id="nope"))


def test_update_preserves_untouched_keys(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(kind="project", id="1", slug="p", frontmatter={"title": "X", "status": "open", "owner": "Robin"}))
    _run(router.update(kind="project", id="1", frontmatter={"status": "closed"}))
    out = _run(router.read(kind="project", id="1"))
    assert out.frontmatter["status"] == "closed"
    assert out.frontmatter["title"] == "X"
    assert out.frontmatter["owner"] == "Robin"


def test_update_with_matching_if_version_succeeds(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(kind="project", id="1", slug="p", frontmatter={"title": "X"}))
    read = _run(router.read(kind="project", id="1"))
    out = _run(router.update(kind="project", id="1", frontmatter={"status": "done"}, if_version=read.version))
    assert out.version != read.version


def test_update_with_stale_if_version_conflicts(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(kind="project", id="1", slug="p", frontmatter={"title": "X"}))
    with pytest.raises(VersionConflictError):
        _run(router.update(kind="project", id="1", frontmatter={"status": "done"}, if_version="deadbeef" * 8))


def test_delete_blocked_by_required_relation(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(kind="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(router.create(kind="adr", id="0001", slug="foundation", parent="136", frontmatter={"title": "Foundation", "parent": "136"}))
    with pytest.raises(ValidationError) as exc:
        _run(router.delete(kind="project", id="136"))
    assert exc.value.details["reason"] == "referenced_required"


def test_force_delete_proceeds(tmp_path: Path) -> None:
    router, layout, _ = _setup(tmp_path)
    _run(router.create(kind="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(router.create(kind="adr", id="0001", slug="foundation", parent="136", frontmatter={"title": "F", "parent": "136"}))
    _run(router.delete(kind="project", id="136", force=True))
    assert not (layout.vault_root / "Projects" / "136-a2kay" / "README.md").exists()


def test_move_renames_folder_and_updates_referrers(tmp_path: Path) -> None:
    router, layout, _ = _setup(tmp_path)
    _run(router.create(kind="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(router.create(kind="adr", id="0001", slug="foundation", parent="136", frontmatter={"title": "F", "parent": "136"}))
    out = _run(router.move(kind="project", id="136", new_id="200"))

    vault = layout.vault_root
    # The whole folder (README + nested decisions/) moves.
    assert (vault / "Projects" / "200-a2kay" / "README.md").exists()
    assert (vault / "Projects" / "200-a2kay" / "decisions" / "0001-foundation.md").exists()
    assert not (vault / "Projects" / "136-a2kay").exists()
    # The moved entity's own id is updated.
    assert _run(router.read(kind="project", id="200")).frontmatter["id"] == "200"
    # The nested ADR's `parent` reference is rewritten 136 → 200.
    adr_doc = frontmatter_io_read(vault / "Projects" / "200-a2kay" / "decisions" / "0001-foundation.md")
    assert adr_doc.frontmatter["parent"] == "200"
    assert out.new_path.startswith("Projects/200-a2kay")


def test_list_paginates(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    for i in range(5):
        _run(router.create(kind="project", id=str(100 + i), slug=f"p{i}", frontmatter={"title": f"P{i}"}))
    page = _run(router.list_(kind="project", limit=2))
    assert len(page.items) == 2
    assert page.next_cursor is not None


def test_next_id_for_numeric_kind(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    for pid in ("134", "135", "136"):
        _run(router.create(kind="project", id=pid, slug="p", frontmatter={"title": "P"}))
    assert _run(router.next_id(kind="project")).next_id == "137"


def test_convert_disallowed_rejected(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(kind="project", id="1", slug="p", frontmatter={"title": "X"}))
    with pytest.raises(ValidationError) as exc:
        _run(router.convert(kind="project", id="1", new_kind="note"))
    assert exc.value.details["reason"] == "conversion_not_allowed"


def test_convert_allowed_changes_kind(tmp_path: Path) -> None:
    router, layout, ontology = _setup(tmp_path)
    # Register a convertible pair of flat kinds.
    ontology.upsert(KindSchema(name="draft", file_pattern="Drafts/{slug}.md", allowed_conversions=("note",)))
    _run(router.create(kind="draft", slug="d1", frontmatter={"title": "Draft"}))
    out = _run(router.convert(kind="draft", id="d1", new_kind="note"))
    assert out.uri == "kay://entity/note/d1"
    assert (layout.vault_root / "Notes" / "d1.md").exists()
    assert not (layout.vault_root / "Drafts" / "d1.md").exists()
