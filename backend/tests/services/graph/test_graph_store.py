from __future__ import annotations

import sqlite3
import threading
from typing import TYPE_CHECKING, TypedDict

import pytest

from a2kay.core.sensitivity import FULL
from a2kay.services.graph.store import SCHEMA_VERSION, Edge, GraphStore, Node

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


class _Query(TypedDict, total=False):
    """The filters of one ``query_nodes`` call a parametrised case sends."""

    type_: str
    parent_uri: str
    backlinks_of: str
    outgoing_of: str
    where: dict[str, str]
    transitive: bool


class _Contains(TypedDict, total=False):
    transitive: bool


def _query_nodes(store: GraphStore, q: _Query, *, parent_uri: str | None = None) -> list[Node]:
    return store.query_nodes(
        type_=q.get("type_"),
        parent_uri=q.get("parent_uri", parent_uri),
        backlinks_of=q.get("backlinks_of"),
        outgoing_of=q.get("outgoing_of"),
        where=q.get("where"),
        transitive=q.get("transitive", True),
        limit=50,
    )


def _store() -> GraphStore:
    return GraphStore.open(":memory:")


def test_schema_version_initialized_on_open() -> None:
    with _store() as store:
        assert store.schema_version == SCHEMA_VERSION


def test_node_upsert_and_get() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/project/p1", type="project", id="p1", title="P1", path="Projects/p1.md"))
        node = store.get_node("kay://entity/project/p1")
        assert node is not None
        assert node.title == "P1"
        assert node.path == "Projects/p1.md"


def test_node_upsert_updates_existing() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/project/p1", type="project", id="p1", title="old"))
        store.upsert_node(Node(uri="kay://entity/project/p1", type="project", id="p1", title="new"))
        node = store.get_node("kay://entity/project/p1")
        assert node is not None
        assert node.title == "new"


def test_edge_upsert_and_backlinks() -> None:
    with _store() as store:
        a = "kay://entity/project/p1"
        b = "kay://entity/timeline/t1"
        store.upsert_node(Node(uri=a, type="project", id="p1"))
        store.upsert_node(Node(uri=b, type="timeline", id="t1"))
        store.upsert_edge(Edge(source_uri=a, edge_type="frontmatter_ref", key=b, text=b, origin="frontmatter_ref", target_uri=b))
        back = store.backlinks(b)
        assert len(back) == 1
        assert back[0].source_uri == a


def test_pending_edge_listed_under_broken_refs() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1"))
        store.upsert_edge(
            Edge(source_uri="kay://entity/note/n1", edge_type="mention", key="Globex", text="Globex", origin="wikilink"),
        )
        broken = store.broken_refs()
        assert len(broken) == 1
        assert broken[0].text == "Globex"
        assert broken[0].target_uri is None


# --- authorship marker (generic-edge-extraction D-C) -------------------------


def test_pending_bare_declared_relation_is_not_a_broken_ref() -> None:
    """A pending edge whose text was authored bare (a declared relation value, not a
    `[[wikilink]]`) is not a broken ref — it is a not-yet-created target that promotes
    on creation, never a link the author wrote and mistyped."""
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/person/1", type="person", id="1"))
        store.upsert_edge(
            Edge(source_uri="kay://entity/person/1", edge_type="employer", key="acme", text="acme", origin="frontmatter_ref"),
        )
        assert store.broken_refs() == []


def test_resolve_exact_id_returns_uri() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/org/globex", type="org", id="globex", title="Globex"))
        uri, candidates = store.resolve("globex", source_type="note")
        assert uri == "kay://entity/org/globex"
        assert candidates == []


def test_promote_pending_updates_row() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1"))
        store.upsert_edge(
            Edge(source_uri="kay://entity/note/n1", edge_type="mention", key="Globex", text="Globex", origin="wikilink"),
        )
        store.upsert_node(Node(uri="kay://entity/org/globex", type="org", id="Globex"))
        store.bind_all_pending()
        # Pending row should be gone; resolved row should exist.
        assert store.broken_refs() == []
        outgoing = store.outgoing("kay://entity/note/n1")
        assert any(e.target_uri == "kay://entity/org/globex" and e.origin == "wikilink" for e in outgoing)
        # Binding sets the target and nothing else: how it was written survives.
        promoted = next(e for e in outgoing if e.target_uri == "kay://entity/org/globex")
        assert (promoted.key, promoted.text) == ("Globex", "Globex")


def test_promote_pending_of_a_bare_ref_lands_origin_frontmatter_ref() -> None:
    """A declared-relation value written bare stays a `frontmatter_ref` edge once bound:
    `origin` is set when the edge is made and binding never changes it."""
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/person/1", type="person", id="1"))
        store.upsert_edge(
            Edge(source_uri="kay://entity/person/1", edge_type="employer", key="acme", text="acme", origin="frontmatter_ref"),
        )
        store.upsert_node(Node(uri="kay://entity/org/acme", type="org", id="acme"))
        store.bind_all_pending()
        outgoing = store.outgoing("kay://entity/person/1")
        bound = next(e for e in outgoing if e.target_uri == "kay://entity/org/acme")
        assert bound.origin == "frontmatter_ref"
        assert bound.edge_type == "employer"


def test_transaction_rolls_back_on_error() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1"))
        try:
            with store.transaction():
                store.upsert_node(Node(uri="kay://entity/note/n2", type="note", id="n2"))
                msg = "boom"
                raise RuntimeError(msg)
        except RuntimeError:
            pass
        assert store.get_node("kay://entity/note/n2") is None
        assert store.get_node("kay://entity/note/n1") is not None


def test_a_read_in_another_thread_waits_for_the_transaction_and_never_sees_half_of_it() -> None:
    """A find reads in a worker thread while a write runs on the loop (a2kay-6x01.48): one connection, so the store
    holds a lock over a transaction. A reader that did not wait would see the rolled-back node."""
    seen: list[Node | None] = []
    with _store() as store:
        reader = threading.Thread(target=lambda: seen.append(store.get_node("kay://entity/note/n2")))
        with pytest.raises(RuntimeError, match="boom"), store.transaction():
            store.upsert_node(Node(uri="kay://entity/note/n2", type="note", id="n2"))
            reader.start()
            reader.join(timeout=0.3)  # a reader with no lock returns in microseconds
            assert reader.is_alive()
            msg = "boom"
            raise RuntimeError(msg)
        reader.join()
    assert seen == [None]


def test_closing_waits_for_a_statement_in_flight(tmp_path: Path) -> None:
    """Shutdown beside a find (a2kay-6x01.48, a2kay-6x01.38): a connection closed under a running statement crashes the process."""
    in_flight, release = threading.Event(), threading.Event()
    store = GraphStore.open(tmp_path / "graph.sqlite")
    real = store._reader  # a read runs on the read connection
    assert real is not None

    class Held:
        def execute(self, sql: str, params: tuple[str | int | float | None, ...] = ()) -> object:
            in_flight.set()
            assert release.wait(10)
            return real.execute(sql, params)

        def close(self) -> None:
            real.close()

    store._reader = Held()  # type: ignore[assignment] — a stand-in that stops mid-statement
    reader = threading.Thread(target=lambda: store.get_node("kay://entity/note/n1"))
    reader.start()
    assert in_flight.wait(10)
    closer = threading.Thread(target=store.close)
    closer.start()
    closer.join(timeout=0.3)  # a close that did not wait returns at once
    assert closer.is_alive()
    release.set()
    reader.join()
    closer.join()
    with pytest.raises(sqlite3.ProgrammingError):
        store.get_node("kay://entity/note/n1")


def test_open_creates_parent_dir(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "deep" / "graph.sqlite"
    with GraphStore.open(target) as store:
        assert store.schema_version == SCHEMA_VERSION
    assert target.exists()


# --- query_nodes (lean-mcp-surface D-1) -------------------------------------


def _seed_query_fixture(store: GraphStore) -> None:
    parent = "kay://entity/project/136"
    store.upsert_node(Node(uri=parent, type="project", id="136", title="a2kay", path="Projects/136-a2kay/README.md"))
    for i in (1, 2, 3):
        child = f"kay://entity/decision/{i}"
        store.upsert_node(Node(uri=child, type="decision", id=str(i), title=f"Decision {i}", path=f"Projects/136-a2kay/decisions/{i}.md"))
        # a child → parent contained_in edge, matching the indexer's shape.
        store.upsert_edge(
            Edge(source_uri=child, edge_type="contained_in", key=parent, text=parent, origin="contained_in", target_uri=parent)
        )
    # two notes, one of which links to the project (backlink source).
    store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1", title="Note One", path="Notes/n1.md"))
    store.upsert_node(Node(uri="kay://entity/note/n2", type="note", id="n2", title="Note Two", path="Notes/n2.md"))
    store.upsert_edge(
        Edge(
            source_uri="kay://entity/note/n1",
            edge_type="frontmatter_ref",
            key=parent,
            text=parent,
            origin="frontmatter_ref",
            target_uri=parent,
        )
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        pytest.param({"type_": "decision"}, id="by-type-folds-list"),
        pytest.param({"parent_uri": "kay://entity/project/136"}, id="by-parent-folds-contains"),
    ],
)
def test_query_by_type_folds_list(kwargs: _Query) -> None:
    with _store() as store:
        _seed_query_fixture(store)
        rows = _query_nodes(store, kwargs)
        assert {n.id for n in rows} == {"1", "2", "3"}
        assert all(n.type == "decision" for n in rows)


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        # source nodes of edges into the project: the three Decisions + note n1.
        pytest.param(
            {"backlinks_of": "kay://entity/project/136"},
            {"kay://entity/decision/1", "kay://entity/decision/2", "kay://entity/decision/3", "kay://entity/note/n1"},
            id="by-backlinks-of-folds-backlinks",
        ),
        # target nodes of edges FROM decision/1 → its parent project.
        pytest.param({"outgoing_of": "kay://entity/decision/1"}, {"kay://entity/project/136"}, id="by-outgoing-of-folds-outgoing"),
        pytest.param({"where": {"title": "Note One"}}, {"kay://entity/note/n1"}, id="where-whitelisted-field-filters"),
        pytest.param({"type_": "decision", "where": {"id": "2"}}, {"kay://entity/decision/2"}, id="where-combines-with-and"),
        # generic-node-properties: an unknown key filters via node_prop and, when no node
        # carries it, matches nothing instead of raising.
        pytest.param({"where": {"secret": "x"}}, set(), id="unknown-where-field-matches-nothing"),
    ],
)
def test_query_nodes_filters_the_seeded_graph(kwargs: _Query, expected: set[str]) -> None:
    with _store() as store:
        _seed_query_fixture(store)
        rows = _query_nodes(store, kwargs)
        assert {n.uri for n in rows} == expected


def test_query_where_filters_by_generic_property() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/org/1", type="org", id="1", title="Acme", props=(("country", "Kazakhstan"),)))
        store.upsert_node(Node(uri="kay://entity/org/2", type="org", id="2", title="Zephyr", props=(("country", "Turkey"),)))
        rows = store.query_nodes(where={"country": "Kazakhstan"}, limit=50)
        assert {n.id for n in rows} == {"1"}


def test_query_where_generic_property_matches_list_member() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1", title="N", props=(("tags", "a"), ("tags", "b"))))
        assert {n.id for n in store.query_nodes(where={"tags": "b"}, limit=50)} == {"n1"}
        assert store.query_nodes(where={"tags": "z"}, limit=50) == []


def test_query_where_combines_structural_and_generic() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/org/1", type="org", id="1", title="A", props=(("country", "Turkey"),)))
        store.upsert_node(Node(uri="kay://entity/person/2", type="person", id="2", title="B", props=(("country", "Turkey"),)))
        rows = store.query_nodes(type_="org", where={"country": "Turkey"}, limit=50)
        assert {n.id for n in rows} == {"1"}


def test_props_round_trip_and_replace_all() -> None:
    with _store() as store:
        uri = "kay://entity/org/1"
        store.upsert_node(Node(uri=uri, type="org", id="1", title="A", props=(("country", "Turkey"), ("tier", "gold"))))
        assert store.props_for(uri) == {"country": ["Turkey"], "tier": ["gold"]}
        # Re-upsert with a changed prop set: replace-all, no stale rows.
        store.upsert_node(Node(uri=uri, type="org", id="1", title="A", props=(("country", "Kazakhstan"),)))
        assert store.props_for(uri) == {"country": ["Kazakhstan"]}


def test_set_prop_upserts_single_key() -> None:
    with _store() as store:
        uri = "kay://entity/statement/s1"
        store.upsert_node(Node(uri=uri, type="statement", id="s1", title="a claim"))
        store.set_prop(uri, "basis", "asserted")
        assert store.props_for(uri) == {"basis": ["asserted"]}
        store.set_prop(uri, "basis", "documented")
        assert store.props_for(uri) == {"basis": ["documented"]}


def test_delete_node_sweeps_props() -> None:
    with _store() as store:
        uri = "kay://entity/org/1"
        store.upsert_node(Node(uri=uri, type="org", id="1", title="A", props=(("country", "Turkey"),)))
        store.delete_node(uri)
        assert store.props_for(uri) == {}


def test_query_paginates_by_keyset() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        page1 = store.query_nodes(type_="decision", limit=2)
        page2 = store.query_nodes(type_="decision", limit=2, after_uri=page1[-1].uri)
        assert len(page1) == 2
        assert len(page2) == 1
        assert {n.id for n in page1} | {n.id for n in page2} == {"1", "2", "3"}


def test_a_row_inserted_before_the_cursor_does_not_shift_the_next_page() -> None:
    """What an OFFSET could not do: page 2 repeated page 1's last row and dropped
    one off the end whenever anything wrote between the two calls."""
    with _store() as store:
        _seed_query_fixture(store)
        page1 = store.query_nodes(type_="decision", limit=2)
        store.upsert_node(Node(uri="kay://entity/decision/0", type="decision", id="0", title="Zeroth"))

        page2 = store.query_nodes(type_="decision", limit=2, after_uri=page1[-1].uri)

        assert {n.id for n in page1} & {n.id for n in page2} == set()


# --- transitive containment (graph-index D-D) -------------------------------


def _seed_transitive_containment_fixture(store: GraphStore) -> tuple[str, str, str, str, str]:
    """project → stage → register → list_item, plus a decision directly under
    the stage — the shape the graph-index MODIFIED requirement (D-D) targets."""
    project = "kay://entity/project/134"
    stage = "kay://entity/stage/02-poc-pitch"
    register = "kay://entity/list/risks"
    item = "kay://entity/list_item/1"
    decision = "kay://entity/decision/1"
    store.upsert_node(Node(uri=project, type="project", id="134", title="Demo presale"))
    store.upsert_node(Node(uri=stage, type="stage", id="02-poc-pitch", title="PoC pitch"))
    store.upsert_node(Node(uri=register, type="list", id="risks", title="Risks"))
    store.upsert_node(Node(uri=item, type="list_item", id="1", title="Scope creep"))
    store.upsert_node(Node(uri=decision, type="decision", id="1", title="Scope"))
    store.upsert_edge(
        Edge(source_uri=stage, edge_type="contained_in", key=project, text=project, origin="contained_in", target_uri=project)
    )
    store.upsert_edge(Edge(source_uri=register, edge_type="contained_in", key=stage, text=stage, origin="contained_in", target_uri=stage))
    store.upsert_edge(
        Edge(source_uri=item, edge_type="contained_in", key=register, text=register, origin="contained_in", target_uri=register)
    )
    store.upsert_edge(Edge(source_uri=decision, edge_type="contained_in", key=stage, text=stage, origin="contained_in", target_uri=stage))
    return project, stage, register, item, decision


_LEVELS = ("project", "stage", "list", "item", "decision")


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        pytest.param({}, {"stage", "decision", "list", "item"}, id="transitive-by-default-rolls-up-through-a-stage"),
        pytest.param({"transitive": False}, {"stage"}, id="one-level-mode-returns-only-direct-children"),
    ],
)
def test_contains_transitive_by_default_rolls_up_through_a_stage(kwargs: _Contains, expected: set[str]) -> None:
    with _store() as store:
        uris = dict(zip(_LEVELS, _seed_transitive_containment_fixture(store), strict=True))
        rows = store.contains(uris["project"], transitive=kwargs.get("transitive", True))
        assert {n.uri for n in rows} == {uris[name] for name in expected}


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        pytest.param({}, {"stage", "list", "item", "decision"}, id="transitive-by-default-matches-contains"),
        pytest.param({"transitive": False}, {"stage"}, id="one-level-opt-out"),
        pytest.param({"type_": "list_item"}, {"item"}, id="transitive-combines-with-type-filter"),
    ],
)
def test_query_nodes_parent_transitive_by_default_matches_contains(kwargs: _Query, expected: set[str]) -> None:
    with _store() as store:
        uris = dict(zip(_LEVELS, _seed_transitive_containment_fixture(store), strict=True))
        rows = _query_nodes(store, kwargs, parent_uri=uris["project"])
        assert {n.uri for n in rows} == {uris[name] for name in expected}


# --- queue: the projection_pending column (ADR 0054) -------------------------


def test_pending_lists_the_entities_with_an_attachment_waiting_for_its_projection() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/doc/1", type="doc", id="1", projection_pending=True))
        store.upsert_node(Node(uri="kay://entity/doc/2", type="doc", id="2"))
        assert store.pending() == ["kay://entity/doc/1"]
        # Re-upserted once its projections are written: out of the queue.
        store.upsert_node(Node(uri="kay://entity/doc/1", type="doc", id="1"))
        assert store.pending() == []
        node = store.get_node("kay://entity/doc/2")
        assert node is not None
        assert node.projection_pending is False


# --- derived nodes (reify-statements) -----------------------------------------


def test_derived_node_round_trips() -> None:
    with _store() as store:
        store.upsert_node(
            Node(uri="kay://entity/statement/abc", type="statement", id="abc", title="a claim", derived_from="kay://entity/org/1")
        )
        node = store.get_node("kay://entity/statement/abc")
        assert node is not None
        assert node.derived_from == "kay://entity/org/1"
        assert node.title == "a claim"


def test_delete_derived_from_removes_nodes_and_their_edges() -> None:
    with _store() as store:
        subj = "kay://entity/org/1"
        stmt = "kay://entity/statement/abc"
        store.upsert_node(Node(uri=subj, type="org", id="1", title="Acme"))
        store.upsert_node(Node(uri=stmt, type="statement", id="abc", title="a claim", derived_from=subj))
        store.upsert_edge(Edge(source_uri=subj, edge_type="statements", key=stmt, text=stmt, origin="derived", target_uri=stmt))
        store.upsert_edge(Edge(source_uri=stmt, edge_type="link", key=subj, text=subj, origin="frontmatter_ref", target_uri=subj))

        store.delete_derived_from(subj)

        assert store.get_node(stmt) is None
        # The statement's outgoing edge is gone; the subject's own `statements` edge is
        # not touched here (the indexer clears it via delete_edges_from).
        assert store.outgoing(stmt) == []
        assert store.get_node(subj) is not None


def test_resolve_skips_derived_nodes() -> None:
    with _store() as store:
        # A file-backed org and a derived statement whose title collides with it.
        store.upsert_node(Node(uri="kay://entity/org/1", type="org", id="1", title="Acme"))
        store.upsert_node(
            Node(uri="kay://entity/statement/abc", type="statement", id="abc", title="Acme", derived_from="kay://entity/org/1")
        )
        uri, candidates = store.resolve("Acme", source_type="unknown")
        assert uri == "kay://entity/org/1"
        assert candidates == []


# --- schema version: another one is a rebuild, not a ladder (sqlite-graph-and-logs D4) ---


def test_another_schema_version_is_emptied_for_a_rebuild(tmp_path: Path) -> None:
    """graph-index "Upgrading the graph re-derives every entity once": nothing stored
    under an older shape survives, and the next index pass derives every entity again."""
    db = tmp_path / "graph.sqlite"
    with GraphStore.open(db) as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1", content_hash="abc123"))
        store.upsert_edge(Edge(source_uri="kay://entity/note/n1", edge_type="has_statement", key="x", text="x", origin="derived"))
        store.connection().execute("UPDATE schema_meta SET schema_version = 13")

    with GraphStore.open(db) as store:
        assert store.schema_version == SCHEMA_VERSION
        assert store.all_nodes(visibility=FULL) == []
        assert store.edge_count() == 0


def test_a_graph_file_of_the_current_version_gains_an_index_a_later_build_added(tmp_path: Path) -> None:
    # The create dedupe asks for one fingerprint of one kind; its index is made on every open, outside the version
    # rule, so a file written before the index existed answers fast without the rebuild a version bump costs.
    db = tmp_path / "graph.sqlite"
    with GraphStore.open(db) as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1", content_hash="abc123"))
        store.connection().execute("DROP INDEX node_by_create_fp")
    with GraphStore.open(db) as store:
        names = {r[0] for r in store.connection().execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        assert "node_by_create_fp" in names
        assert store.get_node("kay://entity/note/n1") is not None  # and nothing was emptied


def test_a_current_graph_is_left_alone(tmp_path: Path) -> None:
    db = tmp_path / "graph.sqlite"
    with GraphStore.open(db) as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1", content_hash="def456"))
    with GraphStore.open(db) as store:
        node = store.get_node("kay://entity/note/n1")
        assert node is not None
        assert node.content_hash == "def456"


# --- reads do not queue behind a write (the owner UI waited 26-38 s behind the indexer) ---------------------------------


def _node(n: int) -> Node:
    return Node(uri=f"kay://entity/note/{n}", type="note", id=str(n), title=f"Note {n}")


def _in_thread[T](fn: Callable[[], T]) -> T:
    """Run ``fn`` on another thread and return its result; a call still waiting after 5 s is the failure."""
    out: list[T] = []
    worker = threading.Thread(target=lambda: out.append(fn()))
    worker.start()
    worker.join(timeout=5)
    assert not worker.is_alive(), "the read is waiting behind the write"
    return out[0]


def test_a_read_on_another_thread_does_not_wait_for_a_write_in_flight(tmp_path: Path) -> None:
    with GraphStore.open(tmp_path / "graph.db") as store:
        store.upsert_node(_node(1))
        with store.transaction():
            store.upsert_node(_node(2))
            # The write holds the store; the read still answers, and sees the graph from before it.
            assert _in_thread(lambda: store.get_node("kay://entity/note/1")) is not None
            assert _in_thread(lambda: store.get_node("kay://entity/note/2")) is None
        assert _in_thread(lambda: store.get_node("kay://entity/note/2")) is not None


def test_a_read_on_another_thread_does_not_wait_for_a_held_exclusive_section(tmp_path: Path) -> None:
    with GraphStore.open(tmp_path / "graph.db") as store:
        store.upsert_node(_node(1))
        with store.exclusive():
            assert _in_thread(lambda: store.query_nodes(type_="note", limit=10))


def test_the_writer_reads_its_own_unsaved_write(tmp_path: Path) -> None:
    with GraphStore.open(tmp_path / "graph.db") as store, store.transaction():
        store.upsert_node(_node(7))
        assert store.get_node("kay://entity/note/7") is not None
        assert [n.id for n in store.query_nodes(type_="note", limit=10)] == ["7"]


def test_a_write_unit_is_seen_whole_and_keeps_what_it_did_when_it_raises(tmp_path: Path) -> None:
    with GraphStore.open(tmp_path / "graph.db") as store:
        with pytest.raises(RuntimeError, match="boom"), store.write_unit():
            store.upsert_node(_node(1))
            assert _in_thread(lambda: store.get_node("kay://entity/note/1")) is None  # not seen half-done
            msg = "boom"
            raise RuntimeError(msg)
        assert _in_thread(lambda: store.get_node("kay://entity/note/1")) is not None  # kept: the next pass finishes the rest


# --- a hub's links are looked up by the hub, not tested against every node (Triage-style 30 s on a 1,600-link person) ---


def _plan_of(store: GraphStore, ask: Callable[[], object]) -> list[str]:
    """The query plan of the last statement ``ask`` ran, as SQLite words it."""
    assert store._reader is not None
    seen: list[str] = []
    store._reader.set_trace_callback(seen.append)
    ask()
    store._reader.set_trace_callback(None)
    statement = next(s for s in reversed(seen) if s.lstrip().upper().startswith("SELECT") and "FROM node n" in s)
    return [str(row[3]) for row in store._reader.execute("EXPLAIN QUERY PLAN " + statement)]


@pytest.mark.parametrize(
    "ask",
    [
        lambda s: s.query_nodes(backlinks_of="kay://entity/person/h", limit=5),
        lambda s: s.query_nodes(outgoing_of="kay://entity/person/h", limit=5),
        lambda s: s.query_nodes(parent_uri="kay://entity/person/h", transitive=False, limit=5),
    ],
    ids=["backlinks", "outgoing", "children"],
)
def test_a_nodes_linked_to_one_entity_are_found_from_its_edges_not_by_asking_every_node(
    tmp_path: Path, ask: Callable[[GraphStore], object]
) -> None:
    with GraphStore.open(tmp_path / "graph.db") as store:
        store.upsert_node(_node(1))
        plan = _plan_of(store, lambda: ask(store))
        assert not any("node_by_eff" in step for step in plan), plan  # no pass over every node to test each against the edges
        assert any("sqlite_autoindex_node" in step for step in plan), plan  # the nodes the edges name are fetched by uri
