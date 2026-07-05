"""Tests for EntityRouter — the single write path (entity-crud spec)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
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
    out = _run(router.create(entity_type="project", id="137", slug="example", frontmatter={"title": "Example"}))
    vault = layout.vault_root
    assert (vault / "Projects" / "137-example" / "README.md").exists()
    assert (vault / "Projects" / "137-example" / "timeline.md").exists()
    assert out.uri == "kay://entity/project/137"
    assert len(out.version) == 64
    assert any("timeline.md" in e for e in out.emitted)


def test_create_id_collision_fails(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="137", slug="example", frontmatter={"title": "X"}))
    with pytest.raises(ValidationError) as exc:
        _run(router.create(entity_type="project", id="137", slug="other", frontmatter={"title": "Y"}))
    assert exc.value.details["reason"] == "id_exists"


def test_read_returns_version_and_backlinks(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    out = _run(router.read(entity_type="project", id="136"))
    assert out.frontmatter["title"] == "a2kay"
    assert len(out.version) == 64
    # The emitted timeline is contained_in the project → shows as a backlink.
    assert any("timeline" in b for b in out.backlinks)


def test_read_missing_is_not_found(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    with pytest.raises(NotFoundError):
        _run(router.read(entity_type="project", id="nope"))


def test_update_preserves_untouched_keys(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="1", slug="p", frontmatter={"title": "X", "status": "open", "owner": "Robin"}))
    _run(router.update(entity_type="project", id="1", frontmatter={"status": "closed"}))
    out = _run(router.read(entity_type="project", id="1"))
    assert out.frontmatter["status"] == "closed"
    assert out.frontmatter["title"] == "X"
    assert out.frontmatter["owner"] == "Robin"


def test_update_with_matching_if_version_succeeds(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="1", slug="p", frontmatter={"title": "X"}))
    read = _run(router.read(entity_type="project", id="1"))
    out = _run(router.update(entity_type="project", id="1", frontmatter={"status": "done"}, if_version=read.version))
    assert out.version != read.version


def test_update_with_stale_if_version_conflicts(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="1", slug="p", frontmatter={"title": "X"}))
    with pytest.raises(VersionConflictError):
        _run(router.update(entity_type="project", id="1", frontmatter={"status": "done"}, if_version="deadbeef" * 8))


def test_delete_blocked_by_required_relation(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(router.create(entity_type="adr", id="0001", slug="foundation", parent="136", frontmatter={"title": "Foundation", "parent": "136"}))
    with pytest.raises(ValidationError) as exc:
        _run(router.delete(entity_type="project", id="136"))
    assert exc.value.details["reason"] == "referenced_required"


def test_force_delete_proceeds(tmp_path: Path) -> None:
    router, layout, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(router.create(entity_type="adr", id="0001", slug="foundation", parent="136", frontmatter={"title": "F", "parent": "136"}))
    _run(router.delete(entity_type="project", id="136", force=True))
    assert not (layout.vault_root / "Projects" / "136-a2kay" / "README.md").exists()


def test_move_is_id_preserving(tmp_path: Path) -> None:
    # ADR 0026/0030: move relocates but never re-identifies. There is no `new_id`
    # parameter, and a move rewrites zero referrers (links are id-anchored, and the
    # id does not change). This replaces the old id-changing move + referrer rewrite.
    router, layout, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(router.create(entity_type="adr", id="0001", slug="foundation", parent="136", frontmatter={"title": "F"}))

    out = _run(router.move(entity_type="project", id="136"))

    vault = layout.vault_root
    # Identity + location preserved; the entity is still addressable by the same id.
    assert (vault / "Projects" / "136-a2kay" / "README.md").exists()
    assert out.uri == "kay://entity/project/136"
    assert _run(router.read(entity_type="project", id="136")).frontmatter["id"] == "136"
    # MoveResult no longer carries referrer rewrites (the field is removed).
    assert not hasattr(out, "referrers_updated")


def test_move_rejects_id_change(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    # The `new_id` parameter is gone: re-identifying an entity is not a move.
    with pytest.raises(TypeError):
        _run(router.move(entity_type="project", id="136", new_id="200"))


def test_list_paginates(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    for i in range(5):
        _run(router.create(entity_type="project", id=str(100 + i), slug=f"p{i}", frontmatter={"title": f"P{i}"}))
    page = _run(router.list_(entity_type="project", limit=2))
    assert len(page.items) == 2
    assert page.next_cursor is not None


def test_create_without_id_auto_mints_and_returns_it(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    for pid in ("139", "140", "141"):
        _run(router.create(entity_type="project", id=pid, slug="p", frontmatter={"title": "P"}))
    out = _run(router.create(entity_type="project", slug="new-thing", frontmatter={"title": "New"}))
    assert out.id == "142"
    assert out.uri == "kay://entity/project/142"


def test_create_auto_mint_increments_on_second_call(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    first = _run(router.create(entity_type="project", slug="a", frontmatter={"title": "A"}))
    second = _run(router.create(entity_type="project", slug="b", frontmatter={"title": "B"}))
    assert int(second.id) == int(first.id) + 1


def test_create_slug_only_kind_is_not_auto_minted(tmp_path: Path) -> None:
    router, layout, _ = _setup(tmp_path)
    out = _run(router.create(entity_type="note", slug="idea", frontmatter={"title": "Idea"}))
    assert (layout.vault_root / "Notes" / "idea.md").exists()
    assert out.id == "idea"


def test_create_slug_only_kind_without_slug_still_errors(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    with pytest.raises(ValidationError):
        _run(router.create(entity_type="note", frontmatter={"title": "No slug"}))


def test_removed_verbs_are_gone(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    assert not hasattr(router, "next_id")
    assert not hasattr(router, "exists")
    # lean-ontology: the kind-change `convert` verb is removed.
    assert not hasattr(router, "convert")
