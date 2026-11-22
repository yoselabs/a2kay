// The local graph (graph.js, a2kay-d824.4): one entity's neighbourhood from the graph_walk reply, drawn by kind. The walk is
// the contract's real sample (contract/samples/graph_walk.json), so the page cannot read a field the verb does not return.
// Ported from the graph cases of the former tests/ui/test_graph.py (its simulate and evolve cases are in simulate.test.js and evolve.test.js).
import { expect, test } from "vitest";
import * as m from "../graph.js";
import { sample } from "./contract.js";
import { twoClusters, uri } from "./fixtures.js";

const SIZE = { width: 600, height: 400 };
const walked = sample("graph_walk");
const HUB = "project/acme-rollout";
const byRef = (g) => Object.fromEntries(g.nodes.map((n) => [n.ref, n]));
const spokes = (count, type = "mention") => Array.from({ length: count - 1 }, (_, i) => ({ source_uri: uri(i + 1), target_uri: uri(0), edge_type: type }));
const fan = (count, titles = {}, truncated = false) => ({
  nodes: Array.from({ length: count }, (_, i) => uri(i)),
  titles,
  truncated,
  edges: spokes(count),
});

test("a walk becomes nodes named by title and kind with the centre marked", () => {
  const g = m.graph(walked, HUB);
  const nodes = byRef(g);
  expect(nodes[HUB].title).toBe("Acme Rollout");
  expect(nodes[HUB].kind).toBe("project");
  expect(nodes[HUB].center).toBe(true);
  expect(nodes["decision/1"].kind).toBe("decision");
  expect(g.nodes.filter((n) => n.center)).toHaveLength(1);
  expect(g.kinds).toEqual([...new Set(g.nodes.map((n) => n.kind))].sort());
});

test("a node's degree counts its edges and the hub is drawn larger", () => {
  const nodes = byRef(m.graph(walked, HUB));
  expect(nodes[HUB].degree).toBeGreaterThan(nodes["decision/1"].degree);
  expect(nodes[HUB].radius).toBeGreaterThan(nodes["decision/1"].radius);
});

test("hiding a kind drops its nodes and their edges but never the centre", () => {
  const shown = m.visible(m.graph(walked, HUB), { kinds: ["decision", "project", "person"], edges: [] });
  expect(shown.nodes.map((n) => n.ref)).toEqual([HUB]);
  expect(shown.edges).toEqual([]);
});

test("hiding an edge type drops those edges and the nodes only they reached", () => {
  const types = m.graph(walked, HUB).edgeTypes;
  expect(types.length).toBeGreaterThan(0);
  const shown = m.visible(m.graph(walked, HUB), { kinds: [], edges: types });
  expect(shown.nodes.map((n) => n.ref)).toEqual([HUB]);
});

test("settling places every node inside the canvas", () => {
  const g = m.graph(walked, HUB);
  const pos = m.settle(m.graph(walked, HUB), SIZE, 200);
  expect(Object.keys(pos).sort()).toEqual(g.nodes.map((n) => n.uri).sort());
  for (const [x, y] of Object.values(pos)) {
    expect(x).toBeGreaterThanOrEqual(0);
    expect(x).toBeLessThanOrEqual(SIZE.width);
    expect(y).toBeGreaterThanOrEqual(0);
    expect(y).toBeLessThanOrEqual(SIZE.height);
  }
});

test("settling is the same every time", () => {
  expect(m.settle(m.graph(walked, HUB), SIZE, 200)).toEqual(m.settle(m.graph(walked, HUB), SIZE, 200));
});

test("settling a capped graph is quick", () => {
  expect(Object.keys(m.settle(m.graph(fan(300, {}, true), "note/0"), SIZE, 200))).toHaveLength(300);
});

test("a click finds the node under it and nothing elsewhere", () => {
  const g = m.graph(walked, HUB);
  const p = m.settle(g, SIZE, 200);
  const n = g.nodes[0];
  expect(m.pick(g, p, p[n.uri][0], p[n.uri][1])).toBe(n.uri);
  expect(m.pick(g, p, -50, -50)).toBeNull();
});

test("a hub with hundreds of spokes fills the canvas and does not hug its border", () => {
  const size = { width: 800, height: 460 };
  const pos = Object.values(m.settle(m.graph(fan(300, {}, true), "note/0"), size, 200));
  const onBorder = pos.filter(([x, y]) => x < 24 || x > size.width - 24 || y < 24 || y > size.height - 24);
  expect(onBorder.length).toBeLessThan(0.1 * pos.length);
  const inner = pos.filter(([x, y]) => Math.abs(x - 400) < 150 && Math.abs(y - 230) < 100);
  expect(inner.length).toBeGreaterThan(0.2 * pos.length);
});

test("labels go to the centre and the biggest nodes and never overlap", () => {
  // A hub with spokes all drawn close to it: every label would land on the next, so only those that clear each other show.
  const titles = Object.fromEntries(Array.from({ length: 40 }, (_, i) => [uri(i), `A long title number ${i}`]));
  const big = fan(40, titles);
  const pos = Object.fromEntries(Array.from({ length: 40 }, (_, i) => [uri(i), [400 + (i % 5), 230 + (i % 3)]]));
  pos[uri(0)] = [400, 230];
  const shown = m.labelled(m.graph(big, "note/0"), pos, 6);
  expect(shown[0]).toBe(uri(0)); // the centre is always named
  expect(shown.length).toBeGreaterThanOrEqual(1);
  expect(shown.length).toBeLessThanOrEqual(6);
  shown.forEach((a, i) => {
    for (const b of shown.slice(i + 1)) {
      // two names never sit on one another
      expect(Math.abs(pos[a][1] - pos[b][1]) >= 16 || Math.abs(pos[a][0] - pos[b][0]) >= 120).toBe(true);
    }
  });
});

test("a label is skipped when it would cover another node", () => {
  // Node 1 sits just left of the centre: its name, set to its right, would run across the centre's circle.
  const two = {
    nodes: [uri(0), uri(1)],
    titles: { [uri(0)]: "Centre", [uri(1)]: "Left neighbour" },
    truncated: false,
    edges: [{ source_uri: uri(1), target_uri: uri(0), edge_type: "mention" }],
  };
  const pos = { [uri(0)]: [400, 230], [uri(1)]: [305, 230] };
  expect(m.labelled(m.graph(two, "note/0"), pos, 6)).toEqual([uri(0)]);
});

test("notes that link among themselves form a community and a loose note belongs to none", () => {
  const c = m.communities(m.graph(twoClusters(), null));
  expect(c.groups.map((g) => g.uris.length)).toEqual([3, 3]);
  const of = c.of;
  expect(of[uri("a1")]).toBe(of[uri("a2")]);
  expect(of[uri("a2")]).toBe(of[uri("a3")]);
  expect(of[uri("b1")]).toBe(of[uri("b2")]);
  expect(of[uri("b2")]).toBe(of[uri("b3")]);
  expect(of[uri("a1")]).not.toBe(of[uri("b1")]);
  expect(uri("lone") in of).toBe(false);
});

test("a community is named by its most linked member and found the same way every time", () => {
  const hubs = () => m.communities(m.graph(twoClusters(), null)).groups.map((g) => g.hub);
  const first = hubs();
  expect(first).toEqual(hubs());
  expect(first).toContain(uri("a1")); // the bridge's end has the most links in its triangle
  expect(first).toContain(uri("b1"));
});

test("the hull of points is their convex outline", () => {
  const out = m.hull([[0, 0], [4, 0], [4, 4], [0, 4], [2, 2], [1, 3]]);
  expect(out.map(String).sort()).toEqual(["0,0", "0,4", "4,0", "4,4"]);
  expect(m.hull([[1, 1], [2, 2]])).toEqual([[1, 1], [2, 2]]);
});

test("an edge type keeps one hue between loads and different types differ", () => {
  const hues = ["mention", "parent", "mention", "supports"].map(m.edgeHue);
  expect(hues[0]).toBe(hues[2]);
  expect(new Set([hues[0], hues[1], hues[3]]).size).toBe(3);
  expect(hues.every((h) => h >= 0 && h < 360)).toBe(true);
});

test("a label set for a zoomed-in view may hold more names than a zoomed-out one", () => {
  const titles = Object.fromEntries(Array.from({ length: 30 }, (_, i) => [uri(i), `Note ${i}`]));
  const big = fan(30, titles);
  const pos = Object.fromEntries(Array.from({ length: 30 }, (_, i) => [uri(i), [40 * (i % 6), 30 * Math.floor(i / 6)]]));
  const out = m.labelled(m.graph(big, "note/0"), pos, 30, undefined, 1).length;
  const zoomed = m.labelled(m.graph(big, "note/0"), pos, 30, undefined, 4).length;
  expect(zoomed).toBeGreaterThan(out);
});

test("a graph with no centre keeps every node when only an edge type is hidden", () => {
  const shown = m.visible(m.graph(twoClusters(), null), { kinds: [], edges: ["mention"] });
  expect(shown.nodes).toHaveLength(7); // nothing is reached from nowhere, so nothing may be dropped for it
  expect(shown.edges).toEqual([]);
});

test("a note linked to everything does not fuse the groups it touches", () => {
  const walk = twoClusters();
  walk.nodes.push("kay://entity/person/ada");
  walk.edges.push(...walk.nodes.slice(0, 6).map((n) => ({ source_uri: n, target_uri: "kay://entity/person/ada", edge_type: "decided" })));
  expect(m.communities(m.graph(walk, null)).groups.map((g) => g.uris.length)).toEqual([3, 3]);
});

test("a name is skipped when it would cover a reserved place", () => {
  const two = {
    nodes: [uri(0), uri(1)],
    titles: { [uri(0)]: "Centre", [uri(1)]: "Other" },
    truncated: false,
    edges: [{ source_uri: uri(1), target_uri: uri(0), edge_type: "mention" }],
  };
  const pos = { [uri(0)]: [100, 100], [uri(1)]: [300, 300] };
  const free = m.labelled(m.graph(two, "note/0"), pos, 6, undefined, 1, []);
  const held = m.labelled(m.graph(two, "note/0"), pos, 6, undefined, 1, [{ x: 90, y: 90, w: 200, h: 30 }]);
  expect(free[0]).toBe(uri(0));
  expect(held).not.toContain(uri(0));
});
