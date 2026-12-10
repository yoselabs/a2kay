import type { RecentRow } from "@/gen/types";
import { Stamp } from "@/shared/components/stamp";
import { relativeTime } from "@/shared/lib/time";
import { cn } from "@/shared/lib/utils";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/legacy/table";
import { Sheet } from "@/shared/ui/surface";

/** The newest writes, one row each: title with its kind stamp, the kind, whether it is new or changed (a filled or an open dot, and the word), and when. */
export function RecentTable({ items, now }: { items: RecentRow[]; now: Date }) {
  if (!items.length) return <Sheet>No writes yet.</Sheet>;
  return (
    <Sheet className="tb">
      <Table aria-label="Recent writes">
        <TableHeader>
          <TableRow>
            <TableHead scope="col">Title</TableHead>
            <TableHead scope="col">Kind</TableHead>
            <TableHead scope="col">Change</TableHead>
            <TableHead scope="col" numeric>
              When
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {items.map((row) => (
            <TableRow key={row.ref}>
              <TableCell className="nm kd">
                {row.type ? <Stamp kind={row.type} size="sm" /> : null}
                <a className="ttl" href={`/ui/e/${row.ref}`}>
                  {row.title ?? row.ref}
                </a>
              </TableCell>
              <TableCell className="kd">{row.type}</TableCell>
              <TableCell>
                <span className={cn("chg", row.change ?? "new")}>{row.change ?? "new"}</span>
              </TableCell>
              <TableCell numeric className="dt">
                {row.updated ? (
                  <time dateTime={row.updated} title={row.updated}>
                    {relativeTime(row.updated, now)}
                  </time>
                ) : null}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Sheet>
  );
}
