from __future__ import annotations

from typing import TYPE_CHECKING

import duckdb

from a2kay.services.graph_store import SCHEMA_VERSION, Edge, GraphStore, Node

if TYPE_CHECKING:
    from pathlib import Path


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
        store.upsert_edge(Edge(source_uri=a, target_uri=b, edge_type="frontmatter_ref", origin="frontmatter_ref"))
        back = store.backlinks(b)
        assert len(back) == 1
        assert back[0].source_uri == a


def test_pending_edge_listed_under_broken_refs() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1"))
        store.upsert_edge(
            Edge(
                source_uri="kay://entity/note/n1",
                target_uri=None,
                edge_type="mention",
                origin="pending",
                target_name_text="Globex",
                authored="wikilink",
            ),
        )
        broken = store.broken_refs()
        assert len(broken) == 1
        assert broken[0].target_name_text == "Globex"
        assert broken[0].origin == "pending"


# --- authorship marker (generic-edge-extraction D-C) -------------------------


def test_pending_bare_declared_relation_is_not_a_broken_ref() -> None:
    """A pending edge whose text was authored bare (a declared relation value, not a
    `[[wikilink]]`) is not a broken ref — it is a not-yet-created target that promotes
    on creation, never a link the author wrote and mistyped."""
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/person/1", type="person", id="1"))
        store.upsert_edge(
            Edge(
                source_uri="kay://entity/person/1",
                target_uri=None,
                edge_type="employer",
                origin="pending",
                target_name_text="acme",
                authored="ref",
            ),
        )
        assert store.broken_refs() == []


def test_authored_defaults_to_null_when_unset() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1"))
        store.upsert_edge(
            Edge(source_uri="kay://entity/note/n1", target_uri=None, edge_type="mention", origin="pending", target_name_text="x"),
        )
        rows = store._conn.execute("SELECT authored FROM edge WHERE source_uri = ?", ["kay://entity/note/n1"]).fetchall()
        assert rows == [(None,)]


def _seed_v9_db_without_authored(path: Path) -> None:
    """Build a graph DB at schema v9 with no ``authored`` edge column, one bound and
    one pending edge — the shape the v9→v10 migration must preserve."""
    conn = duckdb.connect(str(path))
    conn.execute("CREATE TABLE schema_meta (schema_version INTEGER PRIMARY KEY)")
    conn.execute("INSERT INTO schema_meta (schema_version) VALUES (9)")
    conn.execute(
        """
        CREATE TABLE node (
            uri TEXT PRIMARY KEY, type TEXT NOT NULL, id TEXT NOT NULL,
            title TEXT, path TEXT, content_hash TEXT, projection_status TEXT, derived_from TEXT
        )
        """,
    )
    conn.execute(
        """
        CREATE TABLE edge (
            source_uri TEXT NOT NULL, target_uri TEXT, edge_type TEXT NOT NULL,
            origin TEXT NOT NULL, source_span TEXT, confidence REAL DEFAULT 1.0,
            target_name_text TEXT,
            UNIQUE (source_uri, edge_type, target_uri, target_name_text)
        )
        """,
    )
    conn.execute("INSERT INTO node VALUES ('kay://entity/note/n1', 'note', 'n1', 'N1', 'Notes/n1.md', NULL, NULL, NULL)")
    conn.execute(
        "INSERT INTO edge (source_uri, target_uri, edge_type, origin, target_name_text) "
        "VALUES ('kay://entity/note/n1', NULL, 'wikilink', 'pending', 'globex')",
    )
    conn.close()


def test_v9_index_migrates_authored_column_in_place(tmp_path: Path) -> None:
    """Opening a pre-v10 DB adds ``authored`` in place (existing pending rows default
    to 'wikilink', preserving today's genuine broken refs), no rebuild."""
    db = tmp_path / "graph.duckdb"
    _seed_v9_db_without_authored(db)

    with GraphStore.open(db) as store:
        assert store.schema_version == SCHEMA_VERSION == 14
        cols = {r[1] for r in store._conn.execute("PRAGMA table_info('edge')").fetchall()}
        assert "authored" in cols
        broken = store.broken_refs()
        assert len(broken) == 1
        assert broken[0].target_name_text == "globex"


def test_v12_index_gains_declared_columns_and_is_forced_to_re_derive(tmp_path: Path) -> None:
    """The v12→v13 migration clears ``content_hash`` so the next index pass re-derives.

    Every other guarded ADD COLUMN here leaves existing rows NULL, because NULL is a real
    value for those columns. For ``declared_id``/``declared_type`` it is not: NULL means
    "the file declared none", so leaving it would make an un-migrated row indistinguishable
    from a file with no ``id:`` — and `validate_vault` would report zero mismatches on an
    upgraded vault rather than failing. Boot re-indexes with ``changed_only=True``, and a
    NULL content_hash is what makes every node count as changed.
    """
    db = tmp_path / "graph.duckdb"
    _seed_v9_db_without_authored(db)  # a node row carrying neither declared column
    duckdb.connect(str(db)).execute("UPDATE node SET content_hash = 'abc123'").close()

    with GraphStore.open(db) as store:
        assert store.schema_version == SCHEMA_VERSION
        cols = {r[1] for r in store._conn.execute("PRAGMA table_info('node')").fetchall()}
        assert {"declared_id", "declared_type"} <= cols
        node = store.get_node("kay://entity/note/n1")
        assert node is not None
        assert node.declared_id is None
        assert node.content_hash is None, "a stale hash would let changed_only skip the re-derive"


def test_resolve_exact_id_returns_uri() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/company/globex", type="company", id="globex", title="Globex"))
        uri, candidates = store.resolve("globex", source_type="note")
        assert uri == "kay://entity/company/globex"
        assert candidates == []


def test_resolve_returns_candidates_when_ambiguous() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/company/globex", type="company", id="globex"))
        store.upsert_node(Node(uri="kay://entity/tool/globex-cli", type="tool", id="globex-cli", title="globex"))
        uri, candidates = store.resolve("globex", source_type="note")
        assert uri is None
        assert len(candidates) == 2


def test_promote_pending_updates_row() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1"))
        store.upsert_edge(
            Edge(
                source_uri="kay://entity/note/n1",
                target_uri=None,
                edge_type="mention",
                origin="pending",
                target_name_text="Globex",
                authored="wikilink",
            ),
        )
        store.upsert_node(Node(uri="kay://entity/company/globex", type="company", id="Globex"))
        store.bind_all_pending()
        # Pending row should be gone; resolved row should exist.
        assert store.broken_refs() == []
        outgoing = store.outgoing("kay://entity/note/n1")
        assert any(e.target_uri == "kay://entity/company/globex" and e.origin == "wikilink" for e in outgoing)
        # authorship survives the pending→bound promotion (generic-edge-extraction D-C).
        promoted = next(e for e in outgoing if e.target_uri == "kay://entity/company/globex")
        assert promoted.authored == "wikilink"


def test_promote_pending_of_a_bare_ref_lands_origin_frontmatter_ref() -> None:
    """A declared-relation value authored bare (`authored='ref'`) promotes to a bound
    `frontmatter_ref` edge, not `wikilink` — the CASE in the binding keys off
    authorship, not `edge_type`, since edge_type is now the relation name."""
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/person/1", type="person", id="1"))
        store.upsert_edge(
            Edge(
                source_uri="kay://entity/person/1",
                target_uri=None,
                edge_type="employer",
                origin="pending",
                target_name_text="acme",
                authored="ref",
            ),
        )
        store.upsert_node(Node(uri="kay://entity/company/acme", type="company", id="acme"))
        store.bind_all_pending()
        outgoing = store.outgoing("kay://entity/person/1")
        bound = next(e for e in outgoing if e.target_uri == "kay://entity/company/acme")
        assert bound.origin == "frontmatter_ref"
        assert bound.edge_type == "employer"
        assert bound.authored == "ref"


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


def test_open_creates_parent_dir(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "deep" / "graph.duckdb"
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
        store.upsert_edge(Edge(source_uri=child, target_uri=parent, edge_type="contained_in", origin="contained_in"))
    # two notes, one of which links to the project (backlink source).
    store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1", title="Note One", path="Notes/n1.md"))
    store.upsert_node(Node(uri="kay://entity/note/n2", type="note", id="n2", title="Note Two", path="Notes/n2.md"))
    store.upsert_edge(Edge(source_uri="kay://entity/note/n1", target_uri=parent, edge_type="frontmatter_ref", origin="frontmatter_ref"))


def test_query_by_type_folds_list() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        rows = store.query_nodes(type_="decision", limit=50)
        assert {n.id for n in rows} == {"1", "2", "3"}
        assert all(n.type == "decision" for n in rows)


def test_query_by_parent_folds_contains() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        rows = store.query_nodes(parent_uri="kay://entity/project/136", limit=50)
        assert {n.id for n in rows} == {"1", "2", "3"}
        assert all(n.type == "decision" for n in rows)


def test_query_by_backlinks_of_folds_backlinks() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        rows = store.query_nodes(backlinks_of="kay://entity/project/136", limit=50)
        # source nodes of edges into the project: the three Decisions + note n1.
        assert {n.uri for n in rows} == {
            "kay://entity/decision/1",
            "kay://entity/decision/2",
            "kay://entity/decision/3",
            "kay://entity/note/n1",
        }


def test_query_by_outgoing_of_folds_outgoing() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        # target nodes of edges FROM decision/1 → its parent project.
        rows = store.query_nodes(outgoing_of="kay://entity/decision/1", limit=50)
        assert {n.uri for n in rows} == {"kay://entity/project/136"}


def test_query_where_whitelisted_field_filters() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        rows = store.query_nodes(where={"title": "Note One"}, limit=50)
        assert {n.uri for n in rows} == {"kay://entity/note/n1"}


def test_query_where_combines_with_and() -> None:
    with _store() as store:
        _seed_query_fixture(store)
        rows = store.query_nodes(type_="decision", where={"id": "2"}, limit=50)
        assert {n.uri for n in rows} == {"kay://entity/decision/2"}


def test_query_unknown_where_field_matches_nothing() -> None:
    """generic-node-properties: an unknown key filters via node_prop and, when no node
    carries it, matches nothing instead of raising."""
    with _store() as store:
        _seed_query_fixture(store)
        rows = store.query_nodes(where={"secret": "x"}, limit=50)
        assert rows == []


def test_query_where_filters_by_generic_property() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/company/1", type="company", id="1", title="Acme", props=(("country", "Kazakhstan"),)))
        store.upsert_node(Node(uri="kay://entity/company/2", type="company", id="2", title="Zephyr", props=(("country", "Turkey"),)))
        rows = store.query_nodes(where={"country": "Kazakhstan"}, limit=50)
        assert {n.id for n in rows} == {"1"}


def test_query_where_generic_property_matches_list_member() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1", title="N", props=(("tags", "a"), ("tags", "b"))))
        assert {n.id for n in store.query_nodes(where={"tags": "b"}, limit=50)} == {"n1"}
        assert store.query_nodes(where={"tags": "z"}, limit=50) == []


def test_query_where_combines_structural_and_generic() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/company/1", type="company", id="1", title="A", props=(("country", "Turkey"),)))
        store.upsert_node(Node(uri="kay://entity/person/2", type="person", id="2", title="B", props=(("country", "Turkey"),)))
        rows = store.query_nodes(type_="company", where={"country": "Turkey"}, limit=50)
        assert {n.id for n in rows} == {"1"}


def test_props_round_trip_and_replace_all() -> None:
    with _store() as store:
        uri = "kay://entity/company/1"
        store.upsert_node(Node(uri=uri, type="company", id="1", title="A", props=(("country", "Turkey"), ("tier", "gold"))))
        assert store.props_for(uri) == {"country": ["Turkey"], "tier": ["gold"]}
        # Re-upsert with a changed prop set: replace-all, no stale rows.
        store.upsert_node(Node(uri=uri, type="company", id="1", title="A", props=(("country", "Kazakhstan"),)))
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
        uri = "kay://entity/company/1"
        store.upsert_node(Node(uri=uri, type="company", id="1", title="A", props=(("country", "Turkey"),)))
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
    """project → stage → register → register_item, plus a decision directly under
    the stage — the shape the graph-index MODIFIED requirement (D-D) targets."""
    project = "kay://entity/project/134"
    stage = "kay://entity/stage/02-poc-pitch"
    register = "kay://entity/register/risks"
    item = "kay://entity/register_item/1"
    decision = "kay://entity/decision/1"
    store.upsert_node(Node(uri=project, type="project", id="134", title="Globex Analytics presale"))
    store.upsert_node(Node(uri=stage, type="stage", id="02-poc-pitch", title="PoC pitch"))
    store.upsert_node(Node(uri=register, type="register", id="risks", title="Risks"))
    store.upsert_node(Node(uri=item, type="register_item", id="1", title="Scope creep"))
    store.upsert_node(Node(uri=decision, type="decision", id="1", title="Scope"))
    store.upsert_edge(Edge(source_uri=stage, target_uri=project, edge_type="contained_in", origin="contained_in"))
    store.upsert_edge(Edge(source_uri=register, target_uri=stage, edge_type="contained_in", origin="contained_in"))
    store.upsert_edge(Edge(source_uri=item, target_uri=register, edge_type="contained_in", origin="contained_in"))
    store.upsert_edge(Edge(source_uri=decision, target_uri=stage, edge_type="contained_in", origin="contained_in"))
    return project, stage, register, item, decision


def test_contains_transitive_by_default_rolls_up_through_a_stage() -> None:
    with _store() as store:
        project, stage, _register, _item, decision = _seed_transitive_containment_fixture(store)
        rows = store.contains(project)
        assert {n.uri for n in rows} == {stage, decision, "kay://entity/register/risks", "kay://entity/register_item/1"}


def test_contains_one_level_mode_returns_only_direct_children() -> None:
    with _store() as store:
        project, stage, _register, _item, _decision = _seed_transitive_containment_fixture(store)
        rows = store.contains(project, transitive=False)
        assert {n.uri for n in rows} == {stage}


def test_contains_transitive_reaches_three_level_register_item() -> None:
    with _store() as store:
        project, _stage, _register, item, _decision = _seed_transitive_containment_fixture(store)
        rows = store.contains(project)
        assert item in {n.uri for n in rows}


def test_query_nodes_parent_transitive_by_default_matches_contains() -> None:
    with _store() as store:
        project, stage, register, item, decision = _seed_transitive_containment_fixture(store)
        rows = store.query_nodes(parent_uri=project, limit=50)
        assert {n.uri for n in rows} == {stage, register, item, decision}


def test_query_nodes_parent_one_level_opt_out() -> None:
    with _store() as store:
        project, stage, _register, _item, _decision = _seed_transitive_containment_fixture(store)
        rows = store.query_nodes(parent_uri=project, transitive=False, limit=50)
        assert {n.uri for n in rows} == {stage}


def test_query_nodes_parent_transitive_combines_with_type_filter() -> None:
    with _store() as store:
        project, _stage, _register, item, _decision = _seed_transitive_containment_fixture(store)
        rows = store.query_nodes(parent_uri=project, type_="register_item", limit=50)
        assert {n.uri for n in rows} == {item}


# --- migration: edge_kind → edge_type (okf-type-rename, v3 → v4) -------------


def _seed_legacy_edge_kind_db(path: Path) -> None:
    """Build a graph DB carrying the pre-rename ``edge_kind`` column at schema v3."""
    conn = duckdb.connect(str(path))
    conn.execute("CREATE TABLE schema_meta (schema_version INTEGER PRIMARY KEY)")
    conn.execute("INSERT INTO schema_meta (schema_version) VALUES (3)")
    conn.execute(
        """
        CREATE TABLE node (
            uri TEXT PRIMARY KEY, entity_type TEXT NOT NULL, id TEXT NOT NULL,
            title TEXT, path TEXT, content_hash TEXT
        )
        """,
    )
    conn.execute(
        """
        CREATE TABLE edge (
            source_uri TEXT NOT NULL, target_uri TEXT, edge_kind TEXT NOT NULL,
            origin TEXT NOT NULL, source_span TEXT, confidence REAL DEFAULT 1.0,
            target_name_text TEXT,
            UNIQUE (source_uri, edge_kind, target_uri, target_name_text)
        )
        """,
    )
    conn.execute("INSERT INTO node VALUES ('kay://entity/project/p1', 'project', 'p1', 'P1', 'Projects/p1.md', NULL)")
    conn.execute("INSERT INTO node VALUES ('kay://entity/timeline/t1', 'timeline', 't1', 'T1', 'Projects/t1.md', NULL)")
    conn.execute(
        "INSERT INTO edge (source_uri, target_uri, edge_kind, origin) "
        "VALUES ('kay://entity/timeline/t1', 'kay://entity/project/p1', 'contained_in', 'contained_in')",
    )
    conn.close()


def test_legacy_edge_kind_column_migrates_in_place_to_edge_type(tmp_path: Path) -> None:
    """Opening a legacy DB renames ``edge_kind`` → ``edge_type`` (and the node
    ``entity_type`` → ``type``) in place, no rebuild: the pre-existing rows survive,
    columns are renamed, and the version bumps to the current SCHEMA_VERSION."""
    db = tmp_path / "graph.duckdb"
    _seed_legacy_edge_kind_db(db)

    with GraphStore.open(db) as store:
        assert store.schema_version == SCHEMA_VERSION == 14
        cols = {r[1] for r in store._conn.execute("PRAGMA table_info('edge')").fetchall()}
        assert "edge_type" in cols
        assert "edge_kind" not in cols
        # Node/edge counts are identical to the pre-migration seed (in-place, no rebuild).
        assert len(store.all_nodes()) == 2
        back = store.backlinks("kay://entity/project/p1")
        assert len(back) == 1
        assert back[0].edge_type == "contained_in"


# --- migration: node entity_type → type (type-identifier-convention, v4 → v5) -


def _seed_legacy_entity_type_node_db(path: Path) -> None:
    """Build a graph DB at schema v4 carrying the pre-rename node ``entity_type`` column."""
    conn = duckdb.connect(str(path))
    conn.execute("CREATE TABLE schema_meta (schema_version INTEGER PRIMARY KEY)")
    conn.execute("INSERT INTO schema_meta (schema_version) VALUES (4)")
    conn.execute(
        """
        CREATE TABLE node (
            uri TEXT PRIMARY KEY, entity_type TEXT NOT NULL, id TEXT NOT NULL,
            title TEXT, path TEXT, content_hash TEXT
        )
        """,
    )
    conn.execute(
        """
        CREATE TABLE edge (
            source_uri TEXT NOT NULL, target_uri TEXT, edge_type TEXT NOT NULL,
            origin TEXT NOT NULL, source_span TEXT, confidence REAL DEFAULT 1.0,
            target_name_text TEXT,
            UNIQUE (source_uri, edge_type, target_uri, target_name_text)
        )
        """,
    )
    conn.execute("INSERT INTO node VALUES ('kay://entity/project/p1', 'project', 'p1', 'P1', 'Projects/p1.md', NULL)")
    conn.execute("INSERT INTO node VALUES ('kay://entity/timeline/t1', 'timeline', 't1', 'T1', 'Projects/t1.md', NULL)")
    conn.execute(
        "INSERT INTO edge (source_uri, target_uri, edge_type, origin) "
        "VALUES ('kay://entity/timeline/t1', 'kay://entity/project/p1', 'contained_in', 'contained_in')",
    )
    conn.close()


def test_legacy_entity_type_column_migrates_in_place_to_type(tmp_path: Path) -> None:
    """Opening a v4 DB renames the node ``entity_type`` → ``type`` column in place
    (no rebuild): the pre-existing rows survive with the same node/edge counts, the
    column is renamed, and the version bumps to the current SCHEMA_VERSION."""
    db = tmp_path / "graph.duckdb"
    _seed_legacy_entity_type_node_db(db)

    with GraphStore.open(db) as store:
        assert store.schema_version == SCHEMA_VERSION == 14
        cols = {r[1] for r in store._conn.execute("PRAGMA table_info('node')").fetchall()}
        assert "type" in cols
        assert "entity_type" not in cols
        # Node/edge counts identical to the pre-migration seed (in-place, no rebuild).
        nodes = store.all_nodes()
        assert len(nodes) == 2
        assert {n.type for n in nodes} == {"project", "timeline"}
        back = store.backlinks("kay://entity/project/p1")
        assert len(back) == 1


# --- migration + queue: projection_status column (v5 → v6) -------------------


def test_projection_status_indexed_and_queryable() -> None:
    with _store() as store:
        store.upsert_node(
            Node(uri="kay://entity/artifact/1", type="artifact", id="1", title="Deck", path="Artifacts/1.md", projection_status="pending"),
        )
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1", title="N", path="Notes/n1.md"))
        rows = store.query_nodes(where={"projection_status": "pending"}, limit=50)
        assert {n.uri for n in rows} == {"kay://entity/artifact/1"}
        assert rows[0].projection_status == "pending"


def test_projection_status_query_reflects_completion() -> None:
    with _store() as store:
        store.upsert_node(
            Node(uri="kay://entity/artifact/1", type="artifact", id="1", path="Artifacts/1.md", projection_status="pending"),
        )
        assert len(store.query_nodes(where={"projection_status": "pending"}, limit=50)) == 1
        # Re-upsert as done → no longer in the pending queue.
        store.upsert_node(
            Node(uri="kay://entity/artifact/1", type="artifact", id="1", path="Artifacts/1.md", projection_status="done"),
        )
        assert store.query_nodes(where={"projection_status": "pending"}, limit=50) == []


def test_pending_lists_pending_uris() -> None:
    with _store() as store:
        store.upsert_node(Node(uri="kay://entity/artifact/1", type="artifact", id="1", projection_status="pending"))
        store.upsert_node(Node(uri="kay://entity/artifact/2", type="artifact", id="2", projection_status="done"))
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1"))
        assert store.pending() == ["kay://entity/artifact/1"]


def _seed_v5_db_without_projection_status(path: Path) -> None:
    """Build a graph DB at schema v5 with no ``projection_status`` node column."""
    conn = duckdb.connect(str(path))
    conn.execute("CREATE TABLE schema_meta (schema_version INTEGER PRIMARY KEY)")
    conn.execute("INSERT INTO schema_meta (schema_version) VALUES (5)")
    conn.execute(
        """
        CREATE TABLE node (
            uri TEXT PRIMARY KEY, type TEXT NOT NULL, id TEXT NOT NULL,
            title TEXT, path TEXT, content_hash TEXT
        )
        """,
    )
    conn.execute(
        """
        CREATE TABLE edge (
            source_uri TEXT NOT NULL, target_uri TEXT, edge_type TEXT NOT NULL,
            origin TEXT NOT NULL, source_span TEXT, confidence REAL DEFAULT 1.0,
            target_name_text TEXT,
            UNIQUE (source_uri, edge_type, target_uri, target_name_text)
        )
        """,
    )
    conn.execute("INSERT INTO node VALUES ('kay://entity/project/p1', 'project', 'p1', 'P1', 'Projects/p1.md', NULL)")
    conn.close()


def test_v5_index_migrates_projection_status_in_place(tmp_path: Path) -> None:
    """Opening a pre-v6 DB adds ``projection_status`` in place (existing rows null),
    no rebuild: pre-existing rows survive and the version bumps to current."""
    db = tmp_path / "graph.duckdb"
    _seed_v5_db_without_projection_status(db)

    with GraphStore.open(db) as store:
        assert store.schema_version == SCHEMA_VERSION == 14
        cols = {r[1] for r in store._conn.execute("PRAGMA table_info('node')").fetchall()}
        assert "projection_status" in cols
        nodes = store.all_nodes()
        assert len(nodes) == 1
        # The pre-existing row is present with a null status (not projecting).
        assert nodes[0].projection_status is None


# --- derived nodes (reify-statements) -----------------------------------------


def _seed_v7_db_without_derived_from(path: Path) -> None:
    """Build a graph DB at schema v7 with no ``derived_from`` node column."""
    conn = duckdb.connect(str(path))
    conn.execute("CREATE TABLE schema_meta (schema_version INTEGER PRIMARY KEY)")
    conn.execute("INSERT INTO schema_meta (schema_version) VALUES (7)")
    conn.execute(
        """
        CREATE TABLE node (
            uri TEXT PRIMARY KEY, type TEXT NOT NULL, id TEXT NOT NULL,
            title TEXT, path TEXT, content_hash TEXT, projection_status TEXT
        )
        """,
    )
    conn.execute("INSERT INTO node VALUES ('kay://entity/project/p1', 'project', 'p1', 'P1', 'Projects/p1.md', NULL, NULL)")
    conn.close()


def test_v7_index_migrates_derived_from_in_place(tmp_path: Path) -> None:
    """Opening a pre-v8 DB adds ``derived_from`` in place (existing rows null), no rebuild."""
    db = tmp_path / "graph.duckdb"
    _seed_v7_db_without_derived_from(db)
    with GraphStore.open(db) as store:
        assert store.schema_version == SCHEMA_VERSION == 14
        cols = {r[1] for r in store._conn.execute("PRAGMA table_info('node')").fetchall()}
        assert "derived_from" in cols
        nodes = store.all_nodes()
        assert len(nodes) == 1
        assert nodes[0].derived_from is None


def test_derived_node_round_trips() -> None:
    with _store() as store:
        store.upsert_node(
            Node(uri="kay://entity/statement/abc", type="statement", id="abc", title="a claim", derived_from="kay://entity/company/1")
        )
        node = store.get_node("kay://entity/statement/abc")
        assert node is not None
        assert node.derived_from == "kay://entity/company/1"
        assert node.title == "a claim"


def test_delete_derived_from_removes_nodes_and_their_edges() -> None:
    with _store() as store:
        subj = "kay://entity/company/1"
        stmt = "kay://entity/statement/abc"
        store.upsert_node(Node(uri=subj, type="company", id="1", title="Acme"))
        store.upsert_node(Node(uri=stmt, type="statement", id="abc", title="a claim", derived_from=subj))
        store.upsert_edge(Edge(source_uri=subj, target_uri=stmt, edge_type="has_statement", origin="derived"))
        store.upsert_edge(Edge(source_uri=stmt, target_uri=subj, edge_type="about", origin="frontmatter_ref"))

        store.delete_derived_from(subj)

        assert store.get_node(stmt) is None
        # The statement's outgoing edge is gone; the subject-owned has_statement edge is
        # not touched here (the indexer clears it via delete_edges_from).
        assert store.outgoing(stmt) == []
        assert store.get_node(subj) is not None


def test_resolve_skips_derived_nodes() -> None:
    with _store() as store:
        # A file-backed company and a derived statement whose title collides with it.
        store.upsert_node(Node(uri="kay://entity/company/1", type="company", id="1", title="Acme"))
        store.upsert_node(
            Node(uri="kay://entity/statement/abc", type="statement", id="abc", title="Acme", derived_from="kay://entity/company/1")
        )
        uri, candidates = store.resolve("Acme", source_type="unknown")
        assert uri == "kay://entity/company/1"
        assert candidates == []


def test_v13_index_is_forced_to_re_derive(tmp_path: Path) -> None:
    """ADR 0038 renamed edges after their fields and dropped the stored `basis`. The new
    names come from each vault's ontology, so the migration cannot rewrite the rows; it
    clears ``content_hash`` so the next incremental pass re-derives every entity."""
    db = tmp_path / "graph.duckdb"
    with GraphStore.open(db) as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1", content_hash="abc123"))
        store._conn.execute("UPDATE schema_meta SET schema_version = 13")

    with GraphStore.open(db) as store:
        assert store.schema_version == SCHEMA_VERSION
        node = store.get_node("kay://entity/note/n1")
        assert node is not None
        assert node.content_hash is None

    with GraphStore.open(db) as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", type="note", id="n1", content_hash="def456"))
    with GraphStore.open(db) as store:  # a current index is left alone
        node = store.get_node("kay://entity/note/n1")
        assert node is not None
        assert node.content_hash == "def456"
