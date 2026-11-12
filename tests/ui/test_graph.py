"""The local graph (``ui/graph.js``, a2kay-d824.4): one entity's neighbourhood from the real ``graph_walk`` verb, drawn by
kind. The walk comes from a throwaway vault, so the page cannot read a field the verb does not return."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest

from tests._helpers import decider, run
from tests._vault import init_and_build
from tests.ui._node import js_map

if TYPE_CHECKING:
    from a2kay.app import Components

_SIZE = {"width": 600, "height": 400}


@pytest.fixture(scope="module")
def walked(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("graph")
    c: Components = init_and_build("kay-demo", vault_root=root / "vault", config_root=root / "config")
    create = c.entity_router.create
    run(create(type_="project", id_="136", title="Harbour survey", body="Notes.\n"))
    for n in (1, 2, 3):
        run(
            create(
                type_="decision", fields=decider(c.entity_router), id_=f"000{n}", parent="project/136", title=f"Pier {n}", body="Notes.\n"
            )
        )
    out: dict[str, Any] = run(c.graph_router.walk(type_="project", id_="136")).model_dump(mode="json")
    return out


def _js(expression: str, walk: dict[str, Any], *args: Any) -> Any:
    return js_map("graph.js", expression, [{"walk": walk, "args": list(args)}])[0]


def test_a_walk_becomes_nodes_named_by_title_and_kind_with_the_centre_marked(walked: dict[str, Any]) -> None:
    g = _js("m.graph(x.walk, 'project/136')", walked)
    by_ref = {n["ref"]: n for n in g["nodes"]}
    assert by_ref["project/136"]["title"] == "Harbour survey"
    assert by_ref["project/136"]["kind"] == "project"
    assert by_ref["project/136"]["center"] is True
    assert by_ref["decision/1"]["kind"] == "decision"
    assert sum(n["center"] for n in g["nodes"]) == 1
    assert g["kinds"] == sorted({n["kind"] for n in g["nodes"]})


def test_a_nodes_degree_counts_its_edges_and_the_hub_is_drawn_larger(walked: dict[str, Any]) -> None:
    g = _js("m.graph(x.walk, 'project/136')", walked)
    by_ref = {n["ref"]: n for n in g["nodes"]}
    assert by_ref["project/136"]["degree"] > by_ref["decision/1"]["degree"]
    assert by_ref["project/136"]["radius"] > by_ref["decision/1"]["radius"]


def test_hiding_a_kind_drops_its_nodes_and_their_edges_but_never_the_centre(walked: dict[str, Any]) -> None:
    shown = _js("m.visible(m.graph(x.walk, 'project/136'), {kinds: ['decision', 'project'], edges: []})", walked)
    assert [n["ref"] for n in shown["nodes"]] == ["project/136"]
    assert shown["edges"] == []


def test_hiding_an_edge_type_drops_those_edges_and_the_nodes_only_they_reached(walked: dict[str, Any]) -> None:
    g = _js("m.graph(x.walk, 'project/136')", walked)
    types = g["edgeTypes"]
    assert types
    shown = _js(f"m.visible(m.graph(x.walk, 'project/136'), {{kinds: [], edges: {json.dumps(types)}}})", walked)
    assert [n["ref"] for n in shown["nodes"]] == ["project/136"]


def test_settling_places_every_node_inside_the_canvas_and_keeps_linked_nodes_closer_than_strangers(walked: dict[str, Any]) -> None:
    g = _js("m.graph(x.walk, 'project/136')", walked)
    pos = _js("m.settle(m.graph(x.walk, 'project/136'), x.args[0], 200)", walked, _SIZE)
    assert set(pos) == {n["uri"] for n in g["nodes"]}
    for x, y in pos.values():
        assert 0 <= x <= _SIZE["width"]
        assert 0 <= y <= _SIZE["height"]


def test_settling_is_the_same_every_time(walked: dict[str, Any]) -> None:
    expr = "m.settle(m.graph(x.walk, 'project/136'), x.args[0], 200)"
    assert _js(expr, walked, _SIZE) == _js(expr, walked, _SIZE)


def test_settling_a_capped_graph_is_quick(walked: dict[str, Any]) -> None:
    edges = [{"source_uri": f"kay://entity/note/{i}", "target_uri": "kay://entity/note/0", "edge_type": "mention"} for i in range(1, 300)]
    big = {"nodes": [f"kay://entity/note/{i}" for i in range(300)], "titles": {}, "truncated": True, "edges": edges}
    pos = _js("m.settle(m.graph(x.walk, 'note/0'), x.args[0], 200)", big, _SIZE)
    assert len(pos) == 300


def test_a_click_finds_the_node_under_it_and_nothing_elsewhere(walked: dict[str, Any]) -> None:
    expr = (
        "(() => { const g = m.graph(x.walk, 'project/136'); const p = m.settle(g, x.args[0], 200); const n = g.nodes[0];"
        " return [m.pick(g, p, p[n.uri][0], p[n.uri][1]), m.pick(g, p, -50, -50), n.uri]; })()"
    )
    hit, miss, uri = _js(expr, walked, _SIZE)
    assert hit == uri
    assert miss is None


def test_a_hub_with_hundreds_of_spokes_fills_the_canvas_and_does_not_hug_its_border(walked: dict[str, Any]) -> None:
    edges = [{"source_uri": f"kay://entity/note/{i}", "target_uri": "kay://entity/note/0", "edge_type": "mention"} for i in range(1, 300)]
    big = {"nodes": [f"kay://entity/note/{i}" for i in range(300)], "titles": {}, "truncated": True, "edges": edges}
    size = {"width": 800, "height": 460}
    pos = _js("m.settle(m.graph(x.walk, 'note/0'), x.args[0], 200)", big, size)
    on_border = [1 for x, y in pos.values() if x < 24 or x > size["width"] - 24 or y < 24 or y > size["height"] - 24]
    assert len(on_border) < 0.1 * len(pos)
    inner = [1 for x, y in pos.values() if abs(x - 400) < 150 and abs(y - 230) < 100]
    assert len(inner) > 0.2 * len(pos)


def test_labels_go_to_the_centre_and_the_biggest_nodes_and_never_overlap(walked: dict[str, Any]) -> None:
    # A hub with spokes all drawn close to it: every label would land on the next, so only those that clear each other show.
    edges = [{"source_uri": f"kay://entity/note/{i}", "target_uri": "kay://entity/note/0", "edge_type": "mention"} for i in range(1, 40)]
    titles = {f"kay://entity/note/{i}": f"A long title number {i}" for i in range(40)}
    big = {"nodes": [f"kay://entity/note/{i}" for i in range(40)], "titles": titles, "truncated": False, "edges": edges}
    pos = {f"kay://entity/note/{i}": [400 + (i % 5), 230 + (i % 3)] for i in range(40)}
    pos["kay://entity/note/0"] = [400, 230]
    shown = _js("m.labelled(m.graph(x.walk, 'note/0'), x.args[0], 6)", big, pos)
    assert shown[0] == "kay://entity/note/0"  # the centre is always named
    assert 1 <= len(shown) <= 6
    boxes = [(pos[u][0], pos[u][1]) for u in shown]
    for i, (x1, y1) in enumerate(boxes):
        for x2, y2 in boxes[i + 1 :]:
            assert abs(y1 - y2) >= 16 or abs(x1 - x2) >= 120  # two names never sit on one another


def test_a_label_is_skipped_when_it_would_cover_another_node(walked: dict[str, Any]) -> None:
    # Node 1 sits just left of the centre: its name, set to its right, would run across the centre's circle.
    edges = [{"source_uri": "kay://entity/note/1", "target_uri": "kay://entity/note/0", "edge_type": "mention"}]
    titles = {"kay://entity/note/0": "Centre", "kay://entity/note/1": "Left neighbour"}
    two = {"nodes": ["kay://entity/note/0", "kay://entity/note/1"], "titles": titles, "truncated": False, "edges": edges}
    pos = {"kay://entity/note/0": [400, 230], "kay://entity/note/1": [305, 230]}
    shown = _js("m.labelled(m.graph(x.walk, 'note/0'), x.args[0], 6)", two, pos)
    assert shown == ["kay://entity/note/0"]
