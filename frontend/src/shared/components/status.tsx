import type { Shape } from "@/shared/lib/status";
import { cn } from "@/shared/lib/utils";

/** The four shapes, drawn so colour is never the only signal: a dot, a half, a diamond, a ring. */
function Glyph({ shape }: { shape: Shape }) {
  const color = { ok: "text-ok", warn: "text-warn", bad: "text-destructive", idle: "text-idle" }[shape];
  return (
    <svg aria-hidden viewBox="0 0 10 10" className={cn("size-2.5 flex-none", color)}>
      {shape === "ok" ? <circle cx="5" cy="5" r="5" fill="currentColor" /> : null}
      {shape === "warn" ? (
        <>
          <circle cx="5" cy="5" r="4" fill="none" stroke="currentColor" strokeWidth="2" />
          <path d="M5 0A5 5 0 0 0 5 10Z" fill="currentColor" />
        </>
      ) : null}
      {shape === "bad" ? (
        <rect x="1.6" y="1.6" width="6.8" height="6.8" rx="1" transform="rotate(45 5 5)" fill="currentColor" />
      ) : null}
      {shape === "idle" ? <circle cx="5" cy="5" r="4" fill="none" stroke="currentColor" strokeWidth="2" /> : null}
    </svg>
  );
}

/** A shape and a free label; the label stays ink. */
export function Status({ shape, label, className }: { shape: Shape; label: string; className?: string }) {
  return (
    <span
      data-slot="status"
      data-shape={shape}
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap font-semibold text-foreground text-xs",
        className,
      )}
    >
      <Glyph shape={shape} />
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
