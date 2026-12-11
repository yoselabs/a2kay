import { expect, it } from "vitest";
import { dayDiff, formatDuration, isoDay, parseWhen, relativeDay, relativeTime } from "@/shared/lib/time";

const NOW = new Date(2026, 11, 10, 15, 30); // 10 Dec 2026, local afternoon

it("a date or a datetime parses; anything else is no date", () => {
  expect(parseWhen("2026-12-10")?.getDate()).toBe(10);
  expect(parseWhen("2026-12-10T08:00:00Z")).toBeInstanceOf(Date);
  expect(parseWhen("not a date")).toBeNull();
  expect(parseWhen("")).toBeNull();
  expect(parseWhen(42)).toBeNull();
  expect(parseWhen(null)).toBeNull();
});

it("a date-only value is the owner's local day, whatever the zone", () => {
  expect(dayDiff("2026-12-10", NOW)).toBe(0);
  expect(dayDiff("2026-12-12", NOW)).toBe(2);
  expect(dayDiff("2026-12-07", NOW)).toBe(-3);
});

it("the clock time of day does not move the day count", () => {
  const dawn = new Date(2026, 11, 10, 0, 5);
  const night = new Date(2026, 11, 10, 23, 55);
  expect(relativeDay("2026-12-09", dawn)).toBe("yesterday");
  expect(relativeDay("2026-12-09", night)).toBe("yesterday");
});

it.each([
  ["2026-12-10", "today"],
  ["2026-12-09", "yesterday"],
  ["2026-12-11", "tomorrow"],
  ["2026-12-07", "3 days ago"],
  ["2026-12-15", "in 5 days"],
  ["2026-12-03", "1 week ago"],
  ["2026-11-19", "3 weeks ago"],
  ["2026-12-24", "in 2 weeks"],
  ["2026-10-10", "2 months ago"],
  ["2026-11-05", "1 month ago"],
  ["2027-03-10", "in 3 months"],
  ["2025-12-10", "1 year ago"],
  ["2023-12-10", "3 years ago"],
])("%s reads %s", (when, text) => {
  expect(relativeDay(when, NOW)).toBe(text);
});

it("a value that is no date has no relative text", () => {
  expect(relativeDay("soon", NOW)).toBeNull();
});

it.each([
  [0, "0 s"],
  [45, "45 s"],
  [60, "1 min"],
  [3120, "52 min"],
  [3600, "1 h"],
  [3900, "1 h 5 min"],
  [90000, "1 d 1 h"],
  [86400, "1 d"],
])("%i seconds is %s", (seconds, text) => {
  expect(formatDuration(seconds)).toBe(text);
});

it("a negative or fractional duration is rounded to whole seconds, floor at zero", () => {
  expect(formatDuration(-5)).toBe("0 s");
  expect(formatDuration(59.6)).toBe("1 min");
});

it.each([
  ["2026-12-10T15:30:00", "just now"],
  ["2026-12-10T15:18:00", "12 min ago"],
  ["2026-12-10T12:29:00", "3 h ago"],
  ["2026-12-09T15:00:00", "yesterday"], // a day or more: the day word
  ["2026-12-10", "today"],
  ["2026-12-11T09:00:00", "tomorrow"], // in the future: the day word
  ["x", null],
])("a write at %s is %s", (when, text) => {
  expect(relativeTime(when, NOW)).toBe(text);
});

it("a day is written as year-month-day in the owner's own zone", () => {
  expect(isoDay(new Date(2026, 8, 5))).toBe("2026-09-05");
});
