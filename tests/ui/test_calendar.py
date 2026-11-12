"""The calendar (``ui/calendar.js``, a2kay-d824.5): a month of days, each listing what happened that day, on each kind's own
``time`` field. The month's questions come from the real ontology model and are answered by the real ``find`` verb over a
throwaway vault, so the page can neither ask something the verb refuses nor place an item on the wrong day."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pytest

from tests._helpers import run
from tests._vault import init_and_build
from tests.ui._node import js_map

if TYPE_CHECKING:
    from a2kay.app import Components

_TODAY = "2026-10-12"


@pytest.fixture(scope="module")
def vault(tmp_path_factory: pytest.TempPathFactory) -> Components:
    root = tmp_path_factory.mktemp("calendar")
    c = init_and_build("kay-demo", vault_root=root / "vault", config_root=root / "config")
    create = c.entity_router.create
    items = "- [ ] (me) Send the tide report 📅 2026-10-10\n- [x] (others) Book the pilot boat\n"
    body = f"## Summary\nTalked.\n\n## Action items\n{items}"
    run(
        create(
            type_="conversation",
            id_="2026-10-06_10-00-00Z",
            title="Harbor weekly",
            fields={"started_at": "2026-10-06T10:00:00Z"},
            body=body,
        )
    )
    run(
        create(
            type_="conversation",
            id_="2026-10-20_09-00-00Z",
            title="Berth review",
            fields={"started_at": "2026-10-20T09:00:00Z"},
            body="Talked.\n",
        )
    )
    run(
        create(
            type_="conversation",
            id_="2026-09-30_09-00-00Z",
            title="Quarter close",
            fields={"started_at": "2026-09-30T09:00:00Z"},
            body="Talked.\n",
        )
    )
    run(create(type_="project", id_="7", title="Harbor migration", body="Move.\n"))
    run(
        create(
            type_="task",
            id_="43",
            title="Chart the buoys",
            fields={"status": "open", "due": "2026-10-20"},
            body="Chart.\n",
            parent="project/7",
        )
    )
    return c


def _kinds(c: Components) -> dict[str, Any]:
    model = run(c.ontology_router.ui()).model_dump(mode="json", exclude_none=True)
    return {k["name"]: k for k in model["kinds"]}


def _month(c: Components, month: str, now: str = _TODAY) -> dict[str, Any]:
    kinds = _kinds(c)
    ask = "m.queries(new Map(Object.entries(x.kinds)), x.month).map((q) => ({kind: q.kind, field: q.field, query: q.query}))"
    (asked,) = js_map("calendar.js", ask, [{"kinds": kinds, "month": month}])
    answers = []
    for q in asked:
        args = {("type_" if k == "type" else k): v for k, v in q["query"].items()}
        page = run(c.graph_router.query(**args)).model_dump(mode="json", by_alias=True, exclude_none=True)
        answers.append({"def": kinds[q["kind"]], "field": q["field"], "page": page})
    changes = run(c.graph_router.recent(limit=200)).model_dump(mode="json", by_alias=True, exclude_none=True)["items"]
    (cal,) = js_map(
        "calendar.js",
        "m.calendar(x.answers, x.changes, x.month, x.today, x.now)",
        [{"answers": answers, "changes": changes, "month": month, "today": _TODAY, "now": now}],
    )
    out: dict[str, Any] = cal
    return out


def _cells(cal: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {d["date"]: d for week in cal["weeks"] for d in week}


def test_a_month_is_whole_weeks_monday_first(vault: Components) -> None:
    cal = _month(vault, "2026-10")
    assert cal["title"] == "October 2026"
    assert (cal["prev"], cal["next"]) == ("2026-09", "2026-11")
    assert [w[0]["date"] for w in cal["weeks"]] == ["2026-09-28", "2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26"]
    assert all(len(w) == 7 for w in cal["weeks"])
    cells = _cells(cal)
    assert cells["2026-09-30"]["inMonth"] is False
    assert cells["2026-10-12"]["today"] is True


def test_a_day_counts_what_happened_on_it_by_kind(vault: Components) -> None:
    cells = _cells(_month(vault, "2026-10"))
    assert cells["2026-10-06"]["kinds"] == [{"kind": "action_item", "count": 2}, {"kind": "conversation", "count": 1}]
    assert cells["2026-10-20"]["kinds"] == [{"kind": "conversation", "count": 1}, {"kind": "task", "count": 1}]
    assert cells["2026-10-07"]["kinds"] == []


def test_a_day_lists_its_calls_the_action_items_they_produced_and_what_changed(vault: Components) -> None:
    day = _month(vault, "2026-10")["days"]["2026-10-06"]
    rows = {g["kind"]: sorted((r["title"], r["chip"]) for r in g["rows"]) for g in day["groups"]}
    assert rows == {
        "conversation": [("Harbor weekly", "")],
        "action_item": [("Book the pilot boat", "done"), ("Send the tide report", "open")],
    }


def test_a_day_outside_the_month_is_left_out(vault: Components) -> None:
    cal = _month(vault, "2026-10")
    assert "2026-09-30" not in cal["days"], "the lead-in days of the grid belong to the month before"
    assert _month(vault, "2026-09")["days"]["2026-09-30"]["groups"][0]["rows"][0]["title"] == "Quarter close"


def test_what_was_written_that_day_is_listed_as_changed(vault: Components) -> None:
    """The fixture writes its entities now, so they are the changes of the current month."""
    this_month = datetime.now(UTC).strftime("%Y-%m")
    days = _month(vault, this_month)["days"]
    written = {(c["title"], c["change"]) for d in days.values() for c in d["changes"]}
    assert ("Harbor migration", "new") in written


def test_a_time_earlier_today_reads_as_past_not_future(vault: Components) -> None:
    """The page's clock is a moment, not a date: a call at 10:00 seen at 20:00 the same day happened hours ago."""
    day = _month(vault, "2026-10", now="2026-10-06T20:00:00Z")["days"]["2026-10-06"]
    (group,) = (g for g in day["groups"] if g["kind"] == "conversation")
    said = [f["text"] for f in group["rows"][0]["facts"]]
    assert any("ago" in t for t in said), said
    assert not any(t.startswith("in ") for t in said), said
