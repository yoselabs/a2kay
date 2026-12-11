import { expect, it } from "vitest";
import { ATTENTION_PAGE, attentionArgs, attentionFields, queueDescription, stateOf } from "@/areas/work/lib/attention";
import { parseWorkSearch } from "@/areas/work/lib/selection";
import type { UiKind } from "@/gen/types";
import { queueKinds } from "@/shared/lib/queue";

const today = new Date(2026, 0, 20, 12);
const kind = (queue: Record<string, string>): UiKind => ({
  name: "kind-a",
  storage: "file",
  ui: { queue },
  fields: [{ name: "state", type: "string", classes: { live: ["new"], over: ["done"] }, enum: ["new", "done"] }],
});
const status = queueKinds([kind({ status: "state", waiting: "live", owner: "who", due: "by" })])[0] as never;
const empty = queueKinds([kind({ empty: "answer" })])[0] as never;

it("a queue asks for its waiting items soonest first, a page at a time, with the fields it reads", () => {
  expect(attentionArgs(status)).toEqual({
    type: "kind-a",
    where: { state: "@live" },
    order: "when",
    limit: ATTENTION_PAGE,
    fields: ["state", "who", "by"],
  });
  expect(attentionFields(empty)).toEqual(["answer"]);
});

it("the group says what puts an item in the queue", () => {
  expect(queueDescription(status)).toBe("state is live · earliest first, undated last");
  expect(queueDescription(empty)).toBe("answer is empty · earliest first, undated last");
});

it("a waiting item past due is a diamond, a distant one a dot, and a finished one a ring", () => {
  const field = (status as { kind: UiKind }).kind.fields?.[0];
  const state = (value: string, due?: string) =>
    stateOf({ queue: status, field, fields: { state: value, ...(due ? { by: due } : {}) }, when: null, today });
  expect(state("new", "2026-01-18")).toEqual({ shape: "bad", label: "new" });
  expect(state("new", "2026-02-18").shape).toBe("ok");
  expect(state("new").shape).toBe("ok");
  expect(state("done", "2026-01-18").shape).toBe("idle");
});

it("a queue that waits on an empty field says how long the item has waited", () => {
  const read = (when: string | null) => stateOf({ queue: empty, field: undefined, fields: {}, when, today }).label;
  expect(read("2026-01-17")).toBe("waiting 3 days ago");
  expect(read(null)).toBe("waiting");
});

it("the address keeps the selection and the kind as text, and drops anything else", () => {
  expect(parseWorkSearch({ sel: "kind-a/x", kind: "kind-a" })).toEqual({ sel: "kind-a/x", kind: "kind-a" });
  expect(parseWorkSearch({ sel: 3, kind: "" })).toEqual({ sel: undefined, kind: undefined });
});
