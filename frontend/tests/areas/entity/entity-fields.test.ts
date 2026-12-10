import { expect, it } from "vitest";
import {
  fieldRows,
  humanise,
  orderedFields,
  statusContext,
  statusField,
  summaryLine,
  uiHints,
} from "@/areas/entity/lib/entity-fields";
import type { UiKind } from "@/gen/types.gen";

const NOW = new Date(2026, 0, 20, 12);
const kind = (fields: UiKind["fields"], ui: UiKind["ui"] = null, summary: string[] = []): UiKind => ({
  name: "kind-a",
  fields,
  ui,
  summary,
});
const F = [
  { name: "title", type: "string" },
  { name: "alpha", type: "string" },
  { name: "beta", type: "string" },
  { name: "gamma", type: "string" },
];
const labels = (k: UiKind | undefined, values: Record<string, unknown>) => fieldRows(k, values).map((r) => r.label);

it("ui hints are read from the ontology, and an absent block is none", () => {
  expect(uiHints(undefined)).toEqual({ order: [], hide: [], together: [], queue: {} });
  const hints = uiHints(
    kind(F, {
      order: ["b"],
      hide: ["c", 4],
      together: [["a", "b"], []],
      queue: { status: "s", waiting: "w", due: "d" },
    }),
  );
  expect(hints).toEqual({
    order: ["b"],
    hide: ["c"],
    together: [["a", "b"]],
    queue: { status: "s", waiting: "w", due: "d" },
  });
});

it("names read with spaces", () => {
  expect(humanise("part_of")).toBe("part of");
});

it("fields come in ui.order first, then declaration order, each once", () => {
  const k = kind(F, { order: ["gamma", "gamma", "missing"] });
  expect(orderedFields(k).map((f) => f.name)).toEqual(["gamma", "title", "alpha", "beta"]);
  expect(labels(k, { alpha: "1", beta: "2", gamma: "3" })).toEqual(["gamma", "alpha", "beta"]);
});

it("ui.hide drops a field", () => {
  expect(labels(kind(F, { hide: ["beta"] }), { alpha: "1", beta: "2" })).toEqual(["alpha"]);
});

it("the title is never a row", () => {
  expect(labels(kind(F), { title: "T", alpha: "1" })).toEqual(["alpha"]);
});

it("an empty value is no row, but zero and false are values", () => {
  const k = kind([
    { name: "a", type: "int" },
    { name: "b", type: "bool" },
    { name: "c", type: "string" },
    { name: "d", type: "string", many: true },
  ]);
  expect(labels(k, { a: 0, b: false, c: "", d: [] })).toEqual(["a", "b"]);
});

it("a field the kind does not declare is no row", () => {
  expect(labels(kind(F), { alpha: "1", stray: "x" })).toEqual(["alpha"]);
});

it("a long list of links has its own group, a short one is a row", () => {
  const k = kind([{ name: "who", type: "link", many: true }]);
  const refs = (n: number) => Array.from({ length: n }, (_, i) => ({ ref: `a/${i}`, title: `T${i}` }));
  expect(labels(k, { who: refs(3) })).toEqual(["who"]);
  expect(labels(k, { who: refs(4) })).toEqual([]);
});

it("together fields are one row where the first member sits, slots say which are present", () => {
  const k = kind(
    [
      { name: "start", type: "datetime" },
      { name: "mid", type: "string" },
      { name: "end", type: "datetime" },
      { name: "len", type: "int" },
    ],
    { together: [["start", "end", "len"]] },
  );
  const rows = fieldRows(k, { start: "2026-01-01", len: 60, mid: "m" });
  expect(rows.map((r) => [r.label, r.slots])).toEqual([
    ["start", [0, 2]],
    ["mid", [0]],
  ]);
  expect(fieldRows(k, { end: "2026-01-02" })[0]?.slots).toEqual([1]);
});

it("sensitivity is a lock row", () => {
  const k = kind([{ name: "sensitivity", type: "string", enum: ["private"] }]);
  expect(fieldRows(k, { sensitivity: "private" })[0]?.lock).toBe(true);
  expect(fieldRows(kind(F), { alpha: "1" })[0]?.lock).toBe(false);
});

it("the status chip is the queue's status field, else the first classed field with a value", () => {
  const classes = { live: ["x"] };
  const k = kind(
    [
      { name: "first", type: "string", classes },
      { name: "queued", type: "string", classes },
    ],
    { queue: { status: "queued" } },
  );
  expect(statusField(k, { first: "x", queued: "x" })?.field.name).toBe("queued");
  expect(statusField(k, { first: "x" })?.field.name).toBe("first");
  expect(statusField(k, {})).toBeNull();
  expect(statusField(kind(F), { alpha: "1" })).toBeNull();
});

it("the status context is the queue's waiting class and the item's due date", () => {
  const k = kind(F, { queue: { waiting: "live", due: "when" } });
  expect(statusContext(k, { when: "2026-02-01" })).toEqual({ waiting: "live", due: "2026-02-01" });
  expect(statusContext(kind(F), {})).toEqual({ waiting: null, due: null });
});

it("the summary line joins the summary fields in order as text", () => {
  const k = kind(
    [
      { name: "when", type: "datetime" },
      { name: "len", type: "int", format: "duration" },
      { name: "who", type: "link" },
      { name: "tags", type: "string", many: true },
      { name: "ok", type: "bool" },
      { name: "plain", type: "string" },
      { name: "obj", type: "object" },
    ],
    null,
    ["when", "len", "who", "tags", "ok", "plain", "obj", "gone"],
  );
  const values = {
    when: "2026-01-19",
    len: 90,
    who: { ref: "a/b", title: "Robin" },
    tags: ["x", "y"],
    ok: true,
    plain: "p",
    obj: {},
  };
  expect(summaryLine(k, values, NOW)).toBe("yesterday · 1 min 30 s · Robin · x, y · yes · p");
  expect(summaryLine(k, { who: { ref: "a/b" }, len: "n/a", when: "not a date" }, NOW)).toBe("not a date · n/a · a/b");
  expect(summaryLine(undefined, {}, NOW)).toBe("");
});
