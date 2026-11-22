// The vault growing (evolve.js): the months to step through and the graph as of a month. Ported from the evolve cases of the former
// tests/ui/test_graph.py (the restLayout case drives simulate.js too).
import { expect, test } from "vitest";
import * as m from "../evolve.js";
import { graph } from "../graph.js";
import { restLayout, simulate } from "../simulate.js";
import { twoClusters, uri } from "./fixtures.js";

const SIZE = { width: 600, height: 400 };

/** A walk of notes n0, n1... in a chain, each with a day (or none), and the dates by uri. */
function dated(...days) {
  const u = (i) => `kay://entity/note/n${i}`;
  const walk = {
    nodes: days.map((_, i) => u(i)),
    titles: {},
    truncated: false,
    edges: days.slice(1).map((_, i) => ({ source_uri: u(i + 1), target_uri: u(i), edge_type: "mention" })),
  };
  const dates = Object.fromEntries(days.flatMap((day, i) => (day ? [[u(i), day]] : [])));
  return { g: graph(walk, null), dates };
}

test("the months to step through run from the first day to the last with quiet months kept", () => {
  expect(m.monthsOf({ a: "2025-11-20", b: "2026-02-03" })).toEqual(["2025-11", "2025-12", "2026-01", "2026-02"]);
  expect(m.monthsOf({})).toEqual([]);
});

test("a long history is thinned to a few steps that keep the first and the last month", () => {
  const months = Array.from({ length: 240 }, (_, i) => `${2000 + Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, "0")}`);
  const out = m.thin(months, 48);
  expect(out.length).toBeLessThanOrEqual(48);
  expect(out[0]).toBe(months[0]);
  expect(out.at(-1)).toBe(months.at(-1));
  expect(out).toEqual([...out].sort());
});

test("the graph at a month holds only what was dated by then and the lines between those", () => {
  const { g, dates } = dated("2026-01-10", "2026-02-05", "2026-03-30", null);
  const jan = m.asOf(g, dates, "2026-01");
  expect(jan.nodes.map((n) => n.uri)).toEqual(["kay://entity/note/n0"]);
  expect(jan.edges).toEqual([]);
  const mar = m.asOf(g, dates, "2026-03");
  expect(mar.nodes.map((n) => n.uri)).toEqual([0, 1, 2].map((i) => `kay://entity/note/n${i}`)); // the undated one waits for today
  expect(mar.edges).toHaveLength(2);
  expect(m.asOf(g, dates, null).nodes).toHaveLength(4);
});

test("a node keeps its size while the vault grows", () => {
  const { g, dates } = dated("2026-01-10", "2026-02-05", "2026-03-30");
  const radii = ["2026-02", "2026-03", null].map((mo) => m.asOf(g, dates, mo).nodes.find((n) => n.uri.endsWith("n1")).radius);
  expect(new Set(radii).size).toBe(1);
});

test("a month has a name and today is called today", () => {
  expect([m.monthName("2026-07"), m.monthName(null)]).toEqual(["July 2026", "Today"]);
});

test("a node that appears later starts at its anchor and the ones already there hardly move", () => {
  const whole = graph(twoClusters(), null);
  const rest = restLayout(whole, SIZE);
  const head = whole.nodes.slice(0, 4);
  const has = (u) => head.some((n) => n.uri === u);
  const first = { ...whole, nodes: head, edges: whole.edges.filter((e) => has(e.from) && has(e.to)) };
  const pos = {};
  const s = simulate(first, pos, SIZE, () => {}, { anchors: rest });
  s.step(120);
  const before = { ...pos };
  s.replace(whole, 0.15);
  const born = { ...pos };
  s.step(40);
  const gap = (n) => Math.hypot(pos[n.uri][0] - before[n.uri][0], pos[n.uri][1] - before[n.uri][1]);
  const moved = Math.max(...first.nodes.map(gap));
  const late = whole.nodes[5].uri;
  s.stop();
  expect(moved).toBeLessThan(25); // a reveal does not rearrange what is already drawn
  expect(Math.hypot(born[late][0] - rest[late][0], born[late][1] - rest[late][1])).toBeLessThan(8); // the new node begins on its own place
});
