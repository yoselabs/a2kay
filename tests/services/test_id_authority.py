"""Change 5 (id-link-format): folder/path id is authoritative, numeric-canonical (ADR 0032)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType, FieldSpec
from a2kay.core.sensitivity import FULL
from a2kay.services.graph_indexer import ids_written_twice, index_vault
from a2kay.services.graph_store import GraphStore

if TYPE_CHECKING:
    from pathlib import Path


def _schemas() -> dict[str, EntityType]:
    return {
        "project": EntityType(
            name="project",
            file_pattern="Projects/{id}-{slug}/README.md",
            shape="container",
            fields=(FieldSpec(name="id", required=True), FieldSpec(name="title")),
        ),
        "note": EntityType(name="note", file_pattern="Notes/{slug}.md", shape="leaf"),
    }


def _write(path: Path, frontmatter: str, body: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{frontmatter}\n---\n{body}", encoding="utf-8")


def test_folder_id_wins_over_disagreeing_frontmatter_id(tmp_path: Path) -> None:
    # Folder says 153, frontmatter says 152. Identity follows the FOLDER, not the
    # frontmatter (ADR 0032): the folder is the authoritative source of truth.
    _write(tmp_path / "Projects" / "153-x" / "README.md", "id: '152'\nkind: project\ntitle: X\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert store.get_node("kay://entity/project/153") is not None
        assert store.get_node("kay://entity/project/152") is None


def test_slug_rename_preserves_identity(tmp_path: Path) -> None:
    proj = tmp_path / "Projects" / "085-a2kay" / "README.md"
    _write(proj, "id: 85\nkind: project\ntitle: X\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert store.get_node("kay://entity/project/85") is not None
        # Rename only the SLUG part of the folder; the {id} prefix (085) is unchanged.
        (tmp_path / "Projects" / "085-a2kay").rename(tmp_path / "Projects" / "085-a2kay-engine")
        index_vault(tmp_path, _schemas(), store)
        node = store.get_node("kay://entity/project/85")
        assert node is not None
        assert node.path == "Projects/085-a2kay-engine/README.md"


def test_folder_renumber_changes_identity(tmp_path: Path) -> None:
    # Renumbering the {id} prefix is a deliberate identity change (the accepted
    # tradeoff of folder-primary identity).
    _write(tmp_path / "Projects" / "085-x" / "README.md", "id: 85\nkind: project\ntitle: X\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert store.get_node("kay://entity/project/85") is not None
        (tmp_path / "Projects" / "090-x").mkdir(parents=True, exist_ok=True)
        (tmp_path / "Projects" / "085-x" / "README.md").rename(tmp_path / "Projects" / "090-x" / "README.md")
        (tmp_path / "Projects" / "085-x").rmdir()
        # Fresh index (a renumber is a full-rebuild event) so the old node is gone.
        with GraphStore.open(":memory:") as store2:
            index_vault(tmp_path, _schemas(), store2)
            assert store2.get_node("kay://entity/project/90") is not None
            assert store2.get_node("kay://entity/project/85") is None


def test_light_kind_without_frontmatter_id_uses_path(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "idea.md", "type: note\ntitle: Idea\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        # No path {id} and no frontmatter id → derived from the path (slug).
        assert store.get_node("kay://entity/note/idea") is not None


def test_numeric_padding_is_one_identity(tmp_path: Path) -> None:
    # Folder zero-padded (085), frontmatter bare integer (85) → the SAME node,
    # keyed on the canonical unpadded id. The copy is still reported: it is written twice.
    _write(tmp_path / "Projects" / "085-x" / "README.md", "id: 85\nkind: project\ntitle: X\n")
    schemas = _schemas()
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        assert store.get_node("kay://entity/project/85") is not None
        assert [(fm, path) for _, fm, path in ids_written_twice(store.all_nodes(visibility=FULL), schemas.get)] == [("85", "085")]


def test_genuine_number_drift_is_a_mismatch(tmp_path: Path) -> None:
    # Folder parses to 052 (→ canonical 52), frontmatter says 42 → a real number
    # drift. Identity is the folder (52); the frontmatter id is flagged.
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
