import { expect, it } from "vitest";
import { isoDay, pulseGrid } from "@/areas/overview/lib/pulse";

const today = new Date(2026, 0, 15); // a Thursday

it("the grid is 53 weeks of 7 days, Monday first, ending with the week of today", () => {
  const grid = pulseGrid({}, today);
  expect(grid).toHaveLength(53 * 7);
  expect(grid[0]?.date).toBe("2025-01-13"); // a Monday, 52 weeks before the Monday of today's week
  expect(grid[grid.length - 1]?.date).toBe("2026-01-18");
  expect(grid.filter((c) => c.future).map((c) => c.date)).toEqual(["2026-01-16", "2026-01-17", "2026-01-18"]);
});

it("a day is lit with the kind written most that day, ties by name, and lists every kind by count", () => {
  const days = { "2026-01-15": { "kind-b": 2, "kind-a": 2, "kind-c": 1 }, "2026-01-14": { "kind-c": 3 } };
  const cells = pulseGrid(days, today);
  const day = cells.find((c) => c.date === "2026-01-15");
  expect(day).toMatchObject({
    total: 5,
    top: "kind-a",
    counts: [
      ["kind-a", 2],
      ["kind-b", 2],
      ["kind-c", 1],
    ],
  });
  expect(cells.find((c) => c.date === "2026-01-13")).toMatchObject({ total: 0, top: null, counts: [], hi: false });
});

it("a day is high only above the 90th percentile of the year's busy days", () => {
  const days: Record<string, Record<string, number>> = {};
  for (let n = 1; n <= 10; n++) days[`2026-01-${String(n).padStart(2, "0")}`] = { "kind-a": n };
  const high = pulseGrid(days, today).filter((c) => c.hi);
  expect(high.map((c) => c.date)).toEqual(["2026-01-10"]);
});

it("a single busy day is not high: there is nothing to rise above", () => {
  expect(pulseGrid({ "2026-01-15": { "kind-a": 9 } }, today).some((c) => c.hi)).toBe(false);
});

it("days outside the window are not drawn", () => {
  expect(pulseGrid({ "2024-01-15": { "kind-a": 9 } }, today).some((c) => c.total > 0)).toBe(false);
});

it("a day is written as year-month-day in the owner's own zone", () => {
  expect(isoDay(new Date(2026, 8, 5))).toBe("2026-09-05");
});
