import { expect, it } from "vitest";
import { asRef, incomingGroups, kindOf, outGroups, refsOf } from "@/areas/entity/lib/entity-links";
import type { LinkRow, UiKind } from "@/gen/types";

const kind = (over: Partial<UiKind>): UiKind => ({ name: "kind-a", ...over });
const one = { name: "owner", type: "link", link_to: ["kind-b"] };
const many = { name: "peers", type: "link", many: true, link_to: ["kind-b", "kind-c"] };
const out = (edge: string, ref: string | null, over: Partial<LinkRow> = {}): LinkRow => ({
  dir: "out",
  edge,
  ref,
  ...over,
});

it("a ref is the part before the slash; a value is a ref when it is a string or has one", () => {
  expect(kindOf("kind-b/x")).toBe("kind-b");
  expect(asRef("kind-b/x")).toEqual({ ref: "kind-b/x" });
  expect(asRef({ ref: "kind-b/x", title: "X" })).toEqual({ ref: "kind-b/x", title: "X" });
  expect(asRef(4)).toBeNull();
  expect(asRef(null)).toBeNull();
  expect(refsOf([{ ref: "a/1" }, "a/2", 3, ""])).toEqual([{ ref: "a/1" }, { ref: "a/2" }]);
});

it("each link field with a value is a group: its heading, the kinds it points to, a kind note only when there are several", () => {
  const groups = outGroups(
    kind({ fields: [one, many] }),
    { owner: { ref: "kind-b/o", title: "Olga" }, peers: ["kind-b/p", { ref: "kind-c/q", title: "Q" }] },
    [],
  );
  expect(groups.map((g) => [g.key, g.heading, g.sub])).toEqual([
    ["owner", "owner", "kind-b"],
    ["peers", "peers", "kind-b, kind-c"],
  ]);
  expect(groups[0]?.rows).toEqual([{ ref: "kind-b/o", title: "Olga", withheld: false, note: "" }]);
  expect(groups[1]?.rows.map((r) => r.note)).toEqual(["kind-b", "kind-c"]);
});

it("a link field with no value, or a hidden one, is no group", () => {
  const k = kind({ fields: [one, many], ui: { hide: ["peers"] } });
  expect(outGroups(k, { peers: ["kind-b/p"] }, [])).toEqual([]);
});

it("a private ref with no title is a withheld row", () => {
  const groups = outGroups(kind({ fields: [one] }), { owner: { ref: "kind-b/o", sensitivity: "private" } }, []);
  expect(groups[0]?.rows[0]?.withheld).toBe(true);
});

it("outgoing edges the fields do not hold are groups; mentions come last, once each; unresolved and incoming rows are left out", () => {
  const links = [
    out("mention", "kind-b/m", { title: "M" }),
    out("mention", "kind-b/m", { title: "M" }),
    out("mention", null, { text: "ghost" }),
    out("tests", "kind-c/t", { title: "T" }),
    { dir: "in" as const, edge: "mention", ref: "kind-d/z", title: "Z" },
    out("owner", "kind-b/o"),
  ];
  const groups = outGroups(kind({ fields: [one] }), { owner: "kind-b/o" }, links);
  expect(groups.map((g) => g.key)).toEqual(["owner", "tests", "mention"]);
  expect(groups[2]).toMatchObject({ heading: "mentions", sub: "from the body" });
  expect(groups[2]?.rows).toHaveLength(1);
});

it("incoming groups come from the ontology, once each, and ui.order pulls a field forward", () => {
  const incoming = [
    { kind: "kind-b", field: "a" },
    { kind: "kind-b", field: "a" },
    { kind: "kind-c", field: "z" },
    { kind: "kind-d", field: "m" },
    { kind: "", field: "x" },
  ];
  expect(incomingGroups(kind({ incoming })).map((g) => g.key)).toEqual(["kind-b.a", "kind-c.z", "kind-d.m"]);
  expect(incomingGroups(kind({ incoming, ui: { order: ["m", "z"] } })).map((g) => g.key)).toEqual([
    "kind-d.m",
    "kind-c.z",
    "kind-b.a",
  ]);
  expect(incomingGroups(undefined)).toEqual([]);
});

it("an inline kind has no incoming group: find takes no inline kind as a type", () => {
  const incoming = [
    { kind: "kind-b", field: "a" },
    { kind: "kind-i", field: "p" },
  ];
  const kinds = [kind({ name: "kind-b" }), kind({ name: "kind-i", storage: "inline" })];
  expect(incomingGroups(kind({ incoming }), kinds).map((g) => g.key)).toEqual(["kind-b.a"]);
});
