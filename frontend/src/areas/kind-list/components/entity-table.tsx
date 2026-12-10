import { observeElementRect, useVirtualizer } from "@tanstack/react-virtual";
import { useEffect, useLayoutEffect, useRef } from "react";
import type { EntityRow, UiField, UiKind } from "@/gen/types";
import { DataCell, DataHead, DataRow } from "@/shared/components/data-table";
import { FieldValue } from "@/shared/components/field-value";
import { Anchor, FOCUS_RING } from "@/shared/components/link";
import { Stamp } from "@/shared/components/stamp";
import { Status } from "@/shared/components/status";
import { Sheet } from "@/shared/components/tile";
import { rowKind } from "@/shared/lib/kind";
import { relativeDay } from "@/shared/lib/time";
import { cn } from "@/shared/lib/utils";
import { Button } from "@/shared/ui/button";
import { TableBody, TableCell, TableHeader, TableRow } from "@/shared/ui/table";

/** A row is 36 px of cell and 1 px of rule (`DataRow`, `DataCell`): the virtualiser needs the number, those two keep it true. */
const ROW = 37;
const OVERSCAN = 8;
/** How near the end of what is loaded the owner scrolls before the next page is asked for. */
const AHEAD = 5;
/** What the scroller is taken to hold before it reports a size (and while it reports none: a page that is not laid out). */
const VIEW = { width: 0, height: 640 };

/** A row the server held back: it says so, and nothing else about the entity is drawn. */
const isStub = (row: EntityRow) => Boolean(row.withheld) || Boolean(row.sensitivity && !row.title);

/**
 * The entities of one kind as a table whose columns are the kind's `summary` fields (ADR 0082) and whose 37 px rows are
 * virtualised: only the rows in view (and a few beside them) are drawn, between two spacers that hold the scroll height.
 * Scrolling to the end of what is loaded asks for the next page; the button asks too. Sorting is the server's `-when` alone.
 *
 * The kit's `Table` wraps its table in a scroller of its own, which would take the sticky header and the scroll position from
 * the list: this one owns its scroller and uses the kit's row and cell parts.
 */
export function EntityTable({
  kind,
  rows,
  hasMore,
  loading,
  onMore,
  now,
}: {
  kind: UiKind;
  rows: EntityRow[];
  hasMore: boolean;
  loading: boolean;
  onMore: () => void;
  now: Date;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const columns = (kind.summary ?? []).map(
    (name) => kind.fields?.find((f) => f.name === name) ?? ({ name } as UiField),
  );
  const virtual = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scroller.current,
    estimateSize: () => ROW,
    overscan: OVERSCAN,
    initialRect: VIEW,
    // A scroller with no height (not laid out) says nothing: keep the assumed window rather than draw no row at all.
    observeElementRect: (instance, report) =>
      observeElementRect(instance, (rect) => {
        if (rect.height > 0) report(rect);
      }),
  });
  const items = virtual.getVirtualItems();
  const first = items[0]?.index ?? 0;
  const last = items[items.length - 1]?.index ?? -1;
  const before = first * ROW;
  const after = Math.max(0, rows.length - 1 - last) * ROW;

  // The spacers' heights are custom properties set through the CSSOM: the page's policy has no inline `style` attribute.
  useLayoutEffect(() => {
    scroller.current?.style.setProperty("--pad-before", `${before}px`);
    scroller.current?.style.setProperty("--pad-after", `${after}px`);
  }, [before, after]);

  const nearEnd = last >= rows.length - 1 - AHEAD;
  useEffect(() => {
    if (nearEnd && hasMore && !loading) onMore();
  }, [nearEnd, hasMore, loading, onMore]);

  const span = columns.length + 2;
  return (
    <>
      <Sheet className="px-2.5 pt-5.5 pb-3">
        <div ref={scroller} data-slot="list-scroller" className="max-h-[70vh] overflow-auto">
          <table aria-label="Entities" data-slot="table" className="w-full table-fixed border-collapse text-sm">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <DataHead className="sticky top-0 z-1 w-[34%]">Title</DataHead>
                {columns.map((field) => (
                  <DataHead key={field.name} className="sticky top-0 z-1 truncate">
                    {field.name}
                  </DataHead>
                ))}
                <DataHead numeric className="sticky top-0 z-1 w-28">
                  When
                </DataHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {before > 0 ? (
                <tr aria-hidden data-slot="spacer">
                  <td colSpan={span} className="h-(--pad-before) border-0 p-0" />
                </tr>
              ) : null}
              {items.map((item) => {
                const row = rows[item.index] as EntityRow;
                return (
                  <DataRow key={row.ref} data-slot="entity-row" data-index={item.index}>
                    {isStub(row) ? (
                      <>
                        <DataCell tone="name">
                          <Status shape="idle" label="private" />
                        </DataCell>
                        <TableCell colSpan={span - 1} />
                      </>
                    ) : (
                      <>
                        <DataCell tone="name" className="overflow-hidden">
                          <span className="flex items-center gap-2">
                            <Stamp kind={rowKind(row)} size="sm" />
                            <Anchor tone="quiet" className="truncate" href={`/ui/e/${row.ref}`}>
                              {row.title ?? row.ref}
                            </Anchor>
                          </span>
                        </DataCell>
                        {columns.map((field) => (
                          <DataCell key={field.name} className="truncate">
                            <FieldValue field={field} value={row.fields?.[field.name ?? ""]} now={now} />
                          </DataCell>
                        ))}
                        <DataCell numeric tone="soft">
                          {row.when ? (
                            <time dateTime={row.when} title={row.when}>
                              {relativeDay(row.when, now)}
                            </time>
                          ) : null}
                        </DataCell>
                      </>
                    )}
                  </DataRow>
                );
              })}
              {after > 0 ? (
                <tr aria-hidden data-slot="spacer">
                  <td colSpan={span} className="h-(--pad-after) border-0 p-0" />
                </tr>
              ) : null}
            </TableBody>
          </table>
        </div>
      </Sheet>
      {hasMore ? (
        <p className="sr-only mt-3.5 text-center focus-within:not-sr-only">
          <Button variant="outline" className={cn(FOCUS_RING)} onClick={onMore} disabled={loading}>
            Load more
          </Button>
        </p>
      ) : null}
    </>
  );
}
