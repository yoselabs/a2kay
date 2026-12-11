import { Fragment, type ReactNode } from "react";
import { cn } from "@/shared/lib/utils";

/** One labelled value of a field list. */
export interface FieldItem {
  key: string;
  label: string;
  value: ReactNode;
}

/**
 * A read-only definition list in a pressed-in well: terms in the soft ink, values bold, a hairline between rows. It keeps its
 * own height beside a tall neighbour (`self-start`, rows `auto`), so a long title never stretches the rows apart.
 */
export function FieldList({
  items,
  className,
  ...props
}: { items: FieldItem[] } & Omit<React.ComponentProps<"dl">, "children">) {
  return (
    <dl
      data-slot="field-list"
      className={cn(
        "grid auto-rows-auto grid-cols-[6.5rem_minmax(0,1fr)] content-start items-start self-start rounded-[14px] bg-muted px-4 py-1.5 shadow-(--press) [&>:nth-last-child(-n+2)]:border-b-0",
        className,
      )}
      {...props}
    >
      {items.map((item) => (
        <Fragment key={item.key}>
          <dt className="border-border border-b py-2 text-sm text-soft">{item.label}</dt>
          <dd className="border-border border-b py-2 font-semibold text-sm tabular-nums">{item.value}</dd>
        </Fragment>
      ))}
    </dl>
  );
}
