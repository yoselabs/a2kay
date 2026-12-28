import type { UiField, UiKind } from "@/gen/types";
import type { GraphQueryArgs } from "@/gen/valibot/index.valibot";
import { type QueueKind, queueKinds } from "@/shared/lib/queue";

export interface BoardKind {
  name: string;
  kind: UiKind;
  field: UiField & { name: string; enum: string[] };
  queue: QueueKind | null;
}

export interface LaneSpec {
  value: string;
  open: boolean;
}

const asRecord = (value: unknown): Record<string, unknown> | null =>
  typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Record<string, unknown>) : null;

export function boardKinds(kinds: UiKind[]): BoardKind[] {
  const queues = new Map(queueKinds(kinds).map((q) => [q.name, q]));
  const out: BoardKind[] = [];
  for (const kind of kinds) {
    const named = asRecord(asRecord(kind.ui)?.options)?.board;
    if (!kind.name || kind.storage === "inline" || typeof named !== "string") continue;
    const field = kind.fields?.find((f) => f.name === named);
    if (!(field?.name && field.enum?.length)) continue;
    out.push({
      name: kind.name,
      kind,
      field: { ...field, name: field.name, enum: field.enum },
      queue: queues.get(kind.name) ?? null,
    });
  }
  return out;
}

export function openClass(board: BoardKind): string | null {
  const classes = board.field.classes ?? {};
  const said = asRecord(asRecord(board.kind.ui)?.options)?.open;
  if (typeof said === "string" && classes[said]) return said;
  const waiting = board.queue?.waiting;
  if (board.queue?.status === board.field.name && waiting && classes[waiting]) return waiting;
  return Object.keys(classes)[0] ?? null;
}

export function lanesOf(board: BoardKind): LaneSpec[] {
  const classes = board.field.classes ?? {};
  const open = openClass(board);
  return board.field.enum.map((value) => {
    const holder = Object.entries(classes).find(([, values]) => values.includes(value))?.[0];
    return { value, open: holder === undefined || holder === open };
  });
}

export function cardFieldNames(board: BoardKind): string[] {
  const link = linkField(board.kind);
  const names = [...(board.kind.summary ?? []), board.queue?.owner, board.queue?.due, link?.name];
  return [...new Set(names.filter((n): n is string => Boolean(n)))];
}

export function linkField(kind: UiKind): UiField | undefined {
  return kind.fields?.find((f) => f.type === "link" && !f.many);
}

export function laneCountArgs(board: BoardKind): GraphQueryArgs {
  return { type: board.name, counts: [board.field.name], limit: 1 };
}

export function laneArgs(board: BoardKind, value: string, limit: number): Omit<GraphQueryArgs, "cursor"> {
  return {
    type: board.name,
    where: { [board.field.name]: value },
    order: "-when",
    limit,
    fields: cardFieldNames(board),
  };
}
