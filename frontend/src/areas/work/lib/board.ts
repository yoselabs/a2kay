import type { UiField, UiKind } from "@/gen/types";
import type { GraphQueryArgs } from "@/gen/valibot/index.valibot";
import { type QueueKind, queueKinds } from "@/shared/lib/queue";

/** A kind that draws a board (`ui.options.board` names an enum field): its lanes are that field's values, in the order the kind lists them. */
export interface BoardKind {
  name: string;
  kind: UiKind;
  /** The enum field whose values are the lanes. */
  field: UiField & { name: string; enum: string[] };
  /** The kind's queue, when it declares one (it says which lanes are live). */
  queue: QueueKind | null;
}

/** One lane: a value of the board field, and whether it is drawn open or folded to its latest few. */
export interface LaneSpec {
  value: string;
  open: boolean;
}

const asRecord = (value: unknown): Record<string, unknown> | null =>
  typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Record<string, unknown>) : null;

/** The kinds that draw a board, in the ontology's order; an inline kind is no `find` type and a board field with no enum draws no lane. */
export function boardKinds(kinds: UiKind[]): BoardKind[] {
  const queues = new Map(queueKinds(kinds).map((q) => [q.name, q]));
  const out: BoardKind[] = [];
  for (const kind of kinds) {
    const named = asRecord(asRecord(kind.ui)?.options)?.board;
    if (!kind.name || kind.storage === "inline" || typeof named !== "string") continue;
    const field = kind.fields?.find((f) => f.name === named);
    if (!field?.name || !field.enum?.length) continue;
    out.push({
      name: kind.name,
      kind,
      field: { ...field, name: field.name, enum: field.enum },
      queue: queues.get(kind.name) ?? null,
    });
  }
  return out;
}

/** The class whose values are open: the one the kind says (`ui.options.open`), else the queue's waiting class when the queue reads this field, else the first class listed (D4). `null`: no classes, so every lane is open. */
export function openClass(board: BoardKind): string | null {
  const classes = board.field.classes ?? {};
  const said = asRecord(asRecord(board.kind.ui)?.options)?.open;
  if (typeof said === "string" && classes[said]) return said;
  const waiting = board.queue?.waiting;
  if (board.queue?.status === board.field.name && waiting && classes[waiting]) return waiting;
  return Object.keys(classes)[0] ?? null;
}

/**
 * The lanes of a board, in enum order. A value in a class other than the open one folds; a value in the open class, or in no class
 * at all, stays open. No class is named here: the open one is read from the queue or from the order the ontology lists.
 */
export function lanesOf(board: BoardKind): LaneSpec[] {
  const classes = board.field.classes ?? {};
  const open = openClass(board);
  return board.field.enum.map((value) => {
    const holder = Object.entries(classes).find(([, values]) => values.includes(value))?.[0];
    return { value, open: holder === undefined || holder === open };
  });
}

/** The fields a card is drawn from: the kind's summary, the queue's owner and due, and the first single link (its title shows). */
export function cardFieldNames(board: BoardKind): string[] {
  const link = linkField(board.kind);
  const names = [...(board.kind.summary ?? []), board.queue?.owner, board.queue?.due, link?.name];
  return [...new Set(names.filter((n): n is string => Boolean(n)))];
}

/** The first field that links to one other entity (not many): the card shows that entity's title. */
export function linkField(kind: UiKind): UiField | undefined {
  return kind.fields?.find((f) => f.type === "link" && !f.many);
}

/** The exact total of each lane in one call: `counts` on the board field, no rows. */
export function laneCountArgs(board: BoardKind): GraphQueryArgs {
  return { type: board.name, counts: [board.field.name], limit: 1 };
}

/** The cards of one lane, newest write first. */
export function laneArgs(board: BoardKind, value: string, limit: number): Omit<GraphQueryArgs, "cursor"> {
  return {
    type: board.name,
    where: { [board.field.name]: value },
    order: "-when",
    limit,
    fields: cardFieldNames(board),
  };
}
