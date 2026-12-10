import type { ReactNode } from "react";

export function Section({
  id,
  index,
  title,
  note,
  children,
}: {
  id: string;
  index: string;
  title: string;
  note: string;
  children: ReactNode;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-24">
      <div className="mb-5 max-w-prose">
        <div className="flex items-baseline gap-3">
          <span aria-hidden className="font-mono text-xs text-muted-foreground tabular-nums">
            {index}
          </span>
          <h2 id={`${id}-h`} className="font-serif text-[26px] leading-tight font-bold tracking-[-0.01em]">
            {title}
          </h2>
        </div>
        <p className="mt-1 text-soft">{note}</p>
      </div>
      {children}
    </section>
  );
}

export function Example({
  label,
  children,
  className = "",
}: {
  label: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div>
      <p className="cap">{label}</p>
      <div className={className}>{children}</div>
    </div>
  );
}
