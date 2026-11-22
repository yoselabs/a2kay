// A kind's look (look.js, ADR 0082): colour and icon derived from its name and shape, never from a table, so a kind the UI
// has never seen is drawn like every other and keeps the same look from one load to the next. Ported from the former tests/ui/test_look.py.
import { expect, test } from "vitest";
import * as m from "../look.js";

const TONES = new Set(["sky", "violet", "emerald", "amber", "rose", "slate"]);
const looks = (kinds) => kinds.map(([name, shape]) => m.look(name, shape));

test("a kind gets a tone from the palette and the same one every time", () => {
  const first = looks([["telescope", "leaf"]]);
  const again = looks([["telescope", "leaf"]]);
  expect(first).toEqual(again);
  expect(TONES.has(first[0].tone)).toBe(true);
});

test("a plugin kind is styled by its kind name", () => {
  const [plain, scoped] = looks([["harbor", "leaf"], ["acme.harbor", "leaf"]]);
  expect(plain).toEqual(scoped);
});

test("the icon is the kind's letter whatever its shape", () => {
  const [leaf, container] = looks([["harbor", "leaf"], ["harbor", "container"]]);
  expect(leaf.icon).toBe("H");
  expect(container).toEqual(leaf);
});

test("kinds spread over more than one tone", () => {
  const names = ["conversation", "person", "project", "task", "decision", "note", "source", "ask"];
  expect(new Set(looks(names.map((n) => [n, "leaf"])).map((l) => l.tone)).size).toBeGreaterThanOrEqual(3);
});
