import type { UiField } from "@/gen/types";
import type { GraphQueryArgs } from "@/gen/valibot/index.valibot";
import { attentionWhere, type QueueKind } from "@/shared/lib/queue";
import { type Shape, statusShape } from "@/shared/lib/status";
import { relativeTime } from "@/shared/lib/time";

/** The rows of a queue the page asks for at a time. */
export const ATTENTION_PAGE = 20;

/** The fields a row needs: what the queue reads (its status or empty field, owner, due), taken from the ontology. */
export function attentionFields(queue: QueueKind): string[] {
  return [...new Set([queue.status ?? queue.empty, queue.owner, queue.due].filter((n): n is string => Boolean(n)))];
}

/** What waits in one queue, soonest first and the undated last (`order: "when"`), a page at a time. */
export function attentionArgs(queue: QueueKind): Omit<GraphQueryArgs, "cursor"> {
  return {
    type: queue.name,
    where: attentionWhere(queue),
    order: "when",
    limit: ATTENTION_PAGE,
    fields: attentionFields(queue),
  };
}

/** The group header's small line: what puts an item in the queue, and the order it is listed in. */
export function queueDescription(queue: QueueKind): string {
  const rule = queue.status ? `${queue.status} is ${queue.waiting}` : `${queue.empty} is empty`;
  return `${rule} · earliest first, undated last`;
}

/** The state of one row: its status value as a shape (a queue that waits on a field being empty says how long it has waited instead). */
export function stateOf(input: {
  queue: QueueKind;
  field: UiField | undefined;
  fields: Record<string, unknown>;
  when: string | null | undefined;
  today: Date;
}): { shape: Shape; label: string } {
  const { queue, today } = input;
  const due = queue.due ? String(input.fields[queue.due] ?? "") || null : null;
  if (queue.status) {
    const value = String(input.fields[queue.status] ?? "");
    const shape = statusShape({ value, classes: input.field?.classes, waiting: queue.waiting, due, today });
    return { shape, label: value };
  }
  const since = relativeTime(input.when, today);
  return { shape: statusShape({ live: true, due, today }), label: since ? `waiting ${since}` : "waiting" };
}
