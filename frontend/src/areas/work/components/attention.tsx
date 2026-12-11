import { useFindPages, useFinds } from "@/shared/api/reads";
import { Block } from "@/shared/components/block";
import { DataCell, DataHead, DataRow } from "@/shared/components/data-table";
import { FieldValue } from "@/shared/components/field-value";
import { Anchor, FOCUS_RING } from "@/shared/components/link";
import { Stamp } from "@/shared/components/stamp";
import { Status } from "@/shared/components/status";
import { Sheet } from "@/shared/components/tile";
import { isWithheld, rowKind, titledFields } from "@/shared/lib/kind";
import { attentionCountArgs, type QueueKind } from "@/shared/lib/queue";
import { cn } from "@/shared/lib/utils";
import { Button } from "@/shared/ui/button";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/shared/ui/empty";
import { Table, TableBody, TableHeader, TableRow } from "@/shared/ui/table";
import { attentionArgs, queueDescription, stateOf } from "../lib/attention";
import { shortDate } from "../lib/card";
import { SelectToggle } from "./select-toggle";

const COUNT = new Intl.NumberFormat("en-US");
const plural = (n: number, one: string, many: string) => `${COUNT.format(n)} ${n === 1 ? one : many}`;

/** One queue: what waits in a kind, soonest first. It reads for itself, so a queue that fails shows its own error and the others stay. */
function Group({
  queue,
  today,
  selected,
  onSelect,
}: {
  queue: QueueKind;
  today: Date;
  selected: string | null;
  onSelect: (ref: string) => void;
}) {
  const pages = useFindPages(attentionArgs(queue));
  const label = `${queue.name} queue`;
  const statusField = queue.kind.fields?.find((f) => f.name === (queue.status ?? queue.empty));
  const ownerField = queue.kind.fields?.find((f) => f.name === queue.owner);
  return (
    <section aria-label={label} data-slot="queue" className="mb-5 last:mb-0">
      <Block query={pages} label={label} lines={4}>
        {(data) => {
          const rows = data.pages.flatMap((page) => page.items ?? []);
          const total = data.pages[0]?.total ?? rows.length;
          const withheld = data.pages[0]?.withheld ?? 0;
          if (total === 0 && withheld === 0 && rows.length === 0) return null;
          return (
            <>
              <h3 className="flex items-baseline gap-2 border-border border-b px-3.5 pt-1 pb-1.5 font-bold text-sm">
                <Stamp kind={queue.name} size="sm" />
                {queue.name}
                <small className="font-medium text-muted-foreground text-xs">{queueDescription(queue)}</small>
              </h3>
              <Table aria-label={`${queue.name} waiting`} className="table-fixed">
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <DataHead className="w-[42%]">Title</DataHead>
                    <DataHead>State</DataHead>
                    {queue.owner ? <DataHead>Owner</DataHead> : null}
                    {queue.due ? <DataHead className="w-24">Due</DataHead> : null}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((row) => {
                    const fields = titledFields(row);
                    const title = row.title ?? row.ref;
                    const state = stateOf({ queue, field: statusField, fields, when: row.when, today });
                    const due = queue.due ? shortDate(fields[queue.due]) : null;
                    return (
                      <DataRow
                        key={row.ref}
                        data-slot="queue-row"
                        data-selected={selected === row.ref}
                        className="relative data-[selected=true]:bg-accent data-[selected=true]:shadow-[inset_3px_0_0_0_var(--navy-ink)] data-[selected=true]:hover:bg-accent"
                      >
                        {isWithheld(row) ? (
                          <DataCell tone="name" colSpan={2 + Number(Boolean(queue.owner)) + Number(Boolean(queue.due))}>
                            <Status shape="idle" label="private" />
                          </DataCell>
                        ) : (
                          <>
                            <DataCell tone="name" className="overflow-hidden">
                              <span className="flex items-center gap-2">
                                <Stamp kind={rowKind(row)} size="sm" />
                                <Anchor tone="quiet" className="relative z-1 truncate" href={`/ui/e/${row.ref}`}>
                                  {title}
                                </Anchor>
                              </span>
                              <SelectToggle
                                title={title}
                                selected={selected === row.ref}
                                onSelect={() => onSelect(row.ref)}
                                className="rounded-none"
                              />
                            </DataCell>
                            <DataCell>
                              <Status shape={state.shape} label={state.label} />
                            </DataCell>
                            {queue.owner ? (
                              <DataCell className="truncate text-soft">
                                <FieldValue
                                  field={ownerField ?? { name: queue.owner }}
                                  value={fields[queue.owner]}
                                  now={today}
                                />
                              </DataCell>
                            ) : null}
                            {queue.due ? (
                              <DataCell className={cn(due ? "tabular-nums" : "text-muted-foreground")}>
                                {due ? <time dateTime={String(fields[queue.due])}>{due}</time> : "no date"}
                              </DataCell>
                            ) : null}
                          </>
                        )}
                      </DataRow>
                    );
                  })}
                </TableBody>
              </Table>
              <p className="flex items-center gap-3 px-3.5 pt-2 text-soft text-xs">
                <span data-slot="queue-count">
                  {total > rows.length ? `${COUNT.format(rows.length)} of ${COUNT.format(total)}` : COUNT.format(total)}
                </span>
                {pages.hasNextPage ? (
                  <Button
                    variant="link"
                    size="sm"
                    className={cn("h-auto p-0 font-semibold text-primary", FOCUS_RING)}
                    disabled={pages.isFetchingNextPage}
                    onClick={() => {
                      void pages.fetchNextPage();
                    }}
                  >
                    Show more
                  </Button>
                ) : null}
                {withheld > 0 ? (
                  <span className="text-muted-foreground">{`${plural(withheld, "private item", "private items")} not shown`}</span>
                ) : null}
              </p>
            </>
          );
        }}
      </Block>
    </section>
  );
}

/** The attention list: one group per queue the ontology declares, on one flat sheet. */
export function AttentionSection({
  queues,
  today,
  selected,
  onSelect,
}: {
  queues: QueueKind[];
  today: Date;
  selected: string | null;
  onSelect: (ref: string) => void;
}) {
  const counts = useFinds(queues.map(attentionCountArgs));
  const settled = counts.length > 0 && counts.every((c) => c.data !== undefined);
  const clear = settled && counts.every((c) => (c.data?.total ?? 0) === 0 && (c.data?.withheld ?? 0) === 0);
  if (!queues.length) {
    return <Notice title="No queue">No kind declares a queue.</Notice>;
  }
  if (clear) {
    return <Notice title="You are clear">No queue holds an item. New ones appear as agents file them.</Notice>;
  }
  return (
    <Sheet className="px-2.5 py-5">
      {queues.map((queue) => (
        <Group key={queue.name} queue={queue} today={today} selected={selected} onSelect={onSelect} />
      ))}
    </Sheet>
  );
}

/** A section with nothing to draw says so in one tile. */
export function Notice({ title, children }: { title: string; children: string }) {
  return (
    <Sheet className="p-4">
      <Empty className="p-4 md:p-4">
        <EmptyHeader>
          <EmptyTitle className="font-bold font-serif text-xl">{title}</EmptyTitle>
          <EmptyDescription>{children}</EmptyDescription>
        </EmptyHeader>
      </Empty>
    </Sheet>
  );
}
