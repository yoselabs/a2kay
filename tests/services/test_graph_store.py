from __future__ import annotations

from pathlib import Path

import pytest

from a2kay.core.typed_errors import ValidationError
from a2kay.services.graph_store import SCHEMA_VERSION, Edge, GraphStore, Node


def _store() -> GraphStore:
    return GraphStore.open(":memory:")


def test_schema_version_initialized_on_open() -> None:
    with _store() as store:
        assert store.schema_version == SCHEMA_VERSION


def test_node_upsert_and_get() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/project/p1", kind="project", id="p1", title="P1", path="Projects/p1.md"))
        node = store.get_node("kay://entity/project/p1")
        assert node is not None
        assert node.title == "P1"
        assert node.path == "Projects/p1.md"


def test_node_upsert_updates_existing() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/project/p1", kind="project", id="p1", title="old"))
        store.upsert_node(Node(uri="kay://entity/project/p1", kind="project", id="p1", title="new"))
        node = store.get_node("kay://entity/project/p1")
        assert node is not None
        assert node.title == "new"


def test_edge_upsert_and_backlinks() -> None:
    with _store() as store:
        a = "kay://entity/project/p1"
        b = "kay://entity/timeline/t1"
        store.upsert_node(Node(uri=a, kind="project", id="p1"))
        store.upsert_node(Node(uri=b, kind="timeline", id="t1"))
        store.upsert_edge(Edge(source_uri=a, target_uri=b, edge_kind="frontmatter_ref", origin="frontmatter_ref"))
        back = store.backlinks(b)
        assert len(back) == 1
        assert back[0].source_uri == a


def test_pending_edge_listed_under_broken_refs() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", kind="note", id="n1"))
        store.upsert_edge(
            Edge(
                source_uri="kay://entity/note/n1",
                target_uri=None,
                edge_kind="wikilink",
                origin="pending",
                target_name_text="Globex",
            ),
        )
        broken = store.broken_refs()
        assert len(broken) == 1
        assert broken[0].target_name_text == "Globex"
        assert broken[0].origin == "pending"


def test_resolve_exact_id_returns_uri() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/company/globex", kind="company", id="globex", title="Globex"))
        uri, candidates = store.resolve("globex", source_kind="note")
        assert uri == "kay://entity/company/globex"
        assert candidates == []


def test_resolve_returns_candidates_when_ambiguous() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/company/globex", kind="company", id="globex"))
        store.upsert_node(Node(uri="kay://entity/tool/globex-cli", kind="tool", id="globex-cli", title="globex"))
        uri, candidates = store.resolve("globex", source_kind="note")
        assert uri is None
        assert len(candidates) == 2


def test_promote_pending_updates_row() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", kind="note", id="n1"))
        store.upsert_edge(
            Edge(
                source_uri="kay://entity/note/n1",
                target_uri=None,
                edge_kind="wikilink",
                origin="pending",
                target_name_text="Globex",
            ),
        )
        store.upsert_node(Node(uri="kay://entity/company/globex", kind="company", id="Globex"))
        store.promote_pending("kay://entity/note/n1", "Globex", "kay://entity/company/globex")
        # Pending row should be gone; resolved row should exist.
        assert store.broken_refs() == []
        outgoing = store.outgoing("kay://entity/note/n1")
        assert any(e.target_uri == "kay://entity/company/globex" and e.origin == "wikilink" for e in outgoing)


def test_transaction_rolls_back_on_error() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", kind="note", id="n1"))
        try:
            with store.transaction():
                store.upsert_node(Node(uri="kay://entity/note/n2", kind="note", id="n2"))
                raise RuntimeError("boom")
        except RuntimeError:
            pass
        assert store.get_node("kay://entity/note/n2") is None
        assert store.get_node("kay://entity/note/n1") is not None


def test_open_creates_parent_dir(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "deep" / "graph.duckdb"
    with GraphStore.open(target) as store:
        assert store.schema_version == SCHEMA_VERSION
    assert target.exists()


# --- query_nodes (lean-mcp-surface D-1) -------------------------------------


def _seed_query_fixture(store: GraphStore) -> None:
    parent = "kay://entity/project/136"
    store.upsert_node(Node(uri=parent, kind="project", id="136", title="a2kay", path="Projects/136-a2kay/README.md"))
    for i in (1, 2, 3):
        child = f"kay://entity/adr/{i}"
        store.upsert_node(Node(uri=child, kind="adr", id=str(i), title=f"ADR {i}", path=f"Projects/136-a2kay/adr/{i}.md"))
        # a child → parent contained_in edge, matching the indexer's shape.
        store.upsert_edge(Edge(source_uri=child, target_uri=parent, edge_kind="contained_in", origin="contained_in"))
    # two notes, one of which links to the project (backlink source).
    store.upsert_node(Node(uri="kay://entity/note/n1", kind="note", id="n1", title="Note One", path="Notes/n1.md"))
    store.upsert_node(Node(uri="kay://entity/note/n2", kind="note", id="n2", title="Note Two", path="Notes/n2.md"))
    store.upsert_edge(Edge(source_uri="kay://entity/note/n1", target_uri=parent, edge_kind="frontmatter_ref", origin="frontmatter_ref"))


def test_query_by_kind_folds_list() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        rows = store.query_nodes(kind="adr", limit=50, offset=0)
        assert {n.id for n in rows} == {"1", "2", "3"}
        assert all(n.kind == "adr" for n in rows)


def test_query_by_parent_folds_contains() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        rows = store.query_nodes(parent_uri="kay://entity/project/136", limit=50, offset=0)
        assert {n.id for n in rows} == {"1", "2", "3"}
        assert all(n.kind == "adr" for n in rows)


def test_query_by_backlinks_of_folds_backlinks() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        rows = store.query_nodes(backlinks_of="kay://entity/project/136", limit=50, offset=0)
        # source nodes of edges into the project: the three ADRs + note n1.
        assert {n.uri for n in rows} == {
            "kay://entity/adr/1",
            "kay://entity/adr/2",
            "kay://entity/adr/3",
            "kay://entity/note/n1",
        }


def test_query_by_outgoing_of_folds_outgoing() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        # target nodes of edges FROM adr/1 → its parent project.
        rows = store.query_nodes(outgoing_of="kay://entity/adr/1", limit=50, offset=0)
        assert {n.uri for n in rows} == {"kay://entity/project/136"}


def test_query_where_whitelisted_field_filters() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        rows = store.query_nodes(where={"title": "Note One"}, limit=50, offset=0)
        assert {n.uri for n in rows} == {"kay://entity/note/n1"}


def test_query_where_combines_with_and() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        rows = store.query_nodes(kind="adr", where={"id": "2"}, limit=50, offset=0)
        assert {n.uri for n in rows} == {"kay://entity/adr/2"}


def test_query_unknown_where_field_raises() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        with pytest.raises(ValidationError) as exc:
            store.query_nodes(where={"secret": "x"}, limit=50, offset=0)
        assert exc.value.details["reason"] == "unknown_filter_field"


def test_query_paginates_via_limit_offset() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        page1 = store.query_nodes(kind="adr", limit=2, offset=0)
        page2 = store.query_nodes(kind="adr", limit=2, offset=2)
        assert len(page1) == 2
        assert len(page2) == 1
        assert {n.id for n in page1} | {n.id for n in page2} == {"1", "2", "3"}
