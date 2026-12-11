"""The graph store's SQL where SQLite and DuckDB differ (sqlite-graph-and-logs D2, D3).

Each test pins one statement that had to change dialect: a bare ``CAST`` turning ``P095``
into 0, ASCII-only ``lower``, a list parameter, the binding ``UPDATE … FROM``, a time
read back as text.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from a2kay.core.sensitivity import FULL
from a2kay.services.graph.store import Edge, GraphStore, Node, Predicate, Prop, Sort


def _at(day: int) -> datetime:
    return datetime(2026, 7, day)  # noqa: DTZ001 — the graph stores naive UTC on purpose


def _task(store: GraphStore, n: int, due: int | None) -> None:
    props: tuple[Prop, ...] = ()
    if due is not None:
        props = (Prop("due", f"2026-07-{due:02d}", t_lo=_at(due), t_hi=_at(due) + timedelta(days=1)),)
    store.upsert_node(Node(uri=f"kay://entity/task/{n}", type="task", id=str(n), title=f"Task {n}", props=props))


def test_max_numeric_id_ignores_ids_that_are_not_numbers() -> None:
    with GraphStore.open(":memory:") as store:
        for id_ in ("7", "12", "P095", "morgan", "3a"):
            store.upsert_node(Node(uri=f"kay://entity/project/{id_}", type="project", id=id_))
        assert store.max_numeric_id("project") == 12
        assert store.max_numeric_id("person") == 0


def test_a_name_matches_whatever_its_case_beyond_ascii() -> None:
    with GraphStore.open(":memory:") as store:
        store.upsert_node(Node(uri="kay://entity/org/1", type="org", id="1", title="Ärztekammer Zephyr"))
        assert [n.uri for n in store.nodes_named("ärztekammer zephyr", visibility=FULL)] == ["kay://entity/org/1"]
        assert [n.uri for n in store.nodes_prefixed("ÄRZTE", visibility=FULL)] == ["kay://entity/org/1"]


def test_a_long_within_list_binds_as_one_parameter() -> None:
    with GraphStore.open(":memory:") as store:
        for n in range(50):
            _task(store, n, None)
        within = [f"kay://entity/task/{n}" for n in range(0, 40_000, 2)]
        rows, total = store.query_page(type_="task", sort=Sort("uri", "column"), limit=100, within=within, visibility=FULL)
        assert total == 25
        assert len(rows) == 25
        assert len(store.nodes_at_uris(within, visibility=FULL)) == 25
        assert store.child_counts(within, visibility=FULL) == {}


def test_a_time_sort_reads_back_datetimes_and_resumes_by_keyset() -> None:
    """graph-index "A time sort reads back a datetime"."""
    with GraphStore.open(":memory:") as store:
        for n, due in ((1, 15), (2, 1), (3, None), (4, 1), (5, 9)):
            _task(store, n, due)
        sort = Sort("due", "time")
        first, total = store.query_page(type_="task", sort=sort, limit=2, visibility=FULL)
        assert total == 5
        assert [(node.id, value) for node, value in first] == [("2", _at(1)), ("4", _at(1))]
        last_node, last_value = first[-1]
        rest, _ = store.query_page(type_="task", sort=sort, limit=10, after=(last_value, last_node.uri), visibility=FULL)
        assert [(node.id, value) for node, value in rest] == [("5", _at(9)), ("1", _at(15)), ("3", None)]
        down, _ = store.query_page(type_="task", sort=Sort("due", "time", descending=True), limit=10, visibility=FULL)
        assert [node.id for node, _ in down] == ["1", "5", "2", "4", "3"]


def test_a_time_predicate_compares_in_time_order() -> None:
    with GraphStore.open(":memory:") as store:
        for n, due in ((1, 15), (2, 1), (3, None), (5, 9)):
            _task(store, n, due)
        after = Predicate("due", ">=", "time", (_at(9), _at(10)))
        rows, total = store.query_page(type_="task", predicates=[after], sort=Sort("uri", "column"), limit=10, visibility=FULL)
        assert total == 2
        assert sorted(node.id for node, _ in rows) == ["1", "5"]
        on = Predicate("due", "=", "time", (_at(1), _at(2)))
        assert store.match_uris(type_="task", predicates=[on], visibility=FULL) == {"kay://entity/task/2"}


def test_when_columns_read_back_as_datetimes() -> None:
    with GraphStore.open(":memory:") as store:
        store.upsert_node(
            Node(uri="kay://entity/conversation/1", type="conversation", id="1", when_lo=_at(3), when_hi=_at(4), when_source="started_at")
        )
        node = store.get_node("kay://entity/conversation/1")
        assert node is not None
        assert (node.when_lo, node.when_hi) == (_at(3), _at(4))
        assert store.created_with("conversation", "fp") == []


def test_binding_counts_the_rows_it_bound() -> None:
    with GraphStore.open(":memory:") as store:
        store.upsert_node(Node(uri="kay://entity/note/1", type="note", id="1"))
        store.upsert_node(Node(uri="kay://entity/note/2", type="note", id="2"))
        for src in ("1", "2"):
            store.upsert_edge(Edge(source_uri=f"kay://entity/note/{src}", edge_type="mention", key="Acme", text="Acme", origin="wikilink"))
        store.upsert_node(Node(uri="kay://entity/org/acme", type="org", id="acme", title="Acme"))
        assert store.bind_all_pending() == 2
        assert store.pending_edges() == []


def _written(
    store: GraphStore, kind: str, id_: str, *, created: str | None = None, updated: str | None = None, due: int | None = None
) -> None:
    """A node as the indexer files it: its write stamps as props, and its kind's own time (``due``) as ``when_lo``."""
    props = tuple(Prop(key, value) for key, value in (("created", created), ("updated", updated)) if value is not None)
    store.upsert_node(Node(uri=f"kay://entity/{kind}/{id_}", type=kind, id=id_, props=props, when_lo=_at(due) if due is not None else None))


def test_activity_counts_each_kind_and_buckets_the_last_write_by_day_and_month_never_by_the_kinds_own_time() -> None:
    with GraphStore.open(":memory:") as store:
        _written(store, "call", "a", created="2026-07-03T08:00:00Z", due=25)  # `due` is no write: it is a later day
        _written(store, "call", "b", created="2026-07-01T08:00:00Z", updated="2026-07-03T23:30:00Z")  # the last write wins
        _written(store, "call", "c", created="2026-07-20T09:00:00Z")
        _written(store, "note", "d", updated="2026-07-03T00:00:00Z")
        _written(store, "note", "old", created="2025-01-05T09:00:00Z")
        _written(store, "note", "unstamped", due=9)
        seen = store.activity(since="2026-07-01", today="2026-07-31", visibility=FULL)
        assert seen.kinds == {"call": 3, "note": 3}
        assert seen.days == {"2026-07-03": {"call": 2, "note": 1}, "2026-07-20": {"call": 1}}  # the year's days, not the old one
        assert seen.months == {"2025-01": {"note": 1}, "2026-07": {"call": 3, "note": 1}}  # every month there is


def test_activity_counts_a_stamp_after_today_on_today_and_drops_no_write() -> None:
    with GraphStore.open(":memory:") as store:
        _written(store, "call", "ahead", created="2026-07-05T09:00:00Z", updated="2026-08-09T09:00:00Z")
        _written(store, "call", "now", updated="2026-07-10T09:00:00Z")
        seen = store.activity(since="2026-07-01", today="2026-07-10", visibility=FULL)
        assert seen.days == {"2026-07-10": {"call": 2}}
        assert seen.months == {"2026-07": {"call": 2}}


def test_kind_links_count_references_between_kinds_and_roll_inline_items_up_to_their_file() -> None:
    def link(source: str, target: str, key: str) -> Edge:
        return Edge(source_uri=source, edge_type="mention", key=key, text=key, origin="wikilink", target_uri=target)

    with GraphStore.open(":memory:") as store:
        for kind, id_ in [("call", "a"), ("call", "b"), ("project", "p"), ("project", "q")]:
            store.upsert_node(Node(uri=f"kay://entity/{kind}/{id_}", type=kind, id=id_))
        store.upsert_node(Node(uri="kay://entity/item/1", type="item", id="1", derived_from="kay://entity/call/b"))
        store.upsert_edge(link("kay://entity/call/a", "kay://entity/project/p", "p"))
        store.upsert_edge(link("kay://entity/call/a", "kay://entity/project/q", "q"))
        store.upsert_edge(link("kay://entity/item/1", "kay://entity/project/p", "p"))  # an item in call b is call b's
        store.upsert_edge(link("kay://entity/project/p", "kay://entity/project/q", "q"))  # within one kind
        store.upsert_edge(link("kay://entity/call/a", "kay://entity/nowhere/x", "x"))  # a dangling reference is no link
        assert store.kind_links(visibility=FULL) == {("call", "project"): 3, ("project", "project"): 1}


def _overview_vault(store: GraphStore) -> None:
    def link(source: str, target: str, key: str, edge_type: str = "mention") -> Edge:
        return Edge(source_uri=source, edge_type=edge_type, key=key, text=key, origin="wikilink", target_uri=target)

    nodes = [("call", "a", 3), ("call", "b", 20), ("project", "p", 5), ("project", "q", 6), ("note", "n", 7), ("note", "alone", 8)]
    for kind, id_, day in nodes:
        store.upsert_node(Node(uri=f"kay://entity/{kind}/{id_}", type=kind, id=id_, title=id_.upper(), when_lo=_at(day)))
    store.upsert_node(Node(uri="kay://entity/item/1", type="item", id="1", derived_from="kay://entity/call/b"))
    store.upsert_edge(link("kay://entity/call/a", "kay://entity/project/p", "p"))
    store.upsert_edge(link("kay://entity/item/1", "kay://entity/project/p", "p"))  # an item in call b is call b's
    store.upsert_edge(link("kay://entity/call/a", "kay://entity/project/q", "q"))
    store.upsert_edge(link("kay://entity/note/n", "kay://entity/project/p", "p"))
    store.upsert_edge(link("kay://entity/call/a", "kay://entity/project/p", "p2", "contained_in"))  # structure, not a reference
    store.upsert_edge(link("kay://entity/call/a", "kay://entity/nowhere/x", "x"))  # dangling


def test_overview_is_the_most_linked_file_entities_and_the_references_among_them() -> None:
    with GraphStore.open(":memory:") as store:
        _overview_vault(store)
        seen = store.overview(kinds=None, since=None, until=None, min_degree=1, limit=10, visibility=FULL)
        assert [(n.uri, n.degree) for n in seen.nodes] == [
            ("kay://entity/project/p", 3),
            ("kay://entity/call/a", 2),
            ("kay://entity/call/b", 1),
            ("kay://entity/note/n", 1),
            ("kay://entity/project/q", 1),
        ]  # the lone note has no link; the item counted for its call; contained_in and a dangling reference are not links
        assert sorted(seen.edges) == [
            ("kay://entity/call/a", "kay://entity/project/p", "mention"),
            ("kay://entity/call/a", "kay://entity/project/q", "mention"),
            ("kay://entity/call/b", "kay://entity/project/p", "mention"),
            ("kay://entity/note/n", "kay://entity/project/p", "mention"),
        ]
        assert seen.truncated is False


def test_overview_says_on_which_day_each_entity_happened_and_is_silent_for_an_undated_one() -> None:
    with GraphStore.open(":memory:") as store:
        _overview_vault(store)
        store.upsert_node(Node(uri="kay://entity/note/undated", type="note", id="undated", title="U"))
        store.upsert_edge(
            Edge(
                source_uri="kay://entity/note/undated",
                edge_type="mention",
                key="p",
                text="p",
                origin="wikilink",
                target_uri="kay://entity/project/p",
            )
        )
        seen = store.overview(kinds=None, since=None, until=None, min_degree=1, limit=10, visibility=FULL)
        days = {n.uri: n.when for n in seen.nodes}
        assert days["kay://entity/call/a"] == _at(3).date().isoformat()
        assert days["kay://entity/project/p"] == _at(5).date().isoformat()
        assert days["kay://entity/note/undated"] is None


def test_overview_filters_by_kind_window_and_degree_and_is_capped() -> None:
    with GraphStore.open(":memory:") as store:
        _overview_vault(store)
        by_kind = store.overview(kinds=["call", "project"], since=None, until=None, min_degree=1, limit=10, visibility=FULL)
        assert {n.uri.split("/")[3] for n in by_kind.nodes} == {"call", "project"}
        assert all("note" not in a + b for a, b, _ in by_kind.edges)  # an edge needs both ends in view
        windowed = store.overview(kinds=None, since="2026-07-05", until="2026-07-07", min_degree=1, limit=10, visibility=FULL)
        assert sorted(n.uri for n in windowed.nodes) == ["kay://entity/note/n", "kay://entity/project/p", "kay://entity/project/q"]
        busy = store.overview(kinds=None, since=None, until=None, min_degree=2, limit=10, visibility=FULL)
        assert [n.uri for n in busy.nodes] == ["kay://entity/project/p", "kay://entity/call/a"]
        capped = store.overview(kinds=None, since=None, until=None, min_degree=1, limit=2, visibility=FULL)
        assert [n.uri for n in capped.nodes] == ["kay://entity/project/p", "kay://entity/call/a"]
        assert capped.truncated is True


def test_kind_links_as_of_a_day_count_only_links_between_entities_that_already_existed() -> None:
    with GraphStore.open(":memory:") as store:
        _overview_vault(store)  # call a day 3, call b day 20, project p day 5, q day 6, note n day 7
        assert store.kind_links(visibility=FULL, until="2026-07-06") == {
            ("call", "project"): 3
        }  # a→p, a→q and a's containment; b and n are not there yet
        assert store.kind_links(visibility=FULL, until="2026-06-01") == {}  # before anything
        assert sum(store.kind_links(visibility=FULL).values()) == 5  # with no day: all of it


def test_kind_alone_counts_file_entities_with_no_link_at_all_per_kind() -> None:
    with GraphStore.open(":memory:") as store:
        _overview_vault(store)
        assert store.kind_alone(visibility=FULL) == {"note": 1}  # the lone note; every call and project links, the item counting for call b
        assert store.kind_alone(visibility=FULL, until="2026-07-06") == {}  # a, p and q are all there is, and they link
        assert store.kind_alone(visibility=FULL, until="2026-07-08") == {"note": 1}  # the lone note arrives on day 8


def test_recent_nodes_keep_the_days_between_since_and_until() -> None:
    """graph_recent since/until: both inclusive, by the day of the ``updated`` stamp; no stamp, no match."""
    with GraphStore.open(":memory:") as store:
        for n, stamp in (
            (1, "2026-07-01T23:59:59Z"),
            (2, "2026-07-02T00:00:00Z"),
            (3, "2026-07-02T18:30:00Z"),
            (4, "2026-07-03T00:00:01Z"),
            (5, None),
        ):
            props = (Prop("updated", stamp),) if stamp else ()
            store.upsert_node(Node(uri=f"kay://entity/task/{n}", type="task", id=str(n), title=f"Task {n}", props=props))

        def ids(**days: str) -> list[str]:
            return [node.id for node, _, _ in store.recent_nodes(limit=10, visibility=FULL, **days)]

        assert ids() == ["4", "3", "2", "1", "5"]
        assert ids(since="2026-07-02", until="2026-07-02") == ["3", "2"]
        assert ids(since="2026-07-03") == ["4"]
        assert ids(until="2026-07-01") == ["1"]
