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


def test_clusters_are_groups_of_kinds_that_link_among_themselves_more_than_the_vault_as_a_whole_would() -> None:
    kinds = dict.fromkeys(["a1", "a2", "a3", "b1", "b2", "lone"], 10)
    links = [
        {"source": "a1", "target": "a2", "count": 50},
        {"source": "a2", "target": "a3", "count": 40},
        {"source": "a1", "target": "a3", "count": 30},
        {"source": "b1", "target": "b2", "count": 60},
        {"source": "a1", "target": "b1", "count": 3},  # a weak bridge between the groups
        {"source": "a1", "target": "a1", "count": 900},  # links within a kind say nothing about its neighbours
    ]
    groups = _js("m.clusters(m.kindMap(x[0], x[1]))", kinds, links)
    assert sorted(sorted(g["kinds"]) for g in groups) == [["a1", "a2", "a3"], ["b1", "b2"]]  # the kind with no line is in none
    assert _js("m.clusters(m.kindMap(x[0], x[1]))", kinds, links) == groups  # the same every time
    assert _js("m.clusters(m.kindMap(x[0], x[1]))", {"x": 1}, []) == []


def test_a_kind_is_busy_only_when_it_holds_a_real_share_of_what_happened() -> None:
    happened = {"a": 114, "b": 93, "c": 69, "d": 6, "e": 3, "f": 1}  # 286 in all: a, b, c are over 8%; d is 2%
    busy = _js("m.busiest(x[0])", happened)
    assert [b["kind"] for b in busy] == ["a", "b", "c"]  # most first
    assert busy[0]["share"] > busy[1]["share"] > busy[2]["share"] >= 0.08
    assert _js("m.busiest(x[0])", {}) == []


def test_one_busy_kind_does_not_pull_every_other_kind_into_its_group() -> None:
    # A hub kind linked to everything, strongly; two pairs that link mostly to each other. The hub joins a pair at most.
    kinds = dict.fromkeys(["hub", "p1", "p2", "q1", "q2"], 10)
    links = [{"source": "hub", "target": k, "count": 20} for k in ["p1", "p2", "q1", "q2"]]
    links += [{"source": "p1", "target": "p2", "count": 100}, {"source": "q1", "target": "q2", "count": 100}]
    groups = _js("m.clusters(m.kindMap(x[0], x[1]))", kinds, links)
    assert max(len(g["kinds"]) for g in groups) <= 3
    assert {"p1", "p2"} <= {k for g in groups for k in g["kinds"] if "p1" in g["kinds"]}


def test_big_dots_on_the_map_keep_a_gap_between_them() -> None:
    kinds = {k: 1000 - 100 * i for i, k in enumerate("abcdefgh")}
    links = [{"source": a, "target": b, "count": 500} for a in "abcd" for b in "abcd" if a < b]
    graph = _js("m.kindMap(x[0], x[1])", kinds, links)
    pos = _js("m.settleMap(m.kindMap(x[0], x[1]), x[2])", kinds, links, {"width": 800, "height": 520})
    nodes = graph["nodes"]
    for i, a in enumerate(nodes):
        for b in nodes[i + 1 :]:
            d = ((pos[a["uri"]][0] - pos[b["uri"]][0]) ** 2 + (pos[a["uri"]][1] - pos[b["uri"]][1]) ** 2) ** 0.5
            assert d >= a["radius"] + b["radius"] + 10, (a["uri"], b["uri"], d)
