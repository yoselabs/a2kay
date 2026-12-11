import { expect, it } from "vitest";
import { boardKinds, cardFieldNames, lanesOf, openClass } from "@/areas/work/lib/board";
import type { UiField, UiKind } from "@/gen/types";

const field = (name: string, extra: Partial<UiField> = {}): UiField => ({
  name,
  type: "string",
  many: false,
  ...extra,
});
const state = field("state", {
  enum: ["new", "going", "done", "gone"],
  classes: { live: ["new", "going"], over: ["done", "gone"] },
});
const kind = (extra: Partial<UiKind> = {}, ui: unknown = { options: { board: "state" } }): UiKind => ({
  name: "kind-a",
  storage: "file",
  fields: [
    field("title"),
    state,
    field("when-due"),
    field("owner"),
    field("pal", { type: "link" }),
    field("pals", { type: "link", many: true }),
  ],
  summary: ["when-due"],
  ui: ui as UiKind["ui"],
  ...extra,
});
const board = (k: UiKind) => boardKinds([k])[0] as NonNullable<ReturnType<typeof boardKinds>[number]>;

it("a board is a kind whose options name an enum field; an inline kind or a field with no enum draws none", () => {
  const plain = field("plain");
  expect(boardKinds([kind(), kind({ name: "kind-b", storage: "inline" })]).map((b) => b.name)).toEqual(["kind-a"]);
  expect(boardKinds([kind({ fields: [plain] }, { options: { board: "plain" } })])).toEqual([]);
  expect(boardKinds([kind({}, { options: { board: "missing" } }), kind({}, null), kind({}, { options: 1 })])).toEqual(
    [],
  );
});

it("the lanes are the enum values in order, the open class open and the others folded", () => {
  const withQueue = kind({}, { options: { board: "state" }, queue: { status: "state", waiting: "over" } });
  expect(lanesOf(board(withQueue)).map((l) => `${l.value}:${l.open}`)).toEqual([
    "new:false",
    "going:false",
    "done:true",
    "gone:true",
  ]);
});

it("with no queue the first class listed is the open one (D4)", () => {
  expect(openClass(board(kind()))).toBe("live");
  expect(lanesOf(board(kind())).map((l) => l.open)).toEqual([true, true, false, false]);
  const swapped = field("state", { enum: state.enum, classes: { over: ["done", "gone"], live: ["new", "going"] } });
  expect(openClass(board(kind({ fields: [swapped] })))).toBe("over");
});

it("the kind's own word for the open class (ui.options.open) beats the queue and the order of the classes", () => {
  const said = kind({}, { options: { board: "state", open: "over" }, queue: { status: "state", waiting: "live" } });
  expect(openClass(board(said))).toBe("over");
  expect(lanesOf(board(said)).map((l) => l.open)).toEqual([false, false, true, true]);
});

it("an open hint that names no class of the board field is not followed", () => {
  expect(openClass(board(kind({}, { options: { board: "state", open: "nowhere" } })))).toBe("live");
  expect(openClass(board(kind({}, { options: { board: "state", open: 3 } })))).toBe("live");
});

it("a queue that reads another field does not decide the lanes", () => {
  const other = kind({}, { options: { board: "state" }, queue: { status: "elsewhere", waiting: "over" } });
  expect(openClass(board(other))).toBe("live");
});

it("a value in no class stays open, and a board with no classes is all open", () => {
  const loose = field("state", { enum: ["a", "b", "c"], classes: { live: ["a"], over: ["b"] } });
  expect(lanesOf(board(kind({ fields: [loose] }))).map((l) => l.open)).toEqual([true, false, true]);
  const none = field("state", { enum: ["a", "b"] });
  expect(lanesOf(board(kind({ fields: [none] }))).map((l) => l.open)).toEqual([true, true]);
});

it("a card asks for the summary, the queue's owner and due, and the first single link", () => {
  const q = kind(
    {},
    { options: { board: "state" }, queue: { status: "state", waiting: "live", owner: "owner", due: "when-due" } },
  );
  expect(cardFieldNames(board(q))).toEqual(["when-due", "owner", "pal"]);
  expect(cardFieldNames(board(kind()))).toEqual(["when-due", "pal"]);
});
