import type { ReactNode } from "react";

/** One part of the kit page: a heading, what it shows, and the specimens. */
export function Section({
  id,
  title,
  note,
  children,
}: {
  id: string;
  title: string;
  note: string;
  children: ReactNode;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-24">
      <h2 id={`${id}-h`} className="font-bold font-serif text-2xl leading-tight tracking-tight">
        {title}
      </h2>
      <p className="mt-1 mb-5 max-w-prose text-soft">{note}</p>
      <div className="grid gap-5">{children}</div>
    </section>
  );
}

/** A labelled specimen row. */
export function Specimen({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    <div>
      <p className="mb-2 font-bold text-muted-foreground text-xs uppercase tracking-widest">{label}</p>
      <div className={className ?? "flex flex-wrap items-center gap-3"}>{children}</div>
    </div>
  );
}
