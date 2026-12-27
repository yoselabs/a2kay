"""`graph.query` over a typed index: order, ranges, partial dates, `when`, `total`, a
query-bound cursor, and loud refusals (02-time-and-order, 04-loud-closed-world).

Every byte lands under `tmp_path`; every name is a fictional stand-in.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

import pytest
from sqlite_sidecar import from_text

from a2kay.core import cursor as cursor_codec
from a2kay.core.typed_errors import A2KayError, UnknownTypeError
from a2kay.routers.graph import GraphRouter
from a2kay.services.validation import ValidationService
from tests._helpers import as_list, as_sent, dig, maps, run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter
    from a2kay.services.graph.store import GraphStore
    from a2kay.wire.models import FindPage


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphRouter, GraphStore]:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = v.entity_router()
    return entity, GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root), v.graph


def _inbox(entity: EntityRouter, n: int, **fields: object) -> None:
    made = run(entity.create(type_="inbox", id_=str(n), title=f"Inbox {n}", fields=fields))
    if "arrived_at" not in fields:
        # A create stamps arrived_at now (r3 W9); these tests need an inbox item without one.
        run(entity.update(ref=made.ref, version=made.version, fields={"arrived_at": None}))


def _call(entity: EntityRouter, slug: str, started_at: str, **fields: object) -> None:
    # A call is named by its start time; the id only has to be unique here.
    id_ = f"2026-07-01_10-00-{ord(slug[0]) % 60:02d}Z"
    run(entity.create(type_="conversation", id_=id_, title=f"Call {slug}", fields={"started_at": started_at, **fields}, body="Notes.\n"))


def _ids(page: FindPage) -> list[str]:
    return [it.id for it in page.items]


def _query(graph: GraphRouter, **kwargs: object) -> FindPage:
    return run(as_sent(graph.query, **kwargs))


# --- the typed index ----------------------------------------------------------


def test_a_declared_field_is_indexed_typed(tmp_path: Path) -> None:
    entity, _, store = _setup(tmp_path)
    _call(entity, "kickoff", "2026-07-09T13:00:00+03:00", duration_sec=1800, strength="asserted")
    sql = "SELECT key, num, t_lo FROM node_prop WHERE node_uri LIKE 'kay://entity/conversation/%'"
    rows = {key: (num, t_lo) for key, num, t_lo in store.connection().execute(sql).fetchall()}
    assert rows["started_at"] == (None, "2026-07-09 10:00:00.000000"), "fixed-width text: text order is time order"
    assert from_text(rows["started_at"][1]) == datetime(2026, 7, 9, 10)  # noqa: DTZ001 — naive UTC
    assert rows["duration_sec"][0] == 1800
    assert rows["strength"][0] == 1  # felt < asserted: the rank, so a range can compare it
    assert rows["created"][1] is not None  # the store's own stamps are times too


def test_when_is_the_kinds_time_field_else_created(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    _inbox(entity, 1, arrived_at="2026-07-02T09:00:00Z")
    _inbox(entity, 2)
    rows = {it.id: it for it in _query(graph, type_="inbox").items}
    assert rows["1"].when == "2026-07-02T09:00:00Z"
    assert rows["1"].when_source is None  # a real domain time says nothing more
    assert rows["2"].when is not None
    assert rows["2"].when_source == "created"  # a fallback says so


def test_a_kind_with_no_time_field_does_not_say_its_time_is_created(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    run(entity.create(type_="project", id_="7", title="Acme", body="Notes.\n"))
    (row,) = _query(graph, type_="project").items
    assert row.when is not None
    assert row.when_source is None  # created is all its time ever is: nothing to tell


def test_a_compact_row_of_a_plain_list_has_its_kind_and_id_in_process(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    run(entity.create(type_="project", id_="7", title="Acme", body="Notes.\n"))
    (row,) = _query(graph, type_="project", rows="compact").items
    assert (row.type, row.id) == ("project", "7")  # taken from the ref, as over the spoke
    assert "type" not in row.model_dump(mode="json")


# --- order --------------------------------------------------------------------


def test_order_by_when_both_ways(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    for n, day in [(1, "2026-07-20"), (2, "2026-06-01"), (3, "2026-07-03")]:
        _inbox(entity, n, arrived_at=f"{day}T09:00:00Z")
    assert _ids(_query(graph, type_="inbox", order="when")) == ["2", "3", "1"]
    assert _ids(_query(graph, type_="inbox", order="-when")) == ["1", "3", "2"]


def test_order_by_an_int_field_is_numeric_not_text(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    for slug, secs in [("a", 100), ("b", 9), ("c", 20)]:
        _call(entity, slug, "2026-07-01T10:00:00Z", duration_sec=secs)
    page = _query(graph, type_="conversation", order="duration_sec")
    assert [it.title for it in page.items] == ["Call b", "Call c", "Call a"]


def test_keyset_pages_through_equal_sort_values_once_each(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    for n in range(1, 6):
        _inbox(entity, n, arrived_at="2026-07-02T09:00:00Z")
    seen: list[str] = []
    cursor = None
    for _ in range(10):  # bounded: a cursor that never ends must fail, not hang
        page = _query(graph, type_="inbox", order="-when", limit=2, cursor=cursor)
        seen += _ids(page)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert sorted(seen) == ["1", "2", "3", "4", "5"]


def test_a_missing_sort_value_sorts_last_and_pages_once(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    _inbox(entity, 1, arrived_at="2026-07-03T09:00:00Z")
    _inbox(entity, 2)
    _inbox(entity, 3, arrived_at="2026-07-01T09:00:00Z")
    _inbox(entity, 4)
    for order in ("arrived_at", "-arrived_at"):
        seen: list[str] = []
        cursor = None
        for _ in range(10):
            page = _query(graph, type_="inbox", order=order, limit=1, cursor=cursor)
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
        _inbox(entity, n, arrived_at=f"{day}T09:00:00Z")
    assert sorted(_ids(_query(graph, type_="inbox", where={"arrived_at": "2026-07"}))) == ["2", "3"]
    assert sorted(_ids(_query(graph, type_="inbox", where={"arrived_at": "2026"}))) == ["1", "2", "3", "4"]


def test_range_operators_on_a_time_field(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    for n, day in [(1, "2026-06-30"), (2, "2026-07-01"), (3, "2026-07-31"), (4, "2026-08-01")]:
        _inbox(entity, n, arrived_at=f"{day}T09:00:00Z")
    july = _query(graph, type_="inbox", where={"arrived_at>=": "2026-07-01", "arrived_at<": "2026-08"})
    assert sorted(_ids(july)) == ["2", "3"]
    assert sorted(_ids(_query(graph, type_="inbox", where={"arrived_at>": "2026-07"}))) == ["4"]
    assert sorted(_ids(_query(graph, type_="inbox", where={"arrived_at<=": "2026-06"}))) == ["1"]


def test_when_crosses_kinds(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    _inbox(entity, 1, arrived_at="2026-07-02T09:00:00Z")
    _inbox(entity, 2, arrived_at="2026-05-02T09:00:00Z")
    _call(entity, "sync", "2026-07-10T10:00:00Z")
    page = _query(graph, where={"when": "2026-07"}, order="when")
    assert [(it.type, it.title) for it in page.items] == [("inbox", "Inbox 1"), ("conversation", "Call sync")]


@pytest.mark.parametrize(
    ("field", "values", "where", "expected"),
    [
        pytest.param(
            "strength", ["felt", "reported", "measured"], {"strength>=": "reported"}, ["Call b", "Call c"], id="ordered_enum_compares_rank"
        ),
        pytest.param("duration_sec", [100, 9, 20], {"duration_sec>": "15"}, ["Call a", "Call c"], id="int_field"),
    ],
)
def test_range_on_a_field(tmp_path: Path, field: str, values: list[object], where: dict[str, str], expected: list[str]) -> None:
    entity, graph, _ = _setup(tmp_path)
    for slug, value in zip(["a", "b", "c"], values, strict=True):
        _call(entity, slug, "2026-07-01T10:00:00Z", **{field: value})
    page = _query(graph, type_="conversation", where=where)
    assert sorted(str(it.title) for it in page.items) == expected


def test_not_equal_includes_the_default(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    _inbox(entity, 1, status="parked")
    _inbox(entity, 2)  # status omitted: the kind's default `new`
    _inbox(entity, 3, status="triaged")
    assert sorted(_ids(_query(graph, type_="inbox", where={"status!=": "parked"}))) == ["2", "3"]
    assert _ids(_query(graph, type_="inbox", where={"status": "new"})) == ["2"]


# --- total ----------------------------------------------------------------------


# --- the cursor is bound to its query -------------------------------------------


def test_an_old_style_cursor_is_refused(tmp_path: Path) -> None:
    _, graph, _ = _setup(tmp_path)
    with pytest.raises(A2KayError) as exc:
        _query(graph, type_="inbox", cursor=cursor_codec.encode("kay://entity/inbox/1"))
    assert exc.value.code == "invalid_argument"


# --- loud refusals (04-loud-closed-world) -----------------------------------------


def _refusal(graph: GraphRouter, **kwargs: object) -> dict[str, object]:
    """The refusal's code and details, as one mapping."""
    with pytest.raises(A2KayError) as exc:
        _query(graph, **kwargs)
    return {"code": exc.value.code, **exc.value.details}


def test_an_unknown_type_is_refused_with_the_registered_set(tmp_path: Path) -> None:
    _, graph, _ = _setup(tmp_path)
    with pytest.raises(UnknownTypeError) as exc:
        _query(graph, type_="nosuchkind")
    assert "inbox" in as_list(exc.value.details["registered"])


def test_without_a_type_a_field_of_any_kind_is_accepted(tmp_path: Path) -> None:
    _, graph, _ = _setup(tmp_path)
    assert _query(graph, where={"status": "new"}).items == []
    details = _refusal(graph, where={"nosuchfield": "x"})
    assert dig(details, "findings", 0, "check") == "undeclared_field"


def test_a_value_outside_the_enum_is_refused_with_the_enum(tmp_path: Path) -> None:
    _, graph, _ = _setup(tmp_path)
    details = _refusal(graph, type_="inbox", where={"status": "untriaged"})
    (finding,) = maps(details["findings"])
    assert finding["check"] == "invalid_value"
    assert finding["allowed"] == ["new", "parked", "triaged", "absorbed", "dropped"]


@pytest.mark.parametrize(
    ("where", "check"),
    [
        pytest.param({"title>": "M"}, "bad_operator", id="a_range_on_a_text_field"),
        pytest.param({"arrived_at": "last week"}, "type_coerce", id="a_time_value_that_is_no_time"),
        pytest.param({"extra.date": "2026-07-01"}, "not_filterable", id="extra_is_not_filterable"),
    ],
)
def test_a_filter_the_index_cannot_answer_is_refused(tmp_path: Path, where: dict[str, str], check: str) -> None:
    _, graph, _ = _setup(tmp_path)
    details = _refusal(graph, type_="inbox", where=where)
    assert dig(details, "findings", 0, "check") == check
