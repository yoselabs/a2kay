"""Tests for EntityRouter — the single write path (entity-crud spec)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.schema import KindSchema, RelationSpec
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


def test_move_is_id_preserving(tmp_path: Path) -> None:
    # ADR 0026/0030: move relocates but never re-identifies. There is no `new_id`
    # parameter, and a move rewrites zero referrers (links are id-anchored, and the
    # id does not change). This replaces the old id-changing move + referrer rewrite.
    router, layout, _ = _setup(tmp_path)
    _run(router.create(kind="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(router.create(kind="adr", id="0001", slug="foundation", parent="136", frontmatter={"title": "F"}))

    out = _run(router.move(kind="project", id="136"))

    vault = layout.vault_root
    # Identity + location preserved; the entity is still addressable by the same id.
    assert (vault / "Projects" / "136-a2kay" / "README.md").exists()
    assert out.uri == "kay://entity/project/136"
    assert _run(router.read(kind="project", id="136")).frontmatter["id"] == "136"
    # MoveResult no longer carries referrer rewrites (the field is removed).
    assert not hasattr(out, "referrers_updated")


def test_move_rejects_id_change(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    _run(router.create(kind="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    # The `new_id` parameter is gone: re-identifying an entity is not a move.
    with pytest.raises(TypeError):
        _run(router.move(kind="project", id="136", new_id="200"))


def test_list_paginates(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    for i in range(5):
        _run(router.create(kind="project", id=str(100 + i), slug=f"p{i}", frontmatter={"title": f"P{i}"}))
    page = _run(router.list_(kind="project", limit=2))
    assert len(page.items) == 2
    assert page.next_cursor is not None


def test_create_without_id_auto_mints_and_returns_it(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    for pid in ("139", "140", "141"):
        _run(router.create(kind="project", id=pid, slug="p", frontmatter={"title": "P"}))
    out = _run(router.create(kind="project", slug="new-thing", frontmatter={"title": "New"}))
    assert out.id == "142"
    assert out.uri == "kay://entity/project/142"


def test_create_auto_mint_increments_on_second_call(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    first = _run(router.create(kind="project", slug="a", frontmatter={"title": "A"}))
    second = _run(router.create(kind="project", slug="b", frontmatter={"title": "B"}))
    assert int(second.id) == int(first.id) + 1


def test_create_slug_only_kind_is_not_auto_minted(tmp_path: Path) -> None:
    router, layout, _ = _setup(tmp_path)
    out = _run(router.create(kind="note", slug="idea", frontmatter={"title": "Idea"}))
    assert (layout.vault_root / "Notes" / "idea.md").exists()
    assert out.id == "idea"


def test_create_slug_only_kind_without_slug_still_errors(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    with pytest.raises(ValidationError):
        _run(router.create(kind="note", frontmatter={"title": "No slug"}))


def test_removed_verbs_are_gone(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    assert not hasattr(router, "next_id")
    assert not hasattr(router, "exists")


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


def _register_container_and_leaf(router: EntityRouter, ontology: OntologyStore) -> None:
    """A container kind that composes a child + can downgrade to a flat leaf kind."""
    ontology.upsert(
        KindSchema(
            name="box",
            file_pattern="Boxes/{id}-{slug}/README.md",
            shape="container",
            allowed_conversions=("flatbox",),
            allowed_relations=(RelationSpec(name="item", kind="item", cardinality="0..n"),),
        )
    )
    ontology.upsert(KindSchema(name="flatbox", file_pattern="FlatBoxes/{id}-{slug}.md", shape="leaf"))
    # A child whose pattern nests under the parent folder → contained_in edge.
    ontology.upsert(KindSchema(name="item", file_pattern="{parent_path}/items/{slug}.md", shape="leaf"))
    router._validation.register(ontology.get("box"))
    router._validation.register(ontology.get("flatbox"))
    router._validation.register(ontology.get("item"))


def test_container_to_leaf_blocked_while_children_exist(tmp_path: Path) -> None:
    router, layout, ontology = _setup(tmp_path)
    _register_container_and_leaf(router, ontology)
    _run(router.create(kind="box", id="1", slug="b", frontmatter={"title": "B"}))
    # A note contained in the box (child in the graph).
    _run(router.create(kind="item", parent="1", slug="child", frontmatter={"title": "C"}))
    with pytest.raises(ValidationError) as exc:
        _run(router.convert(kind="box", id="1", new_kind="flatbox"))
    assert exc.value.details["reason"] == "downgrade_not_childless"
    # The source file is NOT relocated.
    assert (layout.vault_root / "Boxes" / "1-b" / "README.md").exists()
    assert not (layout.vault_root / "FlatBoxes" / "1-b.md").exists()


def test_container_to_leaf_force_does_not_bypass_childless_guard(tmp_path: Path) -> None:
    router, _, ontology = _setup(tmp_path)
    _register_container_and_leaf(router, ontology)
    _run(router.create(kind="box", id="1", slug="b", frontmatter={"title": "B"}))
    _run(router.create(kind="item", parent="1", slug="child", frontmatter={"title": "C"}))
    with pytest.raises(ValidationError) as exc:
        _run(router.convert(kind="box", id="1", new_kind="flatbox", force=True))
    assert exc.value.details["reason"] == "downgrade_not_childless"


def test_container_to_leaf_allowed_when_childless(tmp_path: Path) -> None:
    router, layout, ontology = _setup(tmp_path)
    _register_container_and_leaf(router, ontology)
    _run(router.create(kind="box", id="1", slug="b", frontmatter={"title": "B"}))
    out = _run(router.convert(kind="box", id="1", new_kind="flatbox"))
    assert out.uri == "kay://entity/flatbox/1"
    assert (layout.vault_root / "FlatBoxes" / "1-b.md").exists()
    assert not (layout.vault_root / "Boxes" / "1-b" / "README.md").exists()


def test_leaf_to_container_convert_unaffected(tmp_path: Path) -> None:
    router, layout, ontology = _setup(tmp_path)
    ontology.upsert(KindSchema(name="flat", file_pattern="Flats/{id}-{slug}.md", shape="leaf", allowed_conversions=("cont",)))
    ontology.upsert(KindSchema(name="cont", file_pattern="Conts/{id}-{slug}/README.md", shape="container"))
    _run(router.create(kind="flat", id="1", slug="x", frontmatter={"title": "X"}))
    out = _run(router.convert(kind="flat", id="1", new_kind="cont"))
    assert out.uri == "kay://entity/cont/1"
    assert (layout.vault_root / "Conts" / "1-x" / "README.md").exists()
