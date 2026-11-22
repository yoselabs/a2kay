// The model as the browser receives it (model.js): the owner API's reply is *lean* (an empty list or map is left out of the
// reply, as for an agent), so a kind with no summary or no children arrives without those keys. The page reads the
// contract's real lean reply (contract/samples/ontology_ui.json), so it cannot lean on a key the wire drops.
// Ported from the former tests/ui/test_model.py.
import { expect, test } from "vitest";
import { kindsOf } from "../model.js";
import * as calendar from "../calendar.js";
import * as panels from "../panels.js";
import * as triage from "../triage.js";
import { sample } from "./contract.js";

const LISTS = ["parents", "children", "time", "summary", "fields", "incoming"];
const lean = sample("ontology_ui");
const kinds = () => [...kindsOf(lean).values()];
const byName = (list) => new Map(list.map((k) => [k.name, k]));

test("the wire really leaves empty lists out", () => {
  expect(lean.kinds.some((kind) => LISTS.some((key) => !(key in kind))), "if the wire stops dropping empties, drop model.js too").toBe(true);
});

test("every kind arrives with every list and a storage", () => {
  const all = kinds();
  expect(all).toHaveLength(lean.kinds.length);
  for (const kind of all) {
    expect(LISTS.every((key) => Array.isArray(kind[key])), kind.name).toBe(true);
    expect(["file", "inline"]).toContain(kind.storage);
    expect(kind.fields.every((f) => typeof f.many === "boolean")).toBe(true);
  }
});

test("the row, calendar and queue readers run over every lean kind", () => {
  const all = kinds();
  expect(all.map((k) => panels.fieldsOf(panels.rowSpec(k)))).toHaveLength(all.length);
  expect(calendar.sources(byName(all)).length).toBeGreaterThanOrEqual(1);
  expect(triage.queues(byName(all)).length).toBeGreaterThanOrEqual(1);
});

test("an entity page plans its panels for every lean kind", () => {
  const all = kinds();
  const map = byName(all);
  const planned = all.map((k) => panels.plan({ ref: `${k.name}/1`, links: [], fields: {} }, map));
  expect(planned).toHaveLength(all.length);
});
