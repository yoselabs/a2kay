import type * as React from "react";
import { cn } from "@/shared/lib/utils";
import { TableCell, TableHead, TableRow } from "@/shared/ui/table";

/** A table's head cell on a sheet: small caps, a hairline under it; `numeric` aligns right. */
export function DataHead({
  numeric,
  className,
  ...props
}: React.ComponentProps<typeof TableHead> & { numeric?: boolean }) {
  return (
    <TableHead
      scope="col"
      className={cn(
        "h-auto border-border border-b bg-sheet px-3.5 pt-1.5 pb-2 font-bold text-muted-foreground text-xs uppercase tracking-widest",
        numeric && "text-right tabular-nums",
        className,
      )}
      {...props}
    />
  );
}

/** A table's body row on a sheet: 36 px of cell and 1 px of rule make the 37 px the list's virtualiser counts on. */
export function DataRow({ className, ...props }: React.ComponentProps<typeof TableRow>) {
  return <TableRow className={cn("h-[37px] border-rule hover:bg-card", className)} {...props} />;
}

/** A table's body cell: `name` is the row's own title, `soft` a quiet value, `numeric` right-aligned figures. */
export function DataCell({
  tone,
  numeric,
  className,
  ...props
}: React.ComponentProps<typeof TableCell> & { tone?: "name" | "soft"; numeric?: boolean }) {
  return (
    <TableCell
      className={cn(
        "h-9 px-3.5 py-0 text-sm",
        tone === "name" && "font-semibold",
        tone === "soft" && "text-soft",
        numeric && "text-right tabular-nums",
        className,
      )}
      {...props}
    />
  );
}
