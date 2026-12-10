import { observeElementRect, useVirtualizer } from "@tanstack/react-virtual";
import { useEffect, useLayoutEffect, useRef } from "react";
import type { EntityRow, UiField, UiKind } from "@/gen/types";
import { FieldValue } from "@/shared/components/field-value";
import { Stamp } from "@/shared/components/stamp";
import { Status } from "@/shared/components/status";
import { rowKind } from "@/shared/lib/kind";
import { relativeDay } from "@/shared/lib/time";
import { Button } from "@/shared/ui/legacy/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/legacy/table";
import { Sheet } from "@/shared/ui/surface";

/** A row is 36 px of cell and 1 px of rule (index.css, `.sheet td`): the virtualiser needs the number, the stylesheet keeps it true. */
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
      <Sheet className="tb">
        <div ref={scroller} className="lst">
          <Table aria-label="Entities">
            <TableHeader>
              <TableRow>
                <TableHead scope="col">Title</TableHead>
                {columns.map((field) => (
                  <TableHead key={field.name} scope="col">
                    {field.name}
                  </TableHead>
                ))}
                <TableHead scope="col" numeric>
                  When
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {before > 0 ? (
                <tr aria-hidden className="pad before">
                  <td colSpan={span} />
                </tr>
              ) : null}
              {items.map((item) => {
                const row = rows[item.index] as EntityRow;
                return (
                  <TableRow key={row.ref} data-slot="entity-row" data-index={item.index}>
                    {isStub(row) ? (
                      <>
                        <TableCell className="nm kd">
                          <Status shape="idle" label="private" />
                        </TableCell>
                        <TableCell colSpan={span - 1} />
                      </>
                    ) : (
                      <>
                        <TableCell className="nm kd">
                          <Stamp kind={rowKind(row)} size="sm" />
                          <a className="ttl" href={`/ui/e/${row.ref}`}>
                            {row.title ?? row.ref}
                          </a>
                        </TableCell>
                        {columns.map((field) => (
                          <TableCell key={field.name}>
                            <FieldValue field={field} value={row.fields?.[field.name ?? ""]} now={now} />
                          </TableCell>
                        ))}
                        <TableCell numeric className="dt">
                          {row.when ? (
                            <time dateTime={row.when} title={row.when}>
                              {relativeDay(row.when, now)}
                            </time>
                          ) : null}
                        </TableCell>
                      </>
                    )}
                  </TableRow>
                );
              })}
              {after > 0 ? (
                <tr aria-hidden className="pad after">
                  <td colSpan={span} />
                </tr>
              ) : null}
            </TableBody>
          </Table>
        </div>
      </Sheet>
      {hasMore ? (
        <p className="more sr-only focus-within:not-sr-only">
          <Button onClick={onMore} disabled={loading}>
            Load more
          </Button>
        </p>
      ) : null}
    </>
  );
}
