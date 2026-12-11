import type * as React from "react";
import { kindBucket } from "@/shared/lib/kind";
import { cn } from "@/shared/lib/utils";
import { FOCUS_RING } from "./link";

const SQUARE = "block aspect-square rounded-[3px] border-0 bg-muted p-0 shadow-(--press-s)";
/** A day's colour: the kind's hue at the theme's two intensities. */
const LIT =
  "bg-[oklch(var(--heat-l)_var(--heat-c)_var(--h))] shadow-none data-[level=high]:bg-[oklch(var(--heat-hi-l)_var(--heat-hi-c)_var(--h))]";

/** A day with writes: a focusable square in the hue of the kind written most, brighter when `high`. */
export function PulseCell({
  kind,
  high,
  className,
  ...props
}: { kind: string; high?: boolean } & React.ComponentProps<"button">) {
  return (
    <button
      type="button"
      data-level={high ? "high" : "normal"}
      className={cn(SQUARE, LIT, FOCUS_RING, `k${kindBucket(kind)}`, className)}
      {...props}
    />
  );
}

/** A quiet day: a pressed-in blank (invisible when it lies in the future). */
export function QuietCell({ className, ...props }: React.ComponentProps<"span">) {
  return <span aria-hidden className={cn(SQUARE, className)} {...props} />;
}
