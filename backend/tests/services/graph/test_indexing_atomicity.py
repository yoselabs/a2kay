"""A crash mid-derivation leaves the prior derived state, not half of it.

The indexer re-derives an entity by deleting what it derived last time and
emitting it again — ``delete_edges_from`` then ``_index_edges_for`` in pass 2, and
``delete_derived_from`` then the statement upserts in pass 1. On autocommit the
DELETE lands on its own, so a failure between the two left the entity with ZERO
edges and nothing ever noticed: the next ``changed_only`` run reads an unchanged
content hash and skips the file forever.

``GraphStore.transaction()` already existed; its only caller was a test.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, IdSpec
from a2kay.core.sensitivity import FULL
from a2kay.services.graph import indexer as graph_indexer
from a2kay.services.graph.indexer import index_vault
from a2kay.services.graph.store import GraphStore
from tests.services.graph.test_derivation_equivalence import _snapshot

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.services.graph.inline_index import InlineItem
    from a2kay.services.graph.store import GraphWrites


class _CrashError(RuntimeError):
    """The crash — anything that can happen between the delete and the re-emit."""


def _schemas() -> dict[str, EntityType]:
    return {"note": EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf")}


def _write(vault: Path, slug: str, body: str) -> None:
    path = vault / "Notes" / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nid: {slug}\ntype: note\n---\n{body}", encoding="utf-8")


def test_a_crash_between_delete_and_re_emit_keeps_the_prior_edges(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    schemas = _schemas()
    _write(tmp_path, "a", "links to [[note/b]]\n")
    _write(tmp_path, "b", "the target\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        before = store.outgoing("kay://entity/note/a")
        assert before, "precondition: note/a has an edge to index"

        # Touch the file so `changed_only` re-derives it, then fail the re-emit.
        _write(tmp_path, "a", "links to [[note/b]] and says more\n")
        monkeypatch.setattr(graph_indexer, "_index_edges_for", lambda *a, **k: (_ for _ in ()).throw(_CrashError()))
        with pytest.raises(_CrashError):
            index_vault(tmp_path, schemas, store, changed_only=True)

        after = store.outgoing("kay://entity/note/a")
        assert [(e.edge_type, e.target_uri) for e in after] == [(e.edge_type, e.target_uri) for e in before], (
            "the delete committed on its own and the re-emit never ran"
        )


def test_a_scoped_call_that_fails_midway_leaves_none_of_its_files_and_the_next_call_makes_them_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A call that names its files is one unit: nodes, stamps and edges of every file go in together or not at all. Half
    # of it would leave a node with its new content hash and the old edges, and `changed_only` never revisits that.
    schemas = _schemas()
    _write(tmp_path, "a", "links to [[note/b]]\n")
    _write(tmp_path, "b", "the target\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        before = (store.get_node("kay://entity/note/a"), store.outgoing("kay://entity/note/a"), store.all_nodes(visibility=FULL))
        _write(tmp_path, "a", "links to [[note/b]] and [[note/c]]\n")
        _write(tmp_path, "c", "new\n")
        _write(tmp_path, "d", "new too\n")
        real = graph_indexer._index_edges_for
        seen: list[str] = []

        def fail_on_the_last(
            uri: str, fm: dict[str, object], body: str, items: list[InlineItem], schema: EntityType | None, *, store: GraphWrites
        ) -> int:
            seen.append(uri)
            if len(seen) == 3:
                raise _CrashError
            return real(uri, fm, body, items, schema, store=store)

        monkeypatch.setattr(graph_indexer, "_index_edges_for", fail_on_the_last)
        paths = ["Notes/a.md", "Notes/c.md", "Notes/d.md"]
        with pytest.raises(_CrashError):
            index_vault(tmp_path, schemas, store, changed_only=True, paths=paths)

        assert (store.get_node("kay://entity/note/a"), store.outgoing("kay://entity/note/a"), store.all_nodes(visibility=FULL)) == before
        monkeypatch.setattr(graph_indexer, "_index_edges_for", real)
        # What the failed call noted (nodes it upserted and rolled back) must not trip a pass over other files.
        index_vault(tmp_path, schemas, store, changed_only=True, paths=["Notes/b.md"])
        assert store.get_node("kay://entity/note/c") is None
        index_vault(tmp_path, schemas, store, changed_only=True, paths=paths)
        with GraphStore.open(":memory:") as fresh:
            index_vault(tmp_path, schemas, fresh)
            assert _snapshot(store) == _snapshot(fresh)
