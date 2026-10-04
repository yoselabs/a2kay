"""`graph.query` over a typed index: order, ranges, partial dates, `when`, `total`, a
query-bound cursor, and loud refusals (02-time-and-order, 04-loud-closed-world).

Every byte lands under `tmp_path`; every name is a fictional stand-in.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

import duckdb
import pytest

from a2kay.core import cursor as cursor_codec
from a2kay.core.typed_errors import A2KayError, UnknownTypeError
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.graph_store import SCHEMA_VERSION, GraphStore
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.wire.models import QueryPage


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphRouter, GraphStore]:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    return entity, GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root), v.graph


def _capture(entity: EntityRouter, n: int, **fields: Any) -> None:
    run(entity.create(type_="capture", id_=str(n), slug=f"c{n}", frontmatter={"title": f"Capture {n}", **fields}))


def _call(entity: EntityRouter, slug: str, recorded_at: str, **fields: Any) -> None:
    # A call is named by its start time; the id only has to be unique here.
    id_ = f"2026-07-01_10-00-{ord(slug[0]) % 60:02d}Z"
    run(entity.create(type_="call", id_=id_, frontmatter={"title": f"Call {slug}", "recorded_at": recorded_at, **fields}))


def _ids(page: QueryPage) -> list[str]:
    return [it.id for it in page.items]


def _query(graph: GraphRouter, **kwargs: Any) -> QueryPage:
    return run(graph.query(**kwargs))


# --- the typed index ----------------------------------------------------------


def test_a_declared_field_is_indexed_typed(tmp_path: Path) -> None:
    entity, _, store = _setup(tmp_path)
    _call(entity, "kickoff", "2026-07-09T13:00:00+03:00", duration_sec=1800, strength="asserted")
    sql = "SELECT key, num, t_lo FROM node_prop WHERE node_uri LIKE 'kay://entity/call/%'"
    rows = {key: (num, t_lo) for key, num, t_lo in store.connection().execute(sql).fetchall()}
    assert rows["recorded_at"] == (None, datetime(2026, 7, 9, 10))  # noqa: DTZ001 — naive UTC
    assert rows["duration_sec"][0] == 1800
    assert rows["strength"][0] == 1  # felt < asserted: the rank, so a range can compare it
    assert rows["created"][1] is not None  # the store's own stamps are times too


def test_when_is_the_kinds_time_field_else_created(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    _capture(entity, 1, arrived_at="2026-07-02T09:00:00Z")
    _capture(entity, 2)
    rows = {it.id: it for it in _query(graph, type_="capture").items}
    assert rows["1"].when == "2026-07-02T09:00:00Z"
    assert rows["1"].when_source is None  # a real domain time says nothing more
    assert rows["2"].when is not None
    assert rows["2"].when_source == "created"  # a fallback says so


# --- order --------------------------------------------------------------------


def test_order_by_when_both_ways(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    for n, day in [(1, "2026-07-20"), (2, "2026-06-01"), (3, "2026-07-03")]:
        _capture(entity, n, arrived_at=f"{day}T09:00:00Z")
    assert _ids(_query(graph, type_="capture", order="when")) == ["2", "3", "1"]
    assert _ids(_query(graph, type_="capture", order="-when")) == ["1", "3", "2"]


def test_order_by_an_int_field_is_numeric_not_text(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    for slug, secs in [("a", 100), ("b", 9), ("c", 20)]:
        _call(entity, slug, "2026-07-01T10:00:00Z", duration_sec=secs)
    page = _query(graph, type_="call", order="duration_sec")
    assert [it.title for it in page.items] == ["Call b", "Call c", "Call a"]


def test_keyset_pages_through_equal_sort_values_once_each(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    for n in range(1, 6):
        _capture(entity, n, arrived_at="2026-07-02T09:00:00Z")
    seen: list[str] = []
    cursor = None
    for _ in range(10):  # bounded: a cursor that never ends must fail, not hang
        page = _query(graph, type_="capture", order="-when", limit=2, cursor=cursor)
        seen += _ids(page)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert sorted(seen) == ["1", "2", "3", "4", "5"]


def test_a_missing_sort_value_sorts_last_and_pages_once(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    _capture(entity, 1, arrived_at="2026-07-03T09:00:00Z")
    _capture(entity, 2)
    _capture(entity, 3, arrived_at="2026-07-01T09:00:00Z")
    _capture(entity, 4)
    for order in ("arrived_at", "-arrived_at"):
        seen: list[str] = []
        cursor = None
        for _ in range(10):
            page = _query(graph, type_="capture", order=order, limit=1, cursor=cursor)
            seen += _ids(page)
            cursor = page.next_cursor
            if cursor is None:
                break
        assert seen[2:] == ["2", "4"], order
        assert sorted(seen[:2]) == ["1", "3"]


# --- where: operators and partial dates ---------------------------------------


def test_a_partial_date_matches_its_whole_span(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    for n, day in [(1, "2026-06-30"), (2, "2026-07-01"), (3, "2026-07-31"), (4, "2026-08-01")]:
        _capture(entity, n, arrived_at=f"{day}T09:00:00Z")
    assert sorted(_ids(_query(graph, type_="capture", where={"arrived_at": "2026-07"}))) == ["2", "3"]
    assert sorted(_ids(_query(graph, type_="capture", where={"arrived_at": "2026"}))) == ["1", "2", "3", "4"]


def test_range_operators_on_a_time_field(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    for n, day in [(1, "2026-06-30"), (2, "2026-07-01"), (3, "2026-07-31"), (4, "2026-08-01")]:
        _capture(entity, n, arrived_at=f"{day}T09:00:00Z")
    july = _query(graph, type_="capture", where={"arrived_at>=": "2026-07-01", "arrived_at<": "2026-08"})
    assert sorted(_ids(july)) == ["2", "3"]
    assert sorted(_ids(_query(graph, type_="capture", where={"arrived_at>": "2026-07"}))) == ["4"]
    assert sorted(_ids(_query(graph, type_="capture", where={"arrived_at<=": "2026-06"}))) == ["1"]


def test_when_crosses_kinds(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    _capture(entity, 1, arrived_at="2026-07-02T09:00:00Z")
    _capture(entity, 2, arrived_at="2026-05-02T09:00:00Z")
    _call(entity, "sync", "2026-07-10T10:00:00Z")
    page = _query(graph, where={"when": "2026-07"}, order="when")
    assert [(it.type, it.title) for it in page.items] == [("capture", "Capture 1"), ("call", "Call sync")]


def test_range_on_an_ordered_enum_compares_rank(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    for slug, strength in [("a", "felt"), ("b", "reported"), ("c", "measured")]:
        _call(entity, slug, "2026-07-01T10:00:00Z", strength=strength)
    page = _query(graph, type_="call", where={"strength>=": "reported"})
    assert sorted(str(it.title) for it in page.items) == ["Call b", "Call c"]


def test_range_on_an_int_field(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    for slug, secs in [("a", 100), ("b", 9), ("c", 20)]:
        _call(entity, slug, "2026-07-01T10:00:00Z", duration_sec=secs)
    assert sorted(str(it.title) for it in _query(graph, type_="call", where={"duration_sec>": "15"}).items) == ["Call a", "Call c"]


def test_not_equal_includes_the_default(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    _capture(entity, 1, status="parked")
    _capture(entity, 2)  # status omitted: the kind's default `new`
    _capture(entity, 3, status="triaged")
    assert sorted(_ids(_query(graph, type_="capture", where={"status!=": "parked"}))) == ["2", "3"]
    assert _ids(_query(graph, type_="capture", where={"status": "new"})) == ["2"]


# --- total ----------------------------------------------------------------------


def test_total_counts_every_match_not_the_page(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    for n in range(1, 6):
        _capture(entity, n)
    page = _query(graph, type_="capture", limit=2)
    assert len(page.items) == 2
    assert page.total == 5
    assert _query(graph, type_="capture", limit=0).total == 5


def test_total_holds_under_a_transitive_parent(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", slug="zephyr", frontmatter={"title": "Zephyr"}))
    for n, slug in enumerate(["one", "two", "three"], start=1):
        run(entity.create(type_="decision", id_=f"000{n}", slug=slug, parent="136", frontmatter={"title": slug}))
    page = _query(graph, parent="project/136", type_="decision", limit=1)
    assert page.total == 3


# --- the cursor is bound to its query -------------------------------------------


def test_a_cursor_replayed_against_another_query_is_refused(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    for n in range(1, 4):
        _capture(entity, n, arrived_at=f"2026-07-0{n}T09:00:00Z")
    first = _query(graph, type_="capture", order="when", limit=1)
    assert first.next_cursor is not None
    with pytest.raises(A2KayError) as exc:
        _query(graph, type_="capture", order="-when", limit=1, cursor=first.next_cursor)
    assert exc.value.code == "cursor_mismatch"
    with pytest.raises(A2KayError) as exc:
        _query(graph, type_="capture", where={"status": "new"}, order="when", limit=1, cursor=first.next_cursor)
    assert exc.value.code == "cursor_mismatch"


def test_an_old_style_cursor_is_refused(tmp_path: Path) -> None:
    _, graph, _ = _setup(tmp_path)
    with pytest.raises(A2KayError) as exc:
        _query(graph, type_="capture", cursor=cursor_codec.encode("kay://entity/capture/1"))
    assert exc.value.code == "invalid_argument"


# --- loud refusals (04-loud-closed-world) -----------------------------------------


def _refusal(graph: GraphRouter, **kwargs: Any) -> dict[str, Any]:
    """The refusal's code and details, as one mapping."""
    with pytest.raises(A2KayError) as exc:
        _query(graph, **kwargs)
    return {"code": exc.value.code, **exc.value.details}


def test_an_unknown_type_is_refused_with_the_registered_set(tmp_path: Path) -> None:
    _, graph, _ = _setup(tmp_path)
    with pytest.raises(UnknownTypeError) as exc:
        _query(graph, type_="stage")
    assert "capture" in exc.value.details["registered"]


def test_a_field_the_kind_does_not_have_is_refused(tmp_path: Path) -> None:
    _, graph, _ = _setup(tmp_path)
    details = _refusal(graph, type_="capture", where={"state": "new"})
    assert details["code"] == "invalid_filter"
    assert "reason" not in details
    (finding,) = details["findings"]
    assert finding["check"] == "undeclared_field"
    assert finding["field"] == "state"
    assert {"status", "arrived_at", "when", "created", "title"} <= set(finding["allowed"])


def test_without_a_type_a_field_of_any_kind_is_accepted(tmp_path: Path) -> None:
    _, graph, _ = _setup(tmp_path)
    assert _query(graph, where={"status": "new"}).items == []
    details = _refusal(graph, where={"nosuchfield": "x"})
    assert details["findings"][0]["check"] == "undeclared_field"


def test_a_value_outside_the_enum_is_refused_with_the_enum(tmp_path: Path) -> None:
    _, graph, _ = _setup(tmp_path)
    details = _refusal(graph, type_="capture", where={"status": "untriaged"})
    (finding,) = details["findings"]
    assert finding["check"] == "invalid_value"
    assert finding["allowed"] == ["new", "parked", "triaged", "absorbed", "dropped"]


def test_a_range_on_a_text_field_is_refused(tmp_path: Path) -> None:
    _, graph, _ = _setup(tmp_path)
    details = _refusal(graph, type_="capture", where={"title>": "M"})
    assert details["findings"][0]["check"] == "bad_operator"


def test_a_time_value_that_is_no_time_is_refused(tmp_path: Path) -> None:
    _, graph, _ = _setup(tmp_path)
    details = _refusal(graph, type_="capture", where={"arrived_at": "last week"})
    assert details["findings"][0]["check"] == "type_coerce"


def test_extra_is_not_filterable(tmp_path: Path) -> None:
    _, graph, _ = _setup(tmp_path)
    details = _refusal(graph, type_="capture", where={"extra.k_frontmatter.date": "2026-07-01"})
    assert details["findings"][0]["check"] == "not_filterable"


def test_an_unknown_order_field_is_refused(tmp_path: Path) -> None:
    _, graph, _ = _setup(tmp_path)
    details = _refusal(graph, type_="capture", order="-priority")
    assert details["code"] == "bad_order"
    assert "when" in details["allowed"]


# --- schema v18 -----------------------------------------------------------------


def test_an_untyped_prop_table_is_rebuilt_and_every_node_re_derives(tmp_path: Path) -> None:
    db = tmp_path / "graph.duckdb"
    conn = duckdb.connect(str(db))
    conn.execute("CREATE TABLE schema_meta (schema_version INTEGER PRIMARY KEY)")
    conn.execute("INSERT INTO schema_meta VALUES (17)")
    conn.execute(
        "CREATE TABLE node (uri TEXT PRIMARY KEY, type TEXT NOT NULL, id TEXT NOT NULL, title TEXT, path TEXT, "
        "content_hash TEXT, projection_status TEXT, derived_from TEXT, declared_id TEXT, declared_type TEXT)"
    )
    conn.execute("CREATE TABLE node_prop (node_uri TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, UNIQUE (node_uri, key, value))")
    conn.execute("CREATE INDEX node_prop_by_kv ON node_prop(key, value)")
    conn.execute("INSERT INTO node VALUES ('kay://entity/capture/1', 'capture', '1', 'C', 'Inbox/1-c.md', 'abc', NULL, NULL, NULL, NULL)")
    conn.execute("INSERT INTO node_prop VALUES ('kay://entity/capture/1', 'status', 'new')")
    conn.close()
    with GraphStore.open(db) as store:
        assert store.schema_version == SCHEMA_VERSION == 18
        cols = [r[1] for r in store.connection().execute("PRAGMA table_info('node_prop')").fetchall()]
        assert cols == ["node_uri", "key", "value", "num", "t_lo", "t_hi"]
        node = store.get_node("kay://entity/capture/1")
        assert node is not None
        assert node.content_hash is None, "the next pass must re-derive the typed rows"
