// The live layout (simulate.js): linked notes pull together, dragging holds a node, the camera fits. The graphs are made by
// graph.js over made-up walks. Ported from the simulate cases of the former tests/ui/test_graph.py.
import { expect, test } from "vitest";
import { graph } from "../graph.js";
import * as m from "../simulate.js";
import { twoClusters, uri } from "./fixtures.js";

const SIZE = { width: 600, height: 400 };
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);

test("a live layout pulls linked notes together and pushes the two clusters apart", () => {
  const g = graph(twoClusters(), null);
  const pos = {};
  const s = m.simulate(g, pos, SIZE);
  s.step(300);
  s.stop();
  const inside = (dist(pos[uri("a2")], pos[uri("a3")]) + dist(pos[uri("b2")], pos[uri("b3")])) / 2;
  const between = (dist(pos[uri("a2")], pos[uri("b2")]) + dist(pos[uri("a3")], pos[uri("b3")])) / 2;
  expect(inside).toBeLessThan(between);
});

test("dragging a node holds it and moves its neighbours", () => {
  const g = graph(twoClusters(), null);
  const pos = {};
  const s = m.simulate(g, pos, SIZE);
  s.step(200);
  const before = [...pos[uri("a2")]];
  s.pin(uri("a1"), 900, 900);
  s.step(200);
  const held = [...pos[uri("a1")]];
  const after = [...pos[uri("a2")]];
  s.stop();
  expect(held).toEqual([900, 900]);
  expect(dist(before, after)).toBeGreaterThan(100); // a2 follows its neighbour toward the corner
});

test("the centre stays in the middle when pinned and a replaced graph keeps the places of the nodes that stay", () => {
  const g = graph(twoClusters(), "note/a1");
  const pos = {};
  const s = m.simulate(g, pos, SIZE, () => {}, { pinCentre: true });
  s.step(100);
  const centre = [...pos[uri("a1")]];
  const stay = [...pos[uri("a2")]];
  const cut = (u) => u.endsWith("b3");
  const smaller = { ...g, nodes: g.nodes.filter((n) => !cut(n.uri)), edges: g.edges.filter((e) => !cut(e.from) && !cut(e.to)) };
  s.replace(smaller);
  const kept = [...pos[uri("a2")]];
  const gone = uri("b3") in pos;
  s.stop();
  expect(centre).toEqual([300, 200]);
  expect(dist(stay, kept)).toBeLessThan(1);
  expect(gone).toBe(false);
});

test("fitting the camera shows every node inside the view", () => {
  const places = { a: [-500, -300], b: [1500, 900], c: [200, 100] };
  const c = m.fit(places, SIZE, 20);
  for (const p of Object.values(places)) {
    const x = p[0] * c.k + c.x;
    const y = p[1] * c.k + c.y;
    expect(x).toBeGreaterThanOrEqual(20 - 1e-6);
    expect(x).toBeLessThanOrEqual(SIZE.width - 20 + 1e-6);
    expect(y).toBeGreaterThanOrEqual(20 - 1e-6);
    expect(y).toBeLessThanOrEqual(SIZE.height - 20 + 1e-6);
  }
});
