"""``upsert_edge`` twice with the same edge is once — including a bound one.

The statement said ``ON CONFLICT (source_uri, edge_type, target_uri,
target_name_text)``. A BOUND edge has ``target_name_text`` NULL, and SQL counts
NULLs as distinct in a UNIQUE constraint, so the clause never fired for the common
case: the second call inserted a second row. Verified against DuckDB directly, not
assumed.

It was never a live bug, for a reason that is itself the risk:
``graph_indexer.index_vault`` calls ``delete_edges_from(uri)`` before re-emitting a
node's edges, so reindex idempotency came from the DELETE and not from the upsert.
``a2kay-i7v`` stops extraction from deleting first, which turns this from latent
into live on the day it lands — which is why it goes first.

The docstring at the top of ``graph_store`` claimed the key was
``PRIMARY KEY (source_uri, edge_type, COALESCE(target_uri, ''),
COALESCE(target_name_text, ''))``. The DDL has a plain UNIQUE with no COALESCE, so
the docstring described an intent the schema never implemented.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType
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
    base: dict[str, object] = {"source_uri": _SRC, "target_uri": _TGT, "edge_type": "mention", "origin": "wikilink", "authored": "wikilink"}
    return Edge(**{**base, **over})  # type: ignore[arg-type]


def _pending(**over: object) -> Edge:
    base: dict[str, object] = {
        "source_uri": _SRC,
        "target_uri": None,
        "edge_type": "mention",
        "origin": "pending",
        "target_name_text": "Robin",
        "authored": "wikilink",
    }
    return Edge(**{**base, **over})  # type: ignore[arg-type]


@pytest.mark.parametrize("make", [_bound, _pending], ids=["bound", "pending"])
def test_upserting_the_same_edge_twice_yields_one_row(make) -> None:
    with _store() as store:
        store.upsert_edge(make())
        store.upsert_edge(make())
        assert store.edge_count() == 1


@pytest.mark.parametrize("make", [_bound, _pending], ids=["bound", "pending"])
def test_the_second_upsert_refreshes_the_mutable_columns(make) -> None:
    with _store() as store:
        store.upsert_edge(make(confidence=0.5, source_span="first", origin="pending"))
        store.upsert_edge(make(confidence=0.9, source_span="second"))
        edges = store.outgoing(_SRC) or store.pending_edges()
        assert len(edges) == 1
        # The column is REAL (float32), so compare as one.
        assert edges[0].confidence == pytest.approx(0.9, abs=1e-6)
        assert edges[0].source_span == "second"


def test_a_different_edge_type_is_a_different_edge() -> None:
    """Identity still separates what should be separate — the dedupe must not
    collapse two genuinely different claims about the same pair."""
    with _store() as store:
        store.upsert_edge(_bound(edge_type="mention"))
        store.upsert_edge(_bound(edge_type="employer"))
        assert store.edge_count() == 2


def test_a_bound_edge_and_a_pending_one_are_different_edges() -> None:
    with _store() as store:
        store.upsert_edge(_bound())
        store.upsert_edge(_pending())
        assert store.edge_count() == 2


def test_re_emitting_a_nodes_edges_without_deleting_first_adds_nothing(tmp_path: Path) -> None:
    """The property `a2kay-i7v` will depend on.

    Today `index_vault` deletes a node's edges before re-emitting them, so running it
    twice is idempotent whatever `upsert_edge` does. This drives the re-emit WITHOUT
    the delete, which is the shape extraction moves to once resolution leaves it.
    """
    schemas = {"note": EntityType(name="note", file_pattern="Notes/{slug}.md")}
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
