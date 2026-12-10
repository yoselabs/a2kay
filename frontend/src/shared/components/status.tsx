import type { Shape } from "@/shared/lib/status";
import { cn } from "@/shared/lib/utils";

/** A shape (dot, half, diamond, ring) so colour is never the only signal, and a free label; the label stays ink. */
const SHAPE_CLASS: Record<Shape, string> = { ok: "s-ok", warn: "s-warn", bad: "s-bad", idle: "s-idle" };

export function Status({ shape, label, className }: { shape: Shape; label: string; className?: string }) {
  return (
    <span data-slot="status" data-shape={shape} className={cn("st", SHAPE_CLASS[shape], className)}>
      {label}
    </span>
  );
}

/** The four labels the palette first drew, kept as presets to show each shape: not a vocabulary the pages use. */
export const STATUS_PRESETS: { label: string; shape: Shape }[] = [
  { label: "on track", shape: "ok" },
  { label: "due soon", shape: "warn" },
  { label: "blocked", shape: "bad" },
  { label: "closed", shape: "idle" },
];
