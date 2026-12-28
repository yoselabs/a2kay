"""``contained_in`` names the container that owns the directory — and nothing else.

``find_node_under_path`` resolved a child's ``{parent_path}`` with
``path LIKE '<prefix>/%' LIMIT 1``. Two wrong answers come out of that:

- The child's OWN path matches its own parent prefix, so a child indexed before its
  parent got ``contained_in`` pointing at ITSELF — and it was never corrected, since
  the child's content hash does not change and no later pass re-derives it.
- Every entity directly inside the directory is a candidate, including the leaf
  companions the kernel auto-emits (``{parent_path}/timeline.md`` for every project).
  ``README.md`` won on ASCII order, not by rule, and ``LIMIT 1`` has no ``ORDER BY``.

The parent is the node DIRECTLY inside the directory whose type is a container.
Shape is declared, so it is asked rather than inferred from a filename.
"""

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
        # The timeline is itself contained in the project, not in a sibling.
        assert _containment(store, "kay://entity/timeline/alpha") == [_PARENT]


def test_the_parse_and_the_graph_name_the_same_parent(tmp_path: Path) -> None:
    """Two derivations of one fact — the file parse reads the folder, the graph binds
    after the walk — so they are pinned to agree, including when the container
    appears after its child (entity-is-fields-and-meta D4)."""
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
