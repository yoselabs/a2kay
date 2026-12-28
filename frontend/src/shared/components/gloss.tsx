import type { ReactNode } from "react";

export function GlossRow({ lead, children }: { lead: ReactNode; children: ReactNode }) {
  return (
    <div data-slot="gloss" className="grid grid-cols-[1.375rem_minmax(0,1fr)] items-start gap-2">
      {lead}
      <span>{children}</span>
    </div>
  );
}

export function GlossNote({ children }: { children: ReactNode }) {
  return <small className="block text-muted-foreground text-xs">{children}</small>;
}
