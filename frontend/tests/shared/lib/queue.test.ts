import { expect, it } from "vitest";
import type { UiKind } from "@/gen/types";
import { attentionCountArgs, attentionWhere, overdueCountArgs, queueKinds } from "@/shared/lib/queue";

// Fictional kinds: the queue is read from whatever the ontology says (ADR 0082).
const kind = (name: string, ui: unknown, extra: Partial<UiKind> = {}): UiKind => ({
  name,
  storage: "file",
  ui: ui as UiKind["ui"],
  ...extra,
});
const status = { status: "state", waiting: "live", owner: "who", due: "by" };
const kinds = [
  kind("kind-a", { queue: status }),
  kind("kind-b", { queue: { empty: "answer" } }),
  kind("kind-c", { queue: { status: "state" } }), // no waiting class: not a queue
  kind("kind-d", { queue: { empty: "" } }),
  kind("kind-e", { queue: "yes" }),
  kind("kind-f", null),
  kind("kind-row", { queue: status }, { storage: "inline" }),
];

it("a queue is a status with a waiting class, or a field that is still empty; anything else, and an inline kind, is none", () => {
  expect(queueKinds(kinds).map((q) => q.name)).toEqual(["kind-a", "kind-b"]);
});

it("a queue keeps the fields it names, and only the ones of its own form", () => {
  const [a, b] = queueKinds(kinds);
  expect(a).toMatchObject({ status: "state", waiting: "live", empty: null, owner: "who", due: "by" });
  expect(b).toMatchObject({ status: null, waiting: null, empty: "answer", owner: null, due: null });
});

it("what waits is a class of the status, or an empty field", () => {
  const [a, b] = queueKinds(kinds);
  expect(attentionWhere(a as never)).toEqual({ state: "@live" });
  expect(attentionWhere(b as never)).toEqual({ answer: null });
});

it("the count of what waits asks for one item and reads the total", () => {
  const [a] = queueKinds(kinds);
  expect(attentionCountArgs(a as never)).toEqual({ type: "kind-a", where: { state: "@live" }, limit: 1 });
});

it("overdue is what waits and is due before today, and a queue with no due field has none", () => {
  const [a, b] = queueKinds(kinds);
  expect(overdueCountArgs(a as never, new Date(2026, 0, 20))).toEqual({
    type: "kind-a",
    where: { state: "@live", "by<": "2026-01-20" },
    limit: 1,
  });
  expect(overdueCountArgs(b as never, new Date(2026, 0, 20))).toBeNull();
});
