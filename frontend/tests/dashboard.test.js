// The home dashboard's numbers (dashboard.js): kind tiles, the year heatmap and the growth chart, from the shape
// graph_activity returns. Pure; no kind is named, so the cases use made-up ones. Ported from the former tests/ui/test_dashboard.py.
import { expect, test } from "vitest";
import * as m from "../dashboard.js";

const ACTIVITY = {
  kinds: { call: 3, note: 9, task: 3 },
  days: { "2026-11-10": { call: 2, note: 1 }, "2026-11-12": { note: 4 }, "2026-06-01": { task: 1 } },
  months: { "2026-09": { call: 1 }, "2026-11": { call: 2, note: 5 } },
};

test("tiles list every kind, biggest first then by name", () => {
  expect(m.tiles(ACTIVITY.kinds)).toEqual([
    { kind: "note", count: 9 },
    { kind: "call", count: 3 },
    { kind: "task", count: 3 },
  ]);
});

test("a missing map is no tiles because the wire leaves empties out", () => {
  expect(m.tiles(null)).toEqual([]);
  expect(m.heat(null, "2026-11-12").total).toBe(0);
  expect(m.growth(null)).toEqual([]);
});

test("the heatmap is weeks of seven days ending on the week of today and counts each day", () => {
  const heat = m.heat(ACTIVITY.days, "2026-11-12");
  expect(heat.weeks.every((week) => week.length === 7)).toBe(true);
  expect(heat.weeks).toHaveLength(53);
  const flat = Object.fromEntries(heat.weeks.flat().map((cell) => [cell.date, cell]));
  expect(flat["2026-11-10"].count).toBe(3);
  expect(flat["2026-11-12"].count).toBe(4);
  expect(flat["2026-11-11"].count).toBe(0);
  expect(flat["2026-06-01"].count).toBe(1);
  expect(heat.max).toBe(4);
  expect(heat.total).toBe(8);
  expect(heat.weeks.at(-1)[3].date).toBe("2026-11-12"); // a Thursday, Monday first
  expect([flat["2026-11-11"], flat["2026-06-01"], flat["2026-11-12"]].map((c) => c.level)).toEqual([0, 1, 4]);
});

test("a day after today is not drawn", () => {
  const heat = m.heat({}, "2026-11-12");
  expect(heat.weeks.flat().filter((c) => c.date > "2026-11-12" && !c.future)).toEqual([]);
});

test("growth runs month by month with empty months filled and a running total", () => {
  expect(m.growth(ACTIVITY.months)).toEqual([
    { month: "2026-09", added: 1, total: 1 },
    { month: "2026-10", added: 0, total: 1 },
    { month: "2026-11", added: 7, total: 8 },
  ]);
});

test("a chart maps a series into its box", () => {
  const chart = m.line([0, 5, 10], 200, 100);
  expect(chart.max).toBe(10);
  expect(chart.points).toEqual([[0, 100], [100, 50], [200, 0]]);
});

test("growth starts where the vault does, not at a lone old date", () => {
  // One entity dated 1937 must not stretch the chart over ninety empty years: months before the first holding 1% of the
  // dated entities fold into the starting total, which stays the true running total.
  const series = m.growth({ "1937-01": { note: 1 }, "2025-01": { note: 50 }, "2025-02": { note: 49 } });
  expect(series.map((s) => s.month)).toEqual(["2025-01", "2025-02"]);
  expect(series.map((s) => s.total)).toEqual([51, 100]);
  expect(series.map((s) => s.added)).toEqual([50, 49]);
});
