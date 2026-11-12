"""The home dashboard's numbers (``ui/dashboard.js``): kind tiles, the year heatmap and the growth chart, from the shape
``graph_activity`` returns. Pure, driven under node; no kind is named, so the cases use made-up ones."""

from __future__ import annotations

from typing import Any

from tests.ui._node import js_map

_ACTIVITY: dict[str, Any] = {
    "kinds": {"call": 3, "note": 9, "task": 3},
    "days": {"2026-11-10": {"call": 2, "note": 1}, "2026-11-12": {"note": 4}, "2026-06-01": {"task": 1}},
    "months": {"2026-09": {"call": 1}, "2026-11": {"call": 2, "note": 5}},
}


def _js(expression: str, *args: Any) -> Any:
    return js_map("dashboard.js", expression, [list(args)])[0]


def test_tiles_list_every_kind_biggest_first_then_by_name() -> None:
    assert _js("m.tiles(x[0])", _ACTIVITY["kinds"]) == [
        {"kind": "note", "count": 9},
        {"kind": "call", "count": 3},
        {"kind": "task", "count": 3},
    ]


def test_a_missing_map_is_no_tiles_because_the_wire_leaves_empties_out() -> None:
    assert _js("m.tiles(x[0])", None) == []
    assert _js("m.heat(x[0], x[1]).total", None, "2026-11-12") == 0
    assert _js("m.growth(x[0])", None) == []


def test_the_heatmap_is_weeks_of_seven_days_ending_on_the_week_of_today_and_counts_each_day() -> None:
    heat = _js("m.heat(x[0], x[1])", _ACTIVITY["days"], "2026-11-12")
    assert all(len(week) == 7 for week in heat["weeks"])
    assert len(heat["weeks"]) == 53
    flat = {cell["date"]: cell for week in heat["weeks"] for cell in week}
    assert flat["2026-11-10"]["count"] == 3
    assert flat["2026-11-12"]["count"] == 4
    assert flat["2026-11-11"]["count"] == 0
    assert flat["2026-06-01"]["count"] == 1
    assert heat["max"] == 4
    assert heat["total"] == 8
    assert heat["weeks"][-1][3]["date"] == "2026-11-12"  # a Thursday, Monday first
    assert [c["level"] for c in (flat["2026-11-11"], flat["2026-06-01"], flat["2026-11-12"])] == [0, 1, 4]


def test_a_day_after_today_is_not_drawn() -> None:
    heat = _js("m.heat(x[0], x[1])", {}, "2026-11-12")
    assert [c for w in heat["weeks"] for c in w if c["date"] > "2026-11-12" and not c["future"]] == []


def test_growth_runs_month_by_month_with_empty_months_filled_and_a_running_total() -> None:
    assert _js("m.growth(x[0])", _ACTIVITY["months"]) == [
        {"month": "2026-09", "added": 1, "total": 1},
        {"month": "2026-10", "added": 0, "total": 1},
        {"month": "2026-11", "added": 7, "total": 8},
    ]


def test_a_chart_maps_a_series_into_its_box() -> None:
    chart = _js("m.line(x[0], x[1], x[2])", [0, 5, 10], 200, 100)
    assert chart["max"] == 10
    assert chart["points"] == [[0, 100], [100, 50], [200, 0]]


def test_growth_starts_where_the_vault_does_not_at_a_lone_old_date() -> None:
    # One entity dated 1937 must not stretch the chart over ninety empty years: months before the first holding 1% of the
    # dated entities fold into the starting total, which stays the true running total.
    months: dict[str, Any] = {"1937-01": {"note": 1}, "2025-01": {"note": 50}, "2025-02": {"note": 49}}
    series = _js("m.growth(x[0])", months)
    assert [m["month"] for m in series] == ["2025-01", "2025-02"]
    assert [m["total"] for m in series] == [51, 100]
    assert [m["added"] for m in series] == [50, 49]
