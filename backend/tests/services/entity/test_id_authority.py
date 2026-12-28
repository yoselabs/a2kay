from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.core.sensitivity import FULL
from a2kay.services.graph.indexer import ids_written_twice, index_vault
from a2kay.services.graph.store import GraphStore

if TYPE_CHECKING:
    from pathlib import Path


def _schemas() -> dict[str, EntityType]:
    return {
        "project": EntityType(
            id=IdSpec(type="number"),
            name="project",
            file_pattern="Projects/{id}-{slug}/README.md",
            shape="container",
            fields=(FieldSpec(name="id", required=True), FieldSpec(name="title")),
        ),
        "note": EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf"),
    }


def _write(path: Path, frontmatter: str, body: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{frontmatter}\n---\n{body}", encoding="utf-8")


def test_slug_rename_preserves_identity(tmp_path: Path) -> None:
    proj = tmp_path / "Projects" / "085-a2kay" / "README.md"
    _write(proj, "id: 85\nkind: project\ntitle: X\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert store.get_node("kay://entity/project/85") is not None
        (tmp_path / "Projects" / "085-a2kay").rename(tmp_path / "Projects" / "085-a2kay-engine")
        index_vault(tmp_path, _schemas(), store)
        node = store.get_node("kay://entity/project/85")
        assert node is not None
        assert node.path == "Projects/085-a2kay-engine/README.md"


def test_folder_renumber_changes_identity(tmp_path: Path) -> None:
    _write(tmp_path / "Projects" / "085-x" / "README.md", "id: 85\nkind: project\ntitle: X\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert store.get_node("kay://entity/project/85") is not None
        (tmp_path / "Projects" / "090-x").mkdir(parents=True, exist_ok=True)
        (tmp_path / "Projects" / "085-x" / "README.md").rename(tmp_path / "Projects" / "090-x" / "README.md")
        (tmp_path / "Projects" / "085-x").rmdir()
        with GraphStore.open(":memory:") as store2:
            index_vault(tmp_path, _schemas(), store2)
            assert store2.get_node("kay://entity/project/90") is not None
            assert store2.get_node("kay://entity/project/85") is None


def test_light_kind_without_frontmatter_id_uses_path(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "idea.md", "type: note\ntitle: Idea\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert store.get_node("kay://entity/note/idea") is not None


def test_numeric_padding_is_one_identity(tmp_path: Path) -> None:
    _write(tmp_path / "Projects" / "085-x" / "README.md", "id: 85\nkind: project\ntitle: X\n")
    schemas = _schemas()
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        assert store.get_node("kay://entity/project/85") is not None
        assert [(fm, path) for _, fm, path in ids_written_twice(store.all_nodes(visibility=FULL), schemas.get)] == [("85", "085")]


def test_genuine_number_drift_is_a_mismatch(tmp_path: Path) -> None:
    _write(tmp_path / "Projects" / "052-x" / "README.md", "id: 42\nkind: project\ntitle: X\n")
    schemas = _schemas()
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        assert store.get_node("kay://entity/project/52") is not None
        mismatches = ids_written_twice(store.all_nodes(visibility=FULL), schemas.get)
        assert len(mismatches) == 1
        node, fm_id, path_id = mismatches[0]
        assert node.id == "52"
        assert fm_id == "42"
        assert path_id == "052"
