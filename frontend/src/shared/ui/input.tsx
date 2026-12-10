import type * as React from "react";
import { cn } from "@/shared/lib/utils";

function Input({ className, ...props }: React.ComponentProps<"input">) {
  return <input data-slot="input" className={cn("in", className)} {...props} />;
}

export { Input };
