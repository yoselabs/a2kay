import type * as React from "react";
import { cn } from "@/shared/lib/utils";

/** The fired slab: a lit top edge, a darker foot. */
function Tile({ className, ...props }: React.ComponentProps<"section">) {
  return <section data-slot="tile" className={cn("tile", className)} {...props} />;
}

/** Where reading happens: flat, pale, one hairline and no depth. */
function Sheet({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="sheet" className={cn("sheet", className)} {...props} />;
}

/** A small caption above a block, with an optional count on the right. */
function Cap({ children, count }: { children: React.ReactNode; count?: number }) {
  return (
    <p className="cap">
      {children}
      {count === undefined ? null : <span>{count}</span>}
    </p>
  );
}

export { Cap, Sheet, Tile };
