import type { UiKind } from "@/gen/types";
import type { GraphQueryArgs } from "@/gen/valibot/index.valibot";
import { isoDay } from "./time";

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

export function queueKinds(kinds: UiKind[]): QueueKind[] {
  const out: QueueKind[] = [];
  for (const kind of kinds) {
    const queue = asRecord(asRecord(kind.ui)?.queue);
    if (!(queue && kind.name) || kind.storage === "inline") continue;
    const status = text(queue.status);
    const waiting = text(queue.waiting);
    const empty = text(queue.empty);
    if (!((status && waiting) || empty)) continue;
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

export function attentionWhere(queue: QueueKind): Record<string, unknown> {
  return queue.status && queue.waiting ? { [queue.status]: `@${queue.waiting}` } : { [queue.empty ?? ""]: null };
}

export function attentionCountArgs(queue: QueueKind): GraphQueryArgs {
  return { type: queue.name, where: attentionWhere(queue), limit: 1 };
}

export function overdueCountArgs(queue: QueueKind, today: Date): GraphQueryArgs | null {
  if (!queue.due) return null;
  return { type: queue.name, where: { ...attentionWhere(queue), [`${queue.due}<`]: isoDay(today) }, limit: 1 };
}
