import type { UiField } from "@/gen/types";
import type { GraphQueryArgs } from "@/gen/valibot/index.valibot";
import { attentionWhere, type QueueKind } from "@/shared/lib/queue";
import { type Shape, statusShape } from "@/shared/lib/status";
import { relativeTime } from "@/shared/lib/time";

export const ATTENTION_PAGE = 20;

export function attentionFields(queue: QueueKind): string[] {
  return [...new Set([queue.status ?? queue.empty, queue.owner, queue.due].filter((n): n is string => Boolean(n)))];
}

export function attentionArgs(queue: QueueKind): Omit<GraphQueryArgs, "cursor"> {
  return {
    type: queue.name,
    where: attentionWhere(queue),
    order: "when",
    limit: ATTENTION_PAGE,
    fields: attentionFields(queue),
  };
}

export function queueDescription(queue: QueueKind): string {
  const rule = queue.status ? `${queue.status} is ${queue.waiting}` : `${queue.empty} is empty`;
  return `${rule} · earliest first, undated last`;
}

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
