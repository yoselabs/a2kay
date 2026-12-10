import type * as React from "react";
import { cn } from "@/shared/lib/utils";

/** A neutral tag: a pressed-in chip, the `#` drawn by the stylesheet. */
export function Tag({ className, ...props }: React.ComponentProps<"span">) {
  return <span data-slot="tag" className={cn("tag", className)} {...props} />;
}
