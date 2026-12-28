import type * as React from "react";
import { cn } from "@/shared/lib/utils";
import { Card } from "@/shared/ui/card";

export function Tile({ className, ...props }: React.ComponentProps<typeof Card>) {
  return (
    <Card
      data-slot="tile"
      className={cn("gap-3 rounded-(--r) border-0 px-5.5 py-5 shadow-(--clay)", className)}
      {...props}
    />
  );
}

export function Sheet({ className, ...props }: React.ComponentProps<typeof Card>) {
  return (
    <Card
      data-slot="sheet"
      className={cn("gap-0 rounded-(--r) border-0 bg-sheet px-8.5 py-7.5 shadow-(--paper)", className)}
      {...props}
    />
  );
}

export function Caption({ children, count }: { children: React.ReactNode; count?: number }) {
  return (
    <p className="mb-2.5 flex justify-between font-bold text-muted-foreground text-xs uppercase tracking-widest">
      {children}
      {count === undefined ? null : <span className="text-navy-ink tabular-nums">{count}</span>}
    </p>
  );
}
