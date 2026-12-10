import type * as React from "react";
import { cn } from "@/shared/lib/utils";

/** A page's one h1. */
export function PageTitle({ className, ...props }: React.ComponentProps<"h1">) {
  return (
    <h1
      className={cn("mt-1.5 mb-1 font-bold font-serif text-4xl leading-[1.1] tracking-tight", className)}
      {...props}
    />
  );
}

/** A section's h2 with its quiet note beside it (the note is part of the heading's name). */
export function SectionTitle({ note, children, className, ...props }: React.ComponentProps<"h2"> & { note?: string }) {
  return (
    <h2 className={cn("mt-7.5 mb-3 flex items-baseline gap-3 font-bold font-serif text-xl", className)} {...props}>
      {children}
      {note ? <small className="font-sans font-semibold text-muted-foreground text-xs">{note}</small> : null}
    </h2>
  );
}

/** The line under a page title: facts about what is below, in the soft ink. */
export function PageSub({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("mb-5.5 min-h-[22px] text-sm text-soft", className)} {...props} />;
}
