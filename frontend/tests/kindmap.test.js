// The kind map (kindmap.js): one node per kind, sized by how many entities it holds, one line per pair of kinds that
// reference each other, from the shapes graph_activity and graph_kind_links return. Pure; no kind is named, so the cases use
// made-up ones. Ported from the former tests/ui/test_kindmap.py.
import { expect, test } from "vitest";
import * as m from "../kindmap.js";

const KINDS = { alpha: 100, beta: 25, gamma: 4, lonely: 1 };
const LINKS = [
  { source: "alpha", target: "beta", count: 40 },
  { source: "beta", target: "alpha", count: 10 }, // the other way round: the same line
  { source: "alpha", target: "alpha", count: 7 }, // within a kind: no line, but the node says it
  { source: "beta", target: "ghost", count: 2 }, // a kind with no file of its own still gets a node
];
const byName = (nodes) => Object.fromEntries(nodes.map((n) => [n.kind, n]));
const same = (a, b) => expect([...a].sort()).toEqual([...b].sort());

test("every kind is a node sized by its count and a linked unknown kind gets one too", () => {
  const nodes = byName(m.kindMap(KINDS, LINKS).nodes);
  same(Object.keys(nodes), ["alpha", "beta", "gamma", "lonely", "ghost"]);
  expect(nodes.alpha.count).toBe(100);
  expect(nodes.alpha.radius).toBeGreaterThan(nodes.beta.radius);
  expect(nodes.beta.radius).toBeGreaterThan(nodes.gamma.radius);
  expect(nodes.gamma.radius).toBeGreaterThanOrEqual(nodes.lonely.radius);
  expect(nodes.ghost.count).toBe(0);
  expect(nodes.alpha.uri).toBe("alpha"); // the layout and the labels key nodes by uri
});

test("links either way between two kinds are one line and a loop is no line", () => {
  const graph = m.kindMap(KINDS, LINKS);
  expect(Object.fromEntries(graph.edges.map((e) => [`${e.from}>${e.to}`, e.count]))).toEqual({ "alpha>beta": 50, "beta>ghost": 2 });
  const nodes = byName(graph.nodes);
  expect(nodes.alpha.self).toBe(7);
  expect([nodes.alpha.degree, nodes.beta.degree, nodes.lonely.degree]).toEqual([1, 2, 0]);
});

test("a busier line is drawn wider", () => {
  const edges = Object.fromEntries(m.kindMap(KINDS, LINKS).edges.map((e) => [`${e.from}>${e.to}`, e.width]));
  expect(edges["alpha>beta"]).toBeGreaterThan(edges["beta>ghost"]);
  expect(edges["beta>ghost"]).toBeGreaterThanOrEqual(1);
});

test("the wire leaves empties out so missing kinds or links are an empty map", () => {
  const graph = m.kindMap(null, null);
  expect(graph.nodes).toEqual([]);
  expect(graph.edges).toEqual([]);
});

test("the map settles and no dot is cut off by the edge and room is left for the names", () => {
  const graph = m.kindMap(KINDS, LINKS);
  const pos = m.settleMap(m.kindMap(KINDS, LINKS), { width: 800, height: 500 });
  same(Object.keys(pos), ["alpha", "beta", "gamma", "lonely", "ghost"]);
  for (const node of graph.nodes) {
    const [x, y] = pos[node.uri];
    const r = node.radius;
    // the whole dot is on the canvas, and a name has room to its right
    expect(r <= x && x <= 800 - 120 && r <= y && y <= 500 - r).toBe(true);
  }
});

test("only the strongest lines are kept and every kind keeps its own strongest", () => {
  const kinds = Object.fromEntries([..."abcdef"].map((k) => [k, 10]));
  const links = [
    { source: "a", target: "b", count: 100 },
    { source: "a", target: "c", count: 90 },
    { source: "b", target: "c", count: 80 },
    { source: "d", target: "e", count: 2 }, // weak, but the strongest line d and e have
    { source: "d", target: "a", count: 1 },
  ];
  const kept = m.strongest(m.kindMap(kinds, links), 2).map((e) => e.from + e.to);
  expect(kept).toEqual(["ab", "ac", "de"]); // the top two, then d's and e's own best; "ad" is neither; f has no line at all
});

test("focusing a kind gives all its lines and the kinds they reach", () => {
  const kinds = Object.fromEntries([..."abcd"].map((k) => [k, 10]));
  const links = [
    { source: "a", target: "b", count: 5 },
    { source: "c", target: "a", count: 3 },
    { source: "b", target: "c", count: 9 },
  ];
  const seen = m.focus(m.kindMap(kinds, links), "a");
  expect(seen.edges.map((e) => [e.from, e.to, e.count]).sort()).toEqual([["a", "b", 5], ["a", "c", 3]]);
  expect([...seen.near].sort()).toEqual(["a", "b", "c"]); // the kind itself and what it links to, never d
});

function spots(positions, obstacles = []) {
  const kinds = { hub: 100, a: 5, b: 5, c: 5 };
  const links = [
    { source: "hub", target: "a", count: 900 },
    { source: "hub", target: "b", count: 80 },
    { source: "hub", target: "c", count: 7 },
  ];
  return m.countSpots(m.focus(m.kindMap(kinds, links), "hub").edges, positions, m.kindMap(kinds, links).nodes, obstacles);
}

test("counts sit on their line beside the small end and never on each other or a dot", () => {
  // Three lines leave a big hub in nearly one direction: their counts would pile up beside it.
  const out = spots({ hub: [100, 100], a: [400, 100], b: [400, 110], c: [400, 120] });
  expect(out.map((s) => s.count)).toEqual([900, 80, 7]); // the strongest first
  for (const s of out) expect(s.x).toBeGreaterThan(160); // not crowded against the hub's dot (radius 30)
  out.forEach((s1, i) => {
    for (const s2 of out.slice(i + 1)) {
      // a count is about 24 px wide and 14 tall
      expect(Math.abs(s1.x - s2.x) >= 24 || Math.abs(s1.y - s2.y) >= 14).toBe(true);
    }
  });
});

test("a count with no clear spot is left out rather than drawn on something", () => {
  // lines too short to hold any count
  expect(spots({ hub: [100, 100], a: [140, 100], b: [100, 140], c: [100, 60] })).toEqual([]);
});

test("recent counts what happened per kind inside the window only", () => {
  const days = {
    "2026-11-10": { alpha: 2, beta: 1 },
    "2026-11-02": { alpha: 3 },
    "2026-10-01": { alpha: 40 }, // older than the window
    "2026-11-12": { gamma: 1 },
  };
  expect(m.recent(days, "2026-11-12", 14)).toEqual({ alpha: 5, beta: 1, gamma: 1 });
  expect(m.recent(null, "2026-11-12", 14)).toEqual({});
});

test("clusters are groups of kinds that link among themselves more than the vault as a whole would", () => {
  const kinds = Object.fromEntries(["a1", "a2", "a3", "b1", "b2", "lone"].map((k) => [k, 10]));
  const links = [
    { source: "a1", target: "a2", count: 50 },
    { source: "a2", target: "a3", count: 40 },
    { source: "a1", target: "a3", count: 30 },
    { source: "b1", target: "b2", count: 60 },
    { source: "a1", target: "b1", count: 3 }, // a weak bridge between the groups
    { source: "a1", target: "a1", count: 900 }, // links within a kind say nothing about its neighbours
  ];
  const groups = m.clusters(m.kindMap(kinds, links));
  expect(groups.map((g) => [...g.kinds].sort()).sort()).toEqual([["a1", "a2", "a3"], ["b1", "b2"]]); // the kind with no line is in none
  expect(m.clusters(m.kindMap(kinds, links))).toEqual(groups); // the same every time
  expect(m.clusters(m.kindMap({ x: 1 }, []))).toEqual([]);
});

test("a kind is busy only when it holds a real share of what happened", () => {
  const happened = { a: 114, b: 93, c: 69, d: 6, e: 3, f: 1 }; // 286 in all: a, b, c are over 8%; d is 2%
  const busy = m.busiest(happened);
  expect(busy.map((b) => b.kind)).toEqual(["a", "b", "c"]); // most first
  expect(busy[0].share).toBeGreaterThan(busy[1].share);
  expect(busy[1].share).toBeGreaterThan(busy[2].share);
  expect(busy[2].share).toBeGreaterThanOrEqual(0.08);
  expect(m.busiest({})).toEqual([]);
});

test("one busy kind does not pull every other kind into its group", () => {
  // A hub kind linked to everything, strongly; two pairs that link mostly to each other. The hub joins a pair at most.
  const kinds = Object.fromEntries(["hub", "p1", "p2", "q1", "q2"].map((k) => [k, 10]));
  const links = ["p1", "p2", "q1", "q2"].map((k) => ({ source: "hub", target: k, count: 20 }));
  links.push({ source: "p1", target: "p2", count: 100 }, { source: "q1", target: "q2", count: 100 });
  const groups = m.clusters(m.kindMap(kinds, links));
  expect(Math.max(...groups.map((g) => g.kinds.length))).toBeLessThanOrEqual(3);
  const p = new Set(groups.filter((g) => g.kinds.includes("p1")).flatMap((g) => g.kinds));
  expect(p.has("p1") && p.has("p2")).toBe(true);
});

test("big dots on the map keep a gap between them", () => {
  const kinds = Object.fromEntries([..."abcdefgh"].map((k, i) => [k, 1000 - 100 * i]));
  const links = [];
  for (const a of "abcd") for (const b of "abcd") if (a < b) links.push({ source: a, target: b, count: 500 });
  const graph = m.kindMap(kinds, links);
  const pos = m.settleMap(m.kindMap(kinds, links), { width: 800, height: 520 });
  graph.nodes.forEach((a, i) => {
    for (const b of graph.nodes.slice(i + 1)) {
      const d = Math.hypot(pos[a.uri][0] - pos[b.uri][0], pos[a.uri][1] - pos[b.uri][1]);
      expect(d, `${a.uri} ${b.uri}`).toBeGreaterThanOrEqual(a.radius + b.radius + 10);
    }
  });
});
