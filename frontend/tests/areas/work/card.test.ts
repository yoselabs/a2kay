import { expect, it } from "vitest";
import { cardMeta, dueStatus, shortDate } from "@/areas/work/lib/card";
import type { UiField, UiKind } from "@/gen/types";

const today = new Date(2026, 0, 20, 12);
const field = (name: string, extra: Partial<UiField> = {}): UiField => ({
  name,
  type: "string",
  many: false,
  ...extra,
});
const kind: UiKind = {
  name: "kind-a",
  fields: [
    field("by", { type: "datetime" }),
    field("flag", { type: "bool" }),
    field("tone"),
    field("tags", { many: true }),
    field("blob", { type: "object" }),
    field("pal", { type: "link" }),
    field("who"),
  ],
  summary: ["by", "flag", "tone", "tags", "blob", "pal"],
};
const meta = (fields: Record<string, unknown>, live = true) =>
  cardMeta({ kind, due: "by", owner: "who", link: kind.fields?.[5], fields, live, today });

it("a date is written day and short month; anything else is no date", () => {
  expect(shortDate("2026-01-18")).toBe("18 Jan");
  expect(shortDate("soon")).toBeNull();
  expect(shortDate(null)).toBeNull();
});

it.each([
  ["2026-01-18", true, "bad", "overdue 2 d"],
  ["2026-01-20", true, "warn", "due today"],
  ["2026-01-21", true, "warn", "due tomorrow"],
  ["2026-01-25", true, "ok", "25 Jan"],
  ["2026-01-18", false, "idle", "18 Jan"],
])("a due date of %s (waiting: %s) is the %s shape and reads %s", (due, live, shape, label) => {
  expect(dueStatus({ due, live, today })).toEqual({ shape, label });
});

it("no due date is no status", () => {
  expect(dueStatus({ due: undefined, live: true, today })).toBeNull();
});

it("the meta line follows the summary, then the owner, then the link, and skips what has no place on a card", () => {
  const items = meta({
    by: "2026-01-18",
    flag: "true",
    tone: "soon",
    tags: ["x"],
    blob: { a: 1 },
    pal: "person/ada",
    who: "Acme",
  });
  expect(items.map((i) => `${i.type}:${i.key}`)).toEqual([
    "due:by",
    "flag:flag",
    "value:tone",
    "value:who",
    "link:pal",
  ]);
  expect(items.find((i) => i.type === "flag")).toMatchObject({ label: "flag" });
  expect(items.find((i) => i.type === "link")).toMatchObject({ ref: "person/ada", title: "person/ada" });
});

it("an empty value, a false flag and a missing link are left out", () => {
  expect(meta({ by: "", flag: false, tone: "", pal: [], who: [] })).toEqual([]);
  expect(meta({ flag: "false" })).toEqual([]);
});

it("a link may come as a list or as a ref with a title", () => {
  expect(meta({ pal: ["person/ada", "person/bo"] }).at(-1)).toMatchObject({ ref: "person/ada" });
  expect(meta({ pal: { ref: "person/ada", title: "Ada" } }).at(-1)).toMatchObject({ title: "Ada" });
  expect(meta({ pal: { ref: "person/ada" } }).at(-1)).toMatchObject({ title: "person/ada" });
  expect(meta({ pal: 3 })).toEqual([]);
});

it("a date that is no date gives no due item", () => {
  expect(meta({ by: "whenever" })).toEqual([]);
});
