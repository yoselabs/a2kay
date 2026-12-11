import type { RecentRow } from "@/gen/types";
import { DataCell, DataHead, DataRow } from "@/shared/components/data-table";
import { Anchor } from "@/shared/components/link";
import { Stamp } from "@/shared/components/stamp";
import { Sheet } from "@/shared/components/tile";
import { relativeTime } from "@/shared/lib/time";
import { cn } from "@/shared/lib/utils";
import { Table, TableBody, TableHeader, TableRow } from "@/shared/ui/table";

/** A change is a filled dot when the row is new and an open one when it was changed; the word stays beside the shape. */
function Change({ change }: { change: string }) {
  return (
    <span data-slot="change" className="inline-flex items-center gap-1.5 font-semibold text-soft text-xs">
      <span
        aria-hidden
        className={cn(
          "size-2 rounded-full shadow-[inset_0_0_0_2px_var(--navy-ink)]",
          change === "new" && "bg-navy-ink",
        )}
      />
      {change}
    </span>
  );
}

/** The newest writes, one row each: title with its kind stamp, the kind, whether it is new or changed (a filled or an open dot, and the word), and when. */
export function RecentTable({ items, now }: { items: RecentRow[]; now: Date }) {
  if (!items.length) return <Sheet className="px-5.5 py-5 text-sm">No writes yet.</Sheet>;
  return (
    <Sheet className="px-2.5 pt-5.5 pb-3">
      <Table aria-label="Recent writes">
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <DataHead>Title</DataHead>
            <DataHead>Kind</DataHead>
            <DataHead>Change</DataHead>
            <DataHead numeric>When</DataHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {items.map((row) => (
            <DataRow key={row.ref}>
              <DataCell tone="name">
                <span className="flex items-center gap-2">
                  {row.type ? <Stamp kind={row.type} size="sm" /> : null}
                  <Anchor tone="quiet" href={`/ui/e/${row.ref}`}>
                    {row.title ?? row.ref}
                  </Anchor>
                </span>
              </DataCell>
              <DataCell tone="soft">{row.type}</DataCell>
              <DataCell>
                <Change change={row.change ?? "new"} />
              </DataCell>
              <DataCell numeric tone="soft">
                {row.updated ? (
                  <time dateTime={row.updated} title={row.updated}>
                    {relativeTime(row.updated, now)}
                  </time>
                ) : null}
              </DataCell>
            </DataRow>
          ))}
        </TableBody>
      </Table>
    </Sheet>
  );
}
