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
