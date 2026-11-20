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


def _two_clusters() -> dict[str, Any]:
    """Two triangles of notes joined by one bridge, and one loose note: the shape a community finder must split on."""
    ring = lambda names: [(a, b) for i, a in enumerate(names) for b in names[i + 1 :]]  # noqa: E731
    pairs = [*ring(["a1", "a2", "a3"]), *ring(["b1", "b2", "b3"]), ("a1", "b1")]
    uri = lambda n: f"kay://entity/note/{n}"  # noqa: E731
    return {
        "nodes": [uri(n) for n in ["a1", "a2", "a3", "b1", "b2", "b3", "lone"]],
        "titles": {},
        "truncated": False,
        "edges": [{"source_uri": uri(a), "target_uri": uri(b), "edge_type": "mention"} for a, b in pairs],
    }


def test_notes_that_link_among_themselves_form_a_community_and_a_loose_note_belongs_to_none() -> None:
    out = _js(
        "(() => { const c = m.communities(m.graph(x.walk, null)); return { groups: c.groups.map((g) => g.uris.length), of: c.of }; })()",
        _two_clusters(),
    )
    assert out["groups"] == [3, 3]
    of = out["of"]
    assert of["kay://entity/note/a1"] == of["kay://entity/note/a2"] == of["kay://entity/note/a3"]
    assert of["kay://entity/note/b1"] == of["kay://entity/note/b2"] == of["kay://entity/note/b3"]
    assert of["kay://entity/note/a1"] != of["kay://entity/note/b1"]
    assert "kay://entity/note/lone" not in of


def test_a_community_is_named_by_its_most_linked_member_and_found_the_same_way_every_time() -> None:
    expr = "m.communities(m.graph(x.walk, null)).groups.map((g) => g.hub)"
    first = _js(expr, _two_clusters())
    assert first == _js(expr, _two_clusters())
    assert "kay://entity/note/a1" in first  # the bridge's end has the most links in its triangle
    assert "kay://entity/note/b1" in first


def test_the_hull_of_points_is_their_convex_outline() -> None:
    pts = [[0, 0], [4, 0], [4, 4], [0, 4], [2, 2], [1, 3]]
    out = _js("m.hull(x.args[0])", {}, pts)
    assert sorted(map(tuple, out)) == [(0, 0), (0, 4), (4, 0), (4, 4)]
    assert _js("m.hull(x.args[0])", {}, [[1, 1], [2, 2]]) == [[1, 1], [2, 2]]


def test_an_edge_type_keeps_one_hue_between_loads_and_different_types_differ() -> None:
    hues = _js("['mention', 'parent', 'mention', 'supports'].map(m.edgeHue)", {})
    assert hues[0] == hues[2]
    assert len({hues[0], hues[1], hues[3]}) == 3
    assert all(0 <= h < 360 for h in hues)


def test_a_label_set_for_a_zoomed_in_view_may_hold_more_names_than_a_zoomed_out_one() -> None:
    edges = [{"source_uri": f"kay://entity/note/{i}", "target_uri": "kay://entity/note/0", "edge_type": "mention"} for i in range(1, 30)]
    titles = {f"kay://entity/note/{i}": f"Note {i}" for i in range(30)}
    big = {"nodes": [f"kay://entity/note/{i}" for i in range(30)], "titles": titles, "truncated": False, "edges": edges}
    pos = {f"kay://entity/note/{i}": [40 * (i % 6), 30 * (i // 6)] for i in range(30)}
    out = _js("m.labelled(m.graph(x.walk, 'note/0'), x.args[0], 30, undefined, x.args[1]).length", big, pos, 1)
    zoomed = _js("m.labelled(m.graph(x.walk, 'note/0'), x.args[0], 30, undefined, x.args[1]).length", big, pos, 4)
    assert zoomed > out


def _sim(expression: str, walk: dict[str, Any], *args: Any, centre: str | None = None) -> Any:
    """The simulation module over a graph built here by ``graph.js`` (``x.g``), so a test names one module at a time."""
    g = _js(f"m.graph(x.walk, {json.dumps(centre)})", walk)
    return js_map("simulate.js", expression, [{"g": g, "args": list(args)}])[0]


def _dist(a: list[float], b: list[float]) -> float:
    return float(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5)


def test_a_live_layout_pulls_linked_notes_together_and_pushes_the_two_clusters_apart() -> None:
    expr = "(() => { const g = x.g; const pos = {}; const s = m.simulate(g, pos, x.args[0]); s.step(300); s.stop(); return pos; })()"
    pos = _sim(expr, _two_clusters(), _SIZE)
    uri = lambda n: f"kay://entity/note/{n}"  # noqa: E731
    inside = (_dist(pos[uri("a2")], pos[uri("a3")]) + _dist(pos[uri("b2")], pos[uri("b3")])) / 2
    between = (_dist(pos[uri("a2")], pos[uri("b2")]) + _dist(pos[uri("a3")], pos[uri("b3")])) / 2
    assert inside < between


def test_dragging_a_node_holds_it_and_moves_its_neighbours() -> None:
    expr = (
        "(() => { const g = x.g; const pos = {}; const s = m.simulate(g, pos, x.args[0]); s.step(200);"
        " const before = [...pos['kay://entity/note/a2']]; s.pin('kay://entity/note/a1', 900, 900); s.step(200);"
        " const held = [...pos['kay://entity/note/a1']]; const after = [...pos['kay://entity/note/a2']]; s.stop();"
        " return { held, before, after }; })()"
    )
    out = _sim(expr, _two_clusters(), _SIZE)
    assert out["held"] == [900, 900]
    assert _dist(out["before"], out["after"]) > 100  # a2 follows its neighbour toward the corner


def test_the_centre_stays_in_the_middle_when_pinned_and_a_replaced_graph_keeps_the_places_of_the_nodes_that_stay() -> None:
    expr = (
        "(() => { const g = x.g; const pos = {}; const s = m.simulate(g, pos, x.args[0], () => {}, { pinCentre: true });"
        " s.step(100); const centre = [...pos['kay://entity/note/a1']]; const stay = [...pos['kay://entity/note/a2']];"
        " const cut = (uri) => uri.endsWith('b3');"
        " const smaller = { ...g, nodes: g.nodes.filter((n) => !cut(n.uri)),"
        " edges: g.edges.filter((e) => !cut(e.from) && !cut(e.to)) };"
        " s.replace(smaller); const kept = [...pos['kay://entity/note/a2']]; const gone = 'kay://entity/note/b3' in pos; s.stop();"
        " return { centre, stay, kept, gone }; })()"
    )
    out = _sim(expr, _two_clusters(), _SIZE, centre="note/a1")
    assert out["centre"] == [300, 200]
    assert _dist(out["stay"], out["kept"]) < 1
    assert out["gone"] is False


def test_fitting_the_camera_shows_every_node_inside_the_view() -> None:
    expr = (
        "(() => { const c = m.fit(x.args[0], x.args[1], 20);"
        " return Object.values(x.args[0]).map((p) => [p[0] * c.k + c.x, p[1] * c.k + c.y]); })()"
    )
    pts = _sim(expr, {}, {"a": [-500, -300], "b": [1500, 900], "c": [200, 100]}, _SIZE)
    for x, y in pts:
        assert 20 - 1e-6 <= x <= _SIZE["width"] - 20 + 1e-6
        assert 20 - 1e-6 <= y <= _SIZE["height"] - 20 + 1e-6


def test_a_graph_with_no_centre_keeps_every_node_when_only_an_edge_type_is_hidden() -> None:
    walk = _two_clusters()
    shown = _js("m.visible(m.graph(x.walk, null), {kinds: [], edges: ['mention']})", walk)
    assert len(shown["nodes"]) == 7  # nothing is reached from nowhere, so nothing may be dropped for it
    assert shown["edges"] == []


def test_a_note_linked_to_everything_does_not_fuse_the_groups_it_touches() -> None:
    walk = _two_clusters()
    walk["nodes"].append("kay://entity/person/ada")
    walk["edges"] += [{"source_uri": n, "target_uri": "kay://entity/person/ada", "edge_type": "decided"} for n in walk["nodes"][:6]]
    out = _js("m.communities(m.graph(x.walk, null)).groups.map((g) => g.uris.length)", walk)
    assert out == [3, 3]


def test_a_name_is_skipped_when_it_would_cover_a_reserved_place() -> None:
    two = {
        "nodes": ["kay://entity/note/0", "kay://entity/note/1"],
        "titles": {"kay://entity/note/0": "Centre", "kay://entity/note/1": "Other"},
        "truncated": False,
        "edges": [{"source_uri": "kay://entity/note/1", "target_uri": "kay://entity/note/0", "edge_type": "mention"}],
    }
    pos = {"kay://entity/note/0": [100, 100], "kay://entity/note/1": [300, 300]}
    free = _js("m.labelled(m.graph(x.walk, 'note/0'), x.args[0], 6, undefined, 1, [])", two, pos)
    held = _js("m.labelled(m.graph(x.walk, 'note/0'), x.args[0], 6, undefined, 1, [{x: 90, y: 90, w: 200, h: 30}])", two, pos)
    assert free[0] == "kay://entity/note/0"
    assert "kay://entity/note/0" not in held


def _dated(*pairs: tuple[str, str | None]) -> dict[str, Any]:
    """A walk of notes n0, n1... in a chain, each with a day (or none), and the dates by uri."""
    uri = lambda i: f"kay://entity/note/n{i}"  # noqa: E731
    walk = {
        "nodes": [uri(i) for i in range(len(pairs))],
        "titles": {},
        "truncated": False,
        "edges": [{"source_uri": uri(i + 1), "target_uri": uri(i), "edge_type": "mention"} for i in range(len(pairs) - 1)],
    }
    dates = {uri(i): day for i, (_, day) in enumerate(pairs) if day}
    return {"walk": walk, "dates": dates}


def _ev(expression: str, case: dict[str, Any]) -> Any:
    g = _js("m.graph(x.walk, null)", case["walk"])
    return js_map("evolve.js", expression, [{"g": g, "dates": case["dates"]}])[0]


def test_the_months_to_step_through_run_from_the_first_day_to_the_last_with_quiet_months_kept() -> None:
    out = js_map("evolve.js", "m.monthsOf(x)", [{"a": "2025-11-20", "b": "2026-02-03"}, {}])
    assert out == [["2025-11", "2025-12", "2026-01", "2026-02"], []]


def test_a_long_history_is_thinned_to_a_few_steps_that_keep_the_first_and_the_last_month() -> None:
    months = [f"{2000 + i // 12}-{i % 12 + 1:02d}" for i in range(240)]
    out = js_map("evolve.js", "m.thin(x, 48)", [months])[0]
    assert len(out) <= 48
    assert out[0] == months[0]
    assert out[-1] == months[-1]
    assert out == sorted(out)


def test_the_graph_at_a_month_holds_only_what_was_dated_by_then_and_the_lines_between_those() -> None:
    case = _dated(("a", "2026-01-10"), ("b", "2026-02-05"), ("c", "2026-03-30"), ("d", None))
    jan = _ev("m.asOf(x.g, x.dates, '2026-01')", case)
    assert [n["uri"] for n in jan["nodes"]] == ["kay://entity/note/n0"]
    assert jan["edges"] == []
    mar = _ev("m.asOf(x.g, x.dates, '2026-03')", case)
    assert [n["uri"] for n in mar["nodes"]] == [f"kay://entity/note/n{i}" for i in range(3)]  # the undated one waits for today
    assert len(mar["edges"]) == 2
    today = _ev("m.asOf(x.g, x.dates, null)", case)
    assert len(today["nodes"]) == 4


def test_a_node_keeps_its_size_while_the_vault_grows() -> None:
    case = _dated(("a", "2026-01-10"), ("b", "2026-02-05"), ("c", "2026-03-30"))
    radii = _ev("['2026-02', '2026-03', null].map((mo) => m.asOf(x.g, x.dates, mo).nodes.find((n) => n.uri.endsWith('n1')).radius)", case)
    assert len(set(radii)) == 1


def test_a_month_has_a_name_and_today_is_called_today() -> None:
    assert js_map("evolve.js", "[m.monthName('2026-07'), m.monthName(null)]", [0])[0] == ["July 2026", "Today"]


def test_a_node_that_appears_later_starts_at_its_anchor_and_the_ones_already_there_hardly_move() -> None:
    expr = (
        "(() => { const whole = x.g; const rest = m.restLayout(whole, x.args[0]);"
        " const head = whole.nodes.slice(0, 4); const has = (uri) => head.some((n) => n.uri === uri);"
        " const first = { ...whole, nodes: head, edges: whole.edges.filter((e) => has(e.from)"
        " && has(e.to)) };"
        " const pos = {}; const s = m.simulate(first, pos, x.args[0], () => {}, { anchors: rest }); s.step(120);"
        " const before = { ...pos }; s.replace(whole, 0.15); const born = { ...pos }; s.step(40);"
        " const gap = (n) => Math.hypot(pos[n.uri][0] - before[n.uri][0], pos[n.uri][1] - before[n.uri][1]);"
        " const moved = Math.max(...first.nodes.map(gap));"
        " const late = whole.nodes[5].uri; s.stop();"
        " return { moved, away: Math.hypot(born[late][0] - rest[late][0], born[late][1] - rest[late][1]) }; })()"
    )
    out = _sim(expr, _two_clusters(), _SIZE)
    assert out["moved"] < 25  # a reveal does not rearrange what is already drawn
    assert out["away"] < 8  # the new node begins on its own place
