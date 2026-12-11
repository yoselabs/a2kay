import { expect, it } from "vitest";
import { isLive, statusShape } from "@/shared/lib/status";

const classes = { "class-x": ["state-1", "state-2"], "class-y": ["state-3"] };
const today = new Date(2026, 11, 10);

it("a value in the queue's waiting class is live", () => {
  expect(isLive("state-1", classes, "class-x")).toBe(true);
  expect(isLive("state-3", classes, "class-x")).toBe(false);
});

it("no value, no classes or no waiting class is never live", () => {
  expect(isLive(null, classes, "class-x")).toBe(false);
  expect(isLive("state-1", null, "class-x")).toBe(false);
  expect(isLive("state-1", classes, null)).toBe(false);
  expect(isLive("state-1", classes, "class-none")).toBe(false);
});

it("a live item with no due date is a dot", () => {
  expect(statusShape({ value: "state-1", classes, waiting: "class-x", today })).toBe("ok");
});

it("a value outside the waiting class, or in no class, is a ring", () => {
  expect(statusShape({ value: "state-3", classes, waiting: "class-x", today })).toBe("idle");
  expect(statusShape({ value: "state-9", classes, waiting: "class-x", today })).toBe("idle");
  expect(statusShape({ value: "state-1", classes, today })).toBe("idle");
});

it("a live item due within two days is a half", () => {
  for (const due of ["2026-12-10", "2026-12-11", "2026-12-12"]) {
    expect(statusShape({ value: "state-1", classes, waiting: "class-x", due, today })).toBe("warn");
  }
  expect(statusShape({ value: "state-1", classes, waiting: "class-x", due: "2026-12-13", today })).toBe("ok");
});

it("a live item past due is a diamond", () => {
  expect(statusShape({ value: "state-1", classes, waiting: "class-x", due: "2026-12-09", today })).toBe("bad");
});

it("an item that is not waiting stays a ring, whatever its due date", () => {
  expect(statusShape({ value: "state-3", classes, waiting: "class-x", due: "2026-01-01", today })).toBe("idle");
});

it("an unreadable or empty due date is no due date", () => {
  expect(statusShape({ value: "state-1", classes, waiting: "class-x", due: "later", today })).toBe("ok");
  expect(statusShape({ value: "state-1", classes, waiting: "class-x", due: null, today })).toBe("ok");
});

it("a caller that knows the item waits (a queue by an empty field) says so with live", () => {
  expect(statusShape({ live: true, today })).toBe("ok");
  expect(statusShape({ live: true, due: "2026-12-01", today })).toBe("bad");
  expect(statusShape({ live: false, due: "2026-12-01", today })).toBe("idle");
});
