"""Graph indexer resolves node title through the kind's label field + aliases (graph-index spec)."""

from __future__ import annotations

from pathlib import Path

from a2kay.core.schema import FieldSpec, KindSchema
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore


def _schemas() -> dict[str, KindSchema]:
    return {
        "note": KindSchema(
            name="note",
            file_pattern="Notes/{slug}.md",
            fields=(FieldSpec(name="id"), FieldSpec(name="title", aliases=("name",))),
        ),
        "person": KindSchema(
            name="person",
            file_pattern="People/{id}-{slug}/README.md",
            fields=(FieldSpec(name="id", required=True), FieldSpec(name="display_name", aliases=("name",))),
        ),
    }


def _write(path: Path, frontmatter: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{frontmatter}\n---\n", encoding="utf-8")


def test_title_kind_titles_from_name_alias(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "idea.md", "kind: note\nname: My Idea\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        node = store.get_node("kay://entity/note/idea")
        assert node is not None
        assert node.title == "My Idea"


def test_canonical_title_wins_over_alias(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "idea.md", "kind: note\ntitle: Canonical\nname: Legacy\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        node = store.get_node("kay://entity/note/idea")
        assert node is not None
        assert node.title == "Canonical"


def test_display_name_kind_titles_from_name_alias(tmp_path: Path) -> None:
    _write(tmp_path / "People" / "7-jane" / "README.md", "id: '7'\nkind: person\nname: Jane Doe\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        node = store.get_node("kay://entity/person/7")
        assert node is not None
        assert node.title == "Jane Doe"
