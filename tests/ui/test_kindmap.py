"""The kind map (``ui/kindmap.js``): one node per kind, sized by how many entities it holds, one line per pair of kinds
that reference each other, from the shapes ``graph_activity`` and ``graph_kind_links`` return. Pure, driven under node;
no kind is named, so the cases use made-up ones."""

from __future__ import annotations

from typing import Any

from tests.ui._node import js_map

_KINDS: dict[str, int] = {"alpha": 100, "beta": 25, "gamma": 4, "lonely": 1}
_LINKS: list[dict[str, Any]] = [
    {"source": "alpha", "target": "beta", "count": 40},
    {"source": "beta", "target": "alpha", "count": 10},  # the other way round: the same line
    {"source": "alpha", "target": "alpha", "count": 7},  # within a kind: no line, but the node says it
    {"source": "beta", "target": "ghost", "count": 2},  # a kind with no file of its own still gets a node
]


def _js(expression: str, *args: Any) -> Any:
    return js_map("kindmap.js", expression, [list(args)])[0]


def test_every_kind_is_a_node_sized_by_its_count_and_a_linked_unknown_kind_gets_one_too() -> None:
    nodes = {n["kind"]: n for n in _js("m.kindMap(x[0], x[1]).nodes", _KINDS, _LINKS)}
    assert set(nodes) == {"alpha", "beta", "gamma", "lonely", "ghost"}
    assert nodes["alpha"]["count"] == 100
    assert nodes["alpha"]["radius"] > nodes["beta"]["radius"] > nodes["gamma"]["radius"] >= nodes["lonely"]["radius"]
    assert nodes["ghost"]["count"] == 0
    assert nodes["alpha"]["uri"] == "alpha"  # the layout and the labels key nodes by uri


def test_links_either_way_between_two_kinds_are_one_line_and_a_loop_is_no_line() -> None:
    graph = _js("m.kindMap(x[0], x[1])", _KINDS, _LINKS)
    lines = {(e["from"], e["to"]): e["count"] for e in graph["edges"]}
    assert lines == {("alpha", "beta"): 50, ("beta", "ghost"): 2}
    nodes = {n["kind"]: n for n in graph["nodes"]}
    assert nodes["alpha"]["self"] == 7
    assert nodes["alpha"]["degree"] == 1 and nodes["beta"]["degree"] == 2 and nodes["lonely"]["degree"] == 0


def test_a_busier_line_is_drawn_wider() -> None:
    edges = {(e["from"], e["to"]): e["width"] for e in _js("m.kindMap(x[0], x[1]).edges", _KINDS, _LINKS)}
    assert edges[("alpha", "beta")] > edges[("beta", "ghost")] >= 1


def test_the_wire_leaves_empties_out_so_missing_kinds_or_links_are_an_empty_map() -> None:
    graph = _js("m.kindMap(x[0], x[1])", None, None)
    assert graph["nodes"] == [] and graph["edges"] == []


def test_the_map_settles_and_no_dot_is_cut_off_by_the_edge_and_room_is_left_for_the_names() -> None:
    size = {"width": 800, "height": 500}
    graph = _js("m.kindMap(x[0], x[1])", _KINDS, _LINKS)
    pos = _js("m.settleMap(m.kindMap(x[0], x[1]), x[2])", _KINDS, _LINKS, size)
    assert set(pos) == {"alpha", "beta", "gamma", "lonely", "ghost"}
    for node in graph["nodes"]:
        x, y = pos[node["uri"]]
        r = node["radius"]
        assert r <= x <= 800 - 120 and r <= y <= 500 - r  # the whole dot is on the canvas, and a name has room to its right


def test_only_the_strongest_lines_are_kept_and_every_kind_keeps_its_own_strongest() -> None:
    kinds = dict.fromkeys("abcdef", 10)
    links = [
        {"source": "a", "target": "b", "count": 100},
        {"source": "a", "target": "c", "count": 90},
        {"source": "b", "target": "c", "count": 80},
        {"source": "d", "target": "e", "count": 2},  # weak, but the strongest line d and e have
        {"source": "d", "target": "a", "count": 1},
    ]
    kept = _js("m.strongest(m.kindMap(x[0], x[1]), x[2]).map((e) => e.from + e.to)", kinds, links, 2)
    assert kept == ["ab", "ac", "de"]  # the top two, then d's and e's own best; "ad" is neither; f has no line at all


def test_focusing_a_kind_gives_all_its_lines_and_the_kinds_they_reach() -> None:
    kinds = dict.fromkeys("abcd", 10)
    links = [
        {"source": "a", "target": "b", "count": 5},
        {"source": "c", "target": "a", "count": 3},
        {"source": "b", "target": "c", "count": 9},
    ]
    seen = _js("m.focus(m.kindMap(x[0], x[1]), x[2])", kinds, links, "a")
    assert sorted((e["from"], e["to"], e["count"]) for e in seen["edges"]) == [("a", "b", 5), ("a", "c", 3)]
    assert sorted(seen["near"]) == ["a", "b", "c"]  # the kind itself and what it links to, never d


def _spots(positions: dict[str, list[int]], obstacles: list[dict[str, float]] | None = None) -> list[dict[str, Any]]:
    kinds = {"hub": 100, "a": 5, "b": 5, "c": 5}
    links = [
        {"source": "hub", "target": "a", "count": 900},
        {"source": "hub", "target": "b", "count": 80},
        {"source": "hub", "target": "c", "count": 7},
    ]
    spots: list[dict[str, Any]] = js_map(
        "kindmap.js",
        "m.countSpots(m.focus(m.kindMap(x[0], x[1]), 'hub').edges, x[2], m.kindMap(x[0], x[1]).nodes, x[3])",
        [[kinds, links, positions, obstacles or []]],
    )[0]
    return spots


def test_counts_sit_on_their_line_beside_the_small_end_and_never_on_each_other_or_a_dot() -> None:
    # Three lines leave a big hub in nearly one direction: their counts would pile up beside it.
    pos = {"hub": [100, 100], "a": [400, 100], "b": [400, 110], "c": [400, 120]}
    spots = _spots(pos)
    assert [s["count"] for s in spots] == [900, 80, 7]  # the strongest first
    for s in spots:
        assert s["x"] > 160  # not crowded against the hub's dot (radius 30)
    boxes = [(s["x"], s["y"]) for s in spots]
    for i, (x1, y1) in enumerate(boxes):
        for x2, y2 in boxes[i + 1 :]:
            assert abs(x1 - x2) >= 24 or abs(y1 - y2) >= 14  # a count is about 24 px wide and 14 tall


def test_a_count_with_no_clear_spot_is_left_out_rather_than_drawn_on_something() -> None:
    pos = {"hub": [100, 100], "a": [140, 100], "b": [100, 140], "c": [100, 60]}  # lines too short to hold any count
    spots = _spots(pos)
    assert spots == []


def test_recent_counts_what_happened_per_kind_inside_the_window_only() -> None:
    days = {
        "2026-11-10": {"alpha": 2, "beta": 1},
        "2026-11-02": {"alpha": 3},
        "2026-10-01": {"alpha": 40},  # older than the window
        "2026-11-12": {"gamma": 1},
    }
    assert _js("m.recent(x[0], x[1], 14)", days, "2026-11-12") == {"alpha": 5, "beta": 1, "gamma": 1}
    assert _js("m.recent(x[0], x[1], 14)", None, "2026-11-12") == {}


def test_clusters_are_groups_of_kinds_that_link_among_themselves_more_than_outward() -> None:
    kinds = dict.fromkeys(["a1", "a2", "a3", "b1", "b2", "lone", "hub"], 10)
    links = [
        {"source": "a1", "target": "a2", "count": 50},
        {"source": "a2", "target": "a3", "count": 40},
        {"source": "a1", "target": "a3", "count": 30},
        {"source": "b1", "target": "b2", "count": 60},
        {"source": "a1", "target": "b1", "count": 3},  # a weak bridge between the groups
        {"source": "hub", "target": "a1", "count": 4},
        {"source": "hub", "target": "b1", "count": 4},
    ]
    groups = _js("m.clusters(m.kindMap(x[0], x[1]))", kinds, links)
    assert sorted(sorted(g["kinds"]) for g in groups) == [["a1", "a2", "a3"], ["b1", "b2"]]  # the hub joins neither; the lone kind none
    assert _js("m.clusters(m.kindMap(x[0], x[1]))", kinds, links) == groups  # the same every time
    assert _js("m.clusters(m.kindMap(x[0], x[1]))", {"x": 1}, []) == []


_MONTHS: dict[str, dict[str, int]] = {
    "1937-01": {"alpha": 1},  # a lone old date
    "2026-03": {"alpha": 40, "beta": 10},
    "2026-04": {"alpha": 10},
    "2026-05": {"beta": 5, "gamma": 35},
}


def test_the_timeline_starts_where_the_vault_does_and_has_every_month_to_the_last() -> None:
    assert _js("m.timeline(x[0])", _MONTHS) == ["2026-03", "2026-04", "2026-05"]
    assert _js("m.timeline(x[0])", None) == []


def test_the_vault_as_of_a_month_is_every_month_up_to_it_added_up_including_the_lone_old_date() -> None:
    assert _js("m.asOf(x[0], x[1])", _MONTHS, "2026-04") == {"alpha": 51, "beta": 10}  # the 1937 one is there too
    assert _js("m.asOf(x[0], x[1])", _MONTHS, "2026-05") == {"alpha": 51, "beta": 15, "gamma": 35}
    assert _js("m.asOf(x[0], x[1])", _MONTHS, "2026-02") == {"alpha": 1}


def test_the_last_day_of_a_month_is_what_the_server_is_asked_for() -> None:
    assert [_js("m.monthEnd(x[0])", month) for month in ["2026-02", "2024-02", "2026-12", "2026-04"]] == [
        "2026-02-28",
        "2024-02-29",
        "2026-12-31",
        "2026-04-30",
    ]


def test_dots_are_scaled_to_a_given_biggest_count_so_a_young_vault_draws_small() -> None:
    young = {n["kind"]: n["radius"] for n in _js("m.kindMap(x[0], x[1], (k) => k, x[2]).nodes", {"alpha": 10}, [], 100)}
    full = {n["kind"]: n["radius"] for n in _js("m.kindMap(x[0], x[1]).nodes", {"alpha": 10}, [])}
    assert young["alpha"] < full["alpha"]
