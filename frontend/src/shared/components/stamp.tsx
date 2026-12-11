import { cva, type VariantProps } from "class-variance-authority";
import type * as React from "react";
import { kindBucket, stampLetters } from "@/shared/lib/kind";
import { cn } from "@/shared/lib/utils";
import { Badge } from "@/shared/ui/badge";

const stampVariants = cva("inline-grid flex-none place-items-center rounded-[34%] font-bold tracking-wide", {
  variants: {
    size: {
      sm: "size-5.5 text-[10px]",
      md: "size-7 text-xs",
      lg: "size-16 font-serif text-[22px]",
    },
    /** A kind with nothing to show: a dashed outline, no tint. */
    empty: {
      false: "kind-tint kind-lift",
      true: "border-2 border-border border-dashed text-muted-foreground",
    },
  },
  defaultVariants: { size: "md", empty: false },
});

/** The face of a stamp: its text on the hue of the `k0`..`k7` class it is given. */
export function StampFace({
  size,
  empty,
  className,
  ...props
}: React.ComponentProps<"span"> & VariantProps<typeof stampVariants>) {
  return <span aria-hidden data-slot="stamp" className={cn(stampVariants({ size, empty }), className)} {...props} />;
}

/** A kind's stamp: two letters on the hue its id hashes to. Decorative: the kind's name is always printed beside it. */
export function Stamp({ kind, size, className }: { kind: string; size?: "sm" | "md" | "lg"; className?: string }) {
  return (
    <StampFace size={size} className={cn(`k${kindBucket(kind)}`, className)}>
      {stampLetters(kind)}
    </StampFace>
  );
}

/** A kind's name as a pill in its hue. */
export function KindPill({ kind }: { kind: string }) {
  return (
    <Badge variant="ghost" data-slot="kind-pill" className={cn("kind-tint px-2.5 font-bold", `k${kindBucket(kind)}`)}>
      {kind}
    </Badge>
  );
}
