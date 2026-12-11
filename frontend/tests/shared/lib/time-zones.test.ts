import { afterEach, describe, expect, it } from "vitest";
import { pulseGrid } from "@/areas/overview/lib/pulse";
import { dayDiff, isoDay, relativeDay, relativeTime, utcDay } from "@/shared/lib/time";

/**
 * The one day rule, pinned per zone. How: `process.env.TZ` is set inside each test (Node re-reads it on assignment, happy-dom
 * leaves `Date` alone) and every clock is an injected `Date`, so no test waits on or reads the real time.
 *
 *   - Day keys are UTC days. `graph_activity` buckets writes by UTC day and clamps later days to today. Owner: `utcDay`, and
 *     `pulseGrid`, whose calendar is UTC (its newest cell is the server's newest key).
 *   - Wording for a due date or an instant ("today", "in 2 days", "overdue", "3 h ago") is the viewer's local calendar day.
 *     Owner: `dayDiff`, `relativeDay`, `relativeTime`; `isoDay` is the local day, for a due date filter.
 */
const original = process.env.TZ;
afterEach(() => {
  if (original === undefined) delete process.env.TZ;
  else process.env.TZ = original;
});
const inZone = (zone: string) => {
  process.env.TZ = zone;
};

const WRITE = new Date("2026-12-10T23:50:00Z");

describe.each(["Europe/Istanbul", "America/Los_Angeles", "UTC", "Pacific/Kiritimati"])("in %s", (zone) => {
  it("a write at 23:50 UTC sits in the pulse cell of its UTC day key", () => {
    inZone(zone);
    const days = { [utcDay(WRITE)]: { "kind-a": 2 } };
    expect(utcDay(WRITE)).toBe("2026-12-10");
    const cell = pulseGrid(days, WRITE).find((c) => c.date === "2026-12-10");
    expect(cell).toMatchObject({ total: 2, top: "kind-a", future: false });
  });

  it("the newest cell is the UTC today, so the server's newest key is never in a future cell", () => {
    inZone(zone);
    const now = new Date("2026-12-11T03:00:00Z"); // 2026-12-11 is a Friday
    const grid = pulseGrid({ "2026-12-11": { "kind-a": 1 } }, now);
    const today = grid.find((c) => c.date === "2026-12-11");
    expect(today).toMatchObject({ total: 1, future: false });
    expect(grid.filter((c) => c.future).map((c) => c.date)).toEqual(["2026-12-12", "2026-12-13"]);
  });

  it("days after today never render as activity, whatever the server sends", () => {
    inZone(zone);
    const now = new Date("2026-12-11T03:00:00Z");
    const grid = pulseGrid({ "2026-12-12": { "kind-a": 5 }, "2026-12-13": { "kind-b": 1 } }, now);
    for (const date of ["2026-12-12", "2026-12-13"]) {
      expect(grid.find((c) => c.date === date)).toMatchObject({ total: 0, top: null, counts: [], future: true });
    }
  });

  it("the grid is 371 cells whose last cell is the Sunday of the UTC week", () => {
    inZone(zone);
    const grid = pulseGrid({}, new Date("2026-12-11T03:00:00Z"));
    expect(grid).toHaveLength(371);
    expect(grid[0]?.date).toBe("2025-12-08");
    expect(grid[370]?.date).toBe("2026-12-13");
  });
});

describe("relative wording is the viewer's local day", () => {
  // 23:50 UTC on the 10th is already the 11th in Istanbul (02:50), still the 10th in Los Angeles (15:50).
  it("Istanbul: a due date of the 11th is today, the 10th is yesterday, the 13th is in 2 days", () => {
    inZone("Europe/Istanbul");
    expect(relativeDay("2026-12-11", WRITE)).toBe("today");
    expect(relativeDay("2026-12-10", WRITE)).toBe("yesterday");
    expect(relativeDay("2026-12-13", WRITE)).toBe("in 2 days");
    expect(dayDiff("2026-12-10", WRITE)).toBe(-1);
    expect(isoDay(WRITE)).toBe("2026-12-11");
  });

  it("Los Angeles: the same instant makes the 10th today and the 11th tomorrow", () => {
    inZone("America/Los_Angeles");
    expect(relativeDay("2026-12-10", WRITE)).toBe("today");
    expect(relativeDay("2026-12-11", WRITE)).toBe("tomorrow");
    expect(dayDiff("2026-12-09", WRITE)).toBe(-1);
    expect(isoDay(WRITE)).toBe("2026-12-10");
  });

  it("an instant 3 h old reads in hours; across local midnight it reads in days", () => {
    inZone("Europe/Istanbul");
    expect(relativeTime("2026-12-10T20:50:00Z", WRITE)).toBe("3 h ago");
    expect(relativeTime("2026-12-10T23:30:00Z", WRITE)).toBe("20 min ago");
    expect(relativeTime("2026-12-08T23:50:00Z", WRITE)).toBe("2 days ago");
  });

  it("an overdue and a due-today check agree with the wording for the same clock", () => {
    inZone("Europe/Istanbul");
    for (const [due, left, words] of [
      ["2026-12-10", -1, "yesterday"],
      ["2026-12-11", 0, "today"],
      ["2026-12-12", 1, "tomorrow"],
    ] as const) {
      expect(dayDiff(due, WRITE)).toBe(left);
      expect(relativeDay(due, WRITE)).toBe(words);
    }
  });
});
