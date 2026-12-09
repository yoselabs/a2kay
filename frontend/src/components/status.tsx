import { cn } from "@/lib/utils";

/** Four states, told apart by shape (dot, half, diamond, ring) so colour is never the only signal; the text stays ink. */
const SHAPE = {
  "on track": "s-ok",
  "due soon": "s-warn",
  blocked: "s-bad",
  closed: "s-idle",
} as const;

export type StatusValue = keyof typeof SHAPE;

export const STATUS_VALUES = Object.keys(SHAPE) as StatusValue[];

export function Status({ value, className }: { value: StatusValue; className?: string }) {
  return (
    <span data-slot="status" className={cn("st", SHAPE[value], className)}>
      {value}
    </span>
  );
}
