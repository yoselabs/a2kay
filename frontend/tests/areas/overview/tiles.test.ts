import { expect, it } from "vitest";
import { kindTiles } from "@/areas/overview/lib/tiles";
import type { UiKind } from "@/gen/types.gen";

// Names are fictional: the tiles are derived from whatever the ontology says (ADR 0082).
const kind = (name: string, group: string | undefined, extra: Partial<UiKind> = {}): UiKind => ({
  name,
  group,
  shape: "leaf",
  storage: "file",
  ...extra,
});
const kinds = [
  kind("kind-s", "sys"),
  kind("kind-a", "work", { shape: "container" }),
  kind("kind-b", "work"),
  kind("kind-c", "people"),
  kind("kind-d", "work"),
  kind("kind-row", undefined, { storage: "inline" }),
];

it("tiles follow the groups in the order the ontology first shows them, biggest first inside a group, ties by name", () => {
  const { tiles } = kindTiles(kinds, { "kind-a": 5, "kind-b": 9, "kind-c": 1, "kind-d": 5, "kind-s": 2 }, {});
  expect(tiles.map((t) => t.name)).toEqual(["kind-s", "kind-b", "kind-a", "kind-d", "kind-c"]);
});

it("a kind with no entity folds into the empty list, and an inline kind is never listed", () => {
  const { tiles, empty } = kindTiles(kinds, { "kind-a": 5, "kind-row": 40 }, {});
  expect(tiles.map((t) => t.name)).toEqual(["kind-a"]);
  expect(empty).toEqual(["kind-s", "kind-b", "kind-d", "kind-c"]);
});

it("a tile carries its group, shape, count and the last day anything of it was written", () => {
  const days = {
    "2026-01-03": { "kind-a": 1 },
    "2026-01-09": { "kind-a": 2, "kind-b": 1 },
    "2026-01-12": { "kind-b": 1 },
    "2026-01-14": { "kind-a": 0 },
  };
  const { tiles } = kindTiles(kinds, { "kind-a": 3, "kind-b": 2 }, days);
  expect(tiles).toEqual([
    { name: "kind-a", group: "work", shape: "container", count: 3, lastWrite: "2026-01-09" },
    { name: "kind-b", group: "work", shape: "leaf", count: 2, lastWrite: "2026-01-12" },
  ]);
});

it("a kind with entities but no day in the window has no last write", () => {
  expect(kindTiles(kinds, { "kind-c": 4 }, {}).tiles[0]?.lastWrite).toBeNull();
});
