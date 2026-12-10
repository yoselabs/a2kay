import { dayDiff } from "./time";

/** The four shapes a status takes: a dot, a half, a diamond, a ring. */
export type Shape = "ok" | "warn" | "bad" | "idle";

/** Within this many days of the due date a waiting item turns from a dot to a half. */
const DUE_SOON_DAYS = 2;

/** Whether `value` sits in the queue's waiting class (`ui.queue.waiting`), by the field's `classes`. */
export function isLive(
  value: string | null | undefined,
  classes: Record<string, string[]> | null | undefined,
  waiting: string | null | undefined,
): boolean {
  if (!value || !classes || !waiting) return false;
  return classes[waiting]?.includes(value) ?? false;
}

/**
 * The shape of one item, from what the ontology says and nothing else (ADR 0082; design section 0):
 * ring when it is not waiting; diamond when waiting and past due; half when waiting and due within two days; dot otherwise.
 * A caller whose queue is "answer is empty" has no class to read and passes `live` itself.
 */
export function statusShape(input: {
  value?: string | null;
  classes?: Record<string, string[]> | null;
  waiting?: string | null;
  live?: boolean;
  due?: string | null;
  today: Date;
}): Shape {
  const live = input.live ?? isLive(input.value, input.classes, input.waiting);
  if (!live) return "idle";
  const left = dayDiff(input.due, input.today);
  if (left === null) return "ok";
  if (left < 0) return "bad";
  return left <= DUE_SOON_DAYS ? "warn" : "ok";
}
