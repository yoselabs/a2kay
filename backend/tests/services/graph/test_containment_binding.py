from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType, IdSpec
from a2kay.services.graph.indexer import index_vault
from a2kay.services.graph.store import GraphStore

if TYPE_CHECKING:
    from pathlib import Path

_SCHEMAS: dict[str, EntityType] = {
    "project": EntityType(id=IdSpec(type="slug"), name="project", file_pattern="Projects/{slug}/README.md", shape="container"),
    "timeline": EntityType(id=IdSpec(type="given"), name="timeline", file_pattern="{parent_path}/timeline.md", shape="leaf"),
    "decision": EntityType(id=IdSpec(type="slug"), name="decision", file_pattern="{parent_path}/decisions/{slug}.md", shape="leaf"),
}
_CHILD = "kay://entity/decision/pick"
_PARENT = "kay://entity/project/alpha"


def _write(vault: Path, rel: str, text: str) -> None:
    path = vault / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _containment(store: GraphStore, uri: str) -> list[str]:
    return [e.target_uri or "" for e in store.outgoing(uri) if e.edge_type == "contained_in"]


def test_a_child_indexed_before_its_parent_is_never_contained_in_itself(tmp_path: Path) -> None:
    _write(tmp_path, "Projects/alpha/decisions/pick.md", "---\nid: pick\ntype: decision\n---\nDecided.\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _SCHEMAS, store, changed_only=True)
        assert _containment(store, _CHILD) == [], "there is no parent yet, so there is no containment"


def test_the_edge_appears_once_the_parent_is_indexed(tmp_path: Path) -> None:
    _write(tmp_path, "Projects/alpha/decisions/pick.md", "---\nid: pick\ntype: decision\n---\nDecided.\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _SCHEMAS, store, changed_only=True)
        _write(tmp_path, "Projects/alpha/README.md", "---\nid: alpha\ntype: project\ntitle: Alpha\n---\nbody\n")
        index_vault(tmp_path, _SCHEMAS, store, changed_only=True)
        assert _containment(store, _CHILD) == [_PARENT]


def test_a_leaf_companion_in_the_same_directory_is_not_the_parent(tmp_path: Path) -> None:
    _write(tmp_path, "Projects/alpha/README.md", "---\nid: alpha\ntype: project\ntitle: Alpha\n---\nbody\n")
    _write(tmp_path, "Projects/alpha/timeline.md", "---\nid: alpha\ntype: timeline\n---\nevents\n")
    _write(tmp_path, "Projects/alpha/decisions/pick.md", "---\nid: pick\ntype: decision\n---\nDecided.\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _SCHEMAS, store)
        assert _containment(store, _CHILD) == [_PARENT]
        assert _containment(store, "kay://entity/timeline/alpha") == [_PARENT]


def test_the_parse_and_the_graph_name_the_same_parent(tmp_path: Path) -> None:
    from a2kay.core.files import frontmatter_io  # noqa: PLC0415
    from a2kay.vaultfiles.parse import parse  # noqa: PLC0415

    child = "Projects/alpha/decisions/pick.md"
    _write(tmp_path, child, "---\nid: pick\ntype: decision\n---\nDecided.\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _SCHEMAS, store, changed_only=True)
        before = parse(tmp_path, child, frontmatter_io.read(tmp_path / child), _SCHEMAS)
        assert before is not None
        assert before.parent is None
        assert _containment(store, _CHILD) == []

        _write(tmp_path, "Projects/alpha/README.md", "---\nid: alpha\ntype: project\ntitle: Alpha\n---\nbody\n")
        index_vault(tmp_path, _SCHEMAS, store, changed_only=True)
        after = parse(tmp_path, child, frontmatter_io.read(tmp_path / child), _SCHEMAS)
        assert after is not None
        assert [str(after.parent)] == _containment(store, _CHILD) == [_PARENT]
