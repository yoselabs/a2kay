import type { ReactNode } from "react";

/** One line of a margin gloss: a lead (a stamp, or a blank) and the name beside it, with a small note under. */
export function GlossRow({ lead, children }: { lead: ReactNode; children: ReactNode }) {
  return (
    <div data-slot="gloss" className="grid grid-cols-[1.375rem_minmax(0,1fr)] items-start gap-2">
      {lead}
      <span>{children}</span>
    </div>
  );
}

/** The small note under a gloss's name. */
export function GlossNote({ children }: { children: ReactNode }) {
  return <small className="block text-muted-foreground text-xs">{children}</small>;
}
