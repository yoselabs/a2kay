import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { FieldValue, isEmptyValue } from "../src/components/field-value";
import type { UiField } from "../src/gen/types.gen";

afterEach(cleanup);
const NOW = new Date(2026, 11, 10, 9, 0);
const show = (field: UiField, value: unknown, context?: { waiting?: string | null; due?: string | null }) =>
  render(<FieldValue field={field} value={value} now={NOW} context={context} />).container;

it("an absent value draws nothing; zero and false are values", () => {
  for (const empty of [null, undefined, "", [], {}]) {
    expect(isEmptyValue(empty)).toBe(true);
    expect(show({ type: "string" }, empty).childElementCount).toBe(0);
  }
  expect(isEmptyValue(0)).toBe(false);
  expect(isEmptyValue(false)).toBe(false);
  expect(show({ type: "int" }, 0).textContent).toBe("0");
  expect(show({ type: "bool" }, false).textContent).toBe("no");
});

it("a string is its text, never markup", () => {
  const root = show({ type: "string" }, "<b>bold</b>");
  expect(root.querySelector("b")).toBeNull();
  expect(root.textContent).toBe("<b>bold</b>");
});

it("a bool says yes or no", () => {
  expect(show({ type: "bool" }, true).textContent).toBe("yes");
});

it("a number reads as itself", () => {
  expect(show({ type: "int" }, 1284).textContent).toBe("1284");
});

it("a datetime reads as days from today, with the written value on hover", () => {
  const time = show({ type: "datetime" }, "2026-12-07T14:00:00Z").querySelector("time");
  expect(time?.textContent).toBe("3 days ago");
  expect(time?.getAttribute("title")).toBe("2026-12-07T14:00:00Z");
  expect(time?.getAttribute("datetime")).toBe("2026-12-07T14:00:00Z");
});

it("a date reads as today, tomorrow, or in a week", () => {
  expect(show({ type: "datetime" }, "2026-12-10").textContent).toBe("today");
  expect(show({ type: "datetime" }, "2026-12-11").textContent).toBe("tomorrow");
  expect(show({ type: "datetime" }, "2026-12-17").textContent).toBe("in 1 week");
});

it("a datetime that is no date is shown as written", () => {
  const root = show({ type: "datetime" }, "someday");
  expect(root.querySelector("time")).toBeNull();
  expect(root.textContent).toBe("someday");
});

it("a duration in seconds reads in units", () => {
  expect(show({ type: "int", format: "duration" }, 3120).textContent).toBe("52 min");
});

it("a format the UI does not know leaves the value as it is", () => {
  expect(show({ type: "int", format: "unknown-format" }, 7).textContent).toBe("7");
});

it("a many string is a row of tags", () => {
  const tags = [...show({ type: "string", many: true }, ["alpha", "beta"]).querySelectorAll("[data-slot=tag]")];
  expect(tags.map((t) => t.textContent)).toEqual(["alpha", "beta"]);
});

it("a plain enum is its text; an enum with classes is a status with a shape", () => {
  expect(show({ type: "string", enum: ["a", "b"] }, "a").querySelector("[data-slot=status]")).toBeNull();
  const field: UiField = { type: "string", enum: ["v1", "v2"], classes: { "class-x": ["v1"], "class-y": ["v2"] } };
  const live = show(field, "v1", { waiting: "class-x" }).querySelector("[data-slot=status]");
  expect(live?.textContent).toBe("v1");
  expect(live?.getAttribute("data-shape")).toBe("ok");
  expect(
    show(field, "v2", { waiting: "class-x" }).querySelector("[data-slot=status]")?.getAttribute("data-shape"),
  ).toBe("idle");
});

it("the status of a waiting value follows its due date", () => {
  const field: UiField = { type: "string", classes: { "class-x": ["v1"] } };
  const shapeFor = (due: string) =>
    show(field, "v1", { waiting: "class-x", due }).querySelector("[data-slot=status]")?.getAttribute("data-shape");
  expect(shapeFor("2026-12-11")).toBe("warn");
  expect(shapeFor("2026-12-01")).toBe("bad");
  expect(shapeFor("2027-01-01")).toBe("ok");
});

it("a link is the title of the entity it points to, to its page", () => {
  const a = show({ type: "link" }, { ref: "kind-a/item-1", title: "First item" }).querySelector("a");
  expect(a?.textContent).toBe("First item");
  expect(a?.getAttribute("href")).toBe("/ui/e/kind-a/item-1");
});

it("a link with no title shows its ref; a bare ref string is a link too", () => {
  expect(show({ type: "link" }, { ref: "kind-a/item-1" }).querySelector("a")?.textContent).toBe("kind-a/item-1");
  expect(show({ type: "link" }, "kind-b/item-2").querySelector("a")?.getAttribute("href")).toBe("/ui/e/kind-b/item-2");
});

it("a link to a withheld entity is a grey ring and the word private, not a link", () => {
  const root = show({ type: "link" }, { ref: "kind-a/item-1", sensitivity: "private" });
  expect(root.querySelector("a")).toBeNull();
  const status = root.querySelector("[data-slot=status]");
  expect(status?.textContent).toBe("private");
  expect(status?.getAttribute("data-shape")).toBe("idle");
});

it("a many link is one link each", () => {
  const root = show({ type: "link", many: true }, [
    { ref: "kind-a/one", title: "One" },
    { ref: "kind-b/two", title: "Two" },
  ]);
  expect([...root.querySelectorAll("a")].map((a) => a.textContent)).toEqual(["One", "Two"]);
});

it("an object is a disclosure that counts its entries and shows each as text", () => {
  const root = show({ type: "object" }, { k1: "v1", k2: { deep: [1, 2] }, k3: 3, k4: false });
  expect(root.querySelector("summary")?.textContent).toBe("4 items");
  expect([...root.querySelectorAll("dt")].map((d) => d.textContent)).toEqual(["k1", "k2", "k3", "k4"]);
  expect([...root.querySelectorAll("dd")].map((d) => d.textContent)).toEqual(["v1", '{"deep":[1,2]}', "3", "false"]);
});

it("an object of one entry says item, and a list of rows counts its rows", () => {
  expect(show({ type: "object" }, { only: "x" }).querySelector("summary")?.textContent).toBe("1 item");
  const rows = show({ type: "inline", many: true }, [{ a: 1 }, { a: 2 }]);
  expect(rows.querySelector("summary")?.textContent).toBe("2 items");
});

it("a value whose shape does not fit its type is shown as text", () => {
  expect(show({ type: "object" }, "just text").textContent).toBe("just text");
  expect(show({ type: "link" }, 42).textContent).toBe("42");
});

it("a field with no type is read from the value", () => {
  expect(show({}, "plain").textContent).toBe("plain");
});
