import type * as React from "react";
import { cn } from "@/shared/lib/utils";
import { Badge } from "@/shared/ui/badge";

export function Tag({ className, ...props }: React.ComponentProps<"span">) {
  return (
    <Badge
      variant="secondary"
      data-slot="tag"
      className={cn(
        "rounded-md bg-muted px-2.5 font-semibold text-soft shadow-(--press-s) before:mr-px before:text-muted-foreground before:content-['#']",
        className,
      )}
      {...props}
    />
  );
}
