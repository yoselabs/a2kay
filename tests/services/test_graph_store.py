from __future__ import annotations

from pathlib import Path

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
