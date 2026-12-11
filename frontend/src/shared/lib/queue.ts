import type { UiKind } from "@/gen/types";
import type { GraphQueryArgs } from "@/gen/valibot/index.valibot";
import { isoDay } from "./time";

/**
 * A kind that declares a queue (`ui.queue`, ADR 0082): which of its entities wait on the owner. Two forms, both read from the
 * ontology: "status is in the waiting class" (`status`, `waiting`) or "this field is still empty" (`empty`). `owner` and `due`
 * name the fields that say who it waits on and by when.
 */
export interface QueueKind {
  name: string;
  kind: UiKind;
  status: string | null;
  waiting: string | null;
  empty: string | null;
  owner: string | null;
  due: string | null;
}

const text = (value: unknown): string | null => (typeof value === "string" && value ? value : null);
const asRecord = (value: unknown): Record<string, unknown> | null =>
  typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Record<string, unknown>) : null;

/** The kinds that declare a queue, in the ontology's order. An inline kind (rows inside another entity) is no `find` type, so it is skipped. */
export function queueKinds(kinds: UiKind[]): QueueKind[] {
  const out: QueueKind[] = [];
  for (const kind of kinds) {
    const queue = asRecord(asRecord(kind.ui)?.queue);
    if (!queue || !kind.name || kind.storage === "inline") continue;
    const status = text(queue.status);
    const waiting = text(queue.waiting);
    const empty = text(queue.empty);
    if (!(status && waiting) && !empty) continue;
    out.push({
      name: kind.name,
      kind,
      status: status && waiting ? status : null,
      waiting: status && waiting ? waiting : null,
      empty: status && waiting ? null : empty,
      owner: text(queue.owner),
      due: text(queue.due),
    });
  }
  return out;
}

/** The `where` that selects what the queue holds: `{status: "@waiting"}`, or `{empty: null}` for a field that is still empty. */
export function attentionWhere(queue: QueueKind): Record<string, unknown> {
  return queue.status && queue.waiting ? { [queue.status]: `@${queue.waiting}` } : { [queue.empty ?? ""]: null };
}

/** One item is enough to read an exact `total` from: the count of what waits in a queue. */
export function attentionCountArgs(queue: QueueKind): GraphQueryArgs {
  return { type: queue.name, where: attentionWhere(queue), limit: 1 };
}

/** The count of what waits and is already past due on `today` (the day itself is not overdue); `null` for a queue with no due field. */
export function overdueCountArgs(queue: QueueKind, today: Date): GraphQueryArgs | null {
  if (!queue.due) return null;
  return { type: queue.name, where: { ...attentionWhere(queue), [`${queue.due}<`]: isoDay(today) }, limit: 1 };
}
