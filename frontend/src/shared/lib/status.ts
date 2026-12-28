import { dayDiff } from "./time";

export type Shape = "ok" | "warn" | "bad" | "idle";

const DUE_SOON_DAYS = 2;

export function isLive(
  value: string | null | undefined,
  classes: Record<string, string[]> | null | undefined,
  waiting: string | null | undefined,
): boolean {
  if (!(value && classes && waiting)) return false;
  return classes[waiting]?.includes(value) ?? false;
}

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
