"""``upsert_edge`` twice with the same reference is once (edge-lifecycle).

Identity is ``(source_uri, edge_type, key)`` with every part set, so the UNIQUE
constraint is exact and ``ON CONFLICT`` finds the row. The old identity put
``target_uri`` and ``target_name_text`` in the key, one of them always NULL, and SQL
counts NULLs as distinct — so a second upsert inserted a second row, and binding two
spellings of one target produced two identical edges.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, IdSpec
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import Edge, GraphStore, Node

if TYPE_CHECKING:
    from pathlib import Path

_SRC = "kay://entity/note/n1"
_TGT = "kay://entity/person/robin"


def _store() -> GraphStore:
    store = GraphStore.open(":memory:")
    store.upsert_node(Node(uri=_SRC, type="note", id="n1", title="N1"))
    store.upsert_node(Node(uri=_TGT, type="person", id="robin", title="Robin"))
    return store


def _bound(**over: object) -> Edge:
    base: dict[str, object] = {
        "source_uri": _SRC,
        "edge_type": "mention",
        "key": "Robin",
        "text": "Robin",
        "origin": "wikilink",
        "target_uri": _TGT,
    }
    return Edge(**{**base, **over})  # type: ignore[arg-type]


def _pending(**over: object) -> Edge:
    return _bound(target_uri=None, **over)


@pytest.mark.parametrize("make", [_bound, _pending], ids=["bound", "pending"])
def test_upserting_the_same_edge_twice_yields_one_row(make) -> None:
    with _store() as store:
        store.upsert_edge(make())
        store.upsert_edge(make())
        assert store.edge_count() == 1


def test_the_first_place_a_name_was_written_is_kept() -> None:
    with _store() as store:
        store.upsert_edge(_pending(source_span="10"))
        store.upsert_edge(_pending(source_span="42"))
        (edge,) = store.outgoing(_SRC)
        assert edge.source_span == "10"


def test_a_waiting_emit_does_not_unbind_a_bound_row() -> None:
    with _store() as store:
        store.upsert_edge(_bound())
        store.upsert_edge(_pending())
        (edge,) = store.outgoing(_SRC)
        assert edge.target_uri == _TGT


@pytest.mark.parametrize(
    ("first", "second"),
    [
        # Identity still separates what should be separate — the dedupe must not
        # collapse two genuinely different claims about the same pair.
        pytest.param({"edge_type": "mention"}, {"edge_type": "employer"}, id="a-different-edge-type-is-a-different-edge"),
        pytest.param({}, {"key": "Robin Vale", "text": "Robin Vale"}, id="two-spellings-of-one-target-are-two-rows"),
    ],
)
def test_a_different_identity_is_a_different_edge(first: dict[str, object], second: dict[str, object]) -> None:
    with _store() as store:
        store.upsert_edge(_bound(**first))
        store.upsert_edge(_bound(**second))
        assert store.edge_count() == 2


def test_re_emitting_a_nodes_edges_without_deleting_first_adds_nothing(tmp_path: Path) -> None:
    """The property `a2kay-i7v` will depend on.

    Today `index_vault` deletes a node's edges before re-emitting them, so running it
    twice is idempotent whatever `upsert_edge` does. This drives the re-emit WITHOUT
    the delete, which is the shape extraction moves to once resolution leaves it.
    """
    schemas = {"note": EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf")}
    notes = tmp_path / "Notes"
    notes.mkdir(parents=True)
    (notes / "a.md").write_text("---\nid: a\ntype: note\n---\nlinks to [[note/b]] twice? [[note/b]]\n")
    (notes / "b.md").write_text("---\nid: b\ntype: note\n---\nthe target\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        before = store.edge_count()
        assert before, "precondition: there are edges to re-emit"

        # No delete_edges_from — every edge goes back through upsert_edge as-is.
        for edge in [e for uri in ("kay://entity/note/a", "kay://entity/note/b") for e in store.outgoing(uri)]:
            store.upsert_edge(edge)

        assert store.edge_count() == before
