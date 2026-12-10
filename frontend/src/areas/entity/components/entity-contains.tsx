import type { EntityRead, EntityRow, UiKind } from "@/gen/types";
import { useFindPages } from "@/shared/api/reads";
import { Block, mapped } from "@/shared/components/block";
import { DataCell, DataHead, DataRow } from "@/shared/components/data-table";
import { SectionTitle } from "@/shared/components/headings";
import { Anchor, FOCUS_RING } from "@/shared/components/link";
import { Stamp } from "@/shared/components/stamp";
import { Status } from "@/shared/components/status";
import { Sheet, Tile } from "@/shared/components/tile";
import { rowKind } from "@/shared/lib/kind";
import { relativeDay } from "@/shared/lib/time";
import { Button } from "@/shared/ui/button";
import { Empty, EmptyDescription } from "@/shared/ui/empty";
import { Table, TableBody, TableCell, TableHeader, TableRow } from "@/shared/ui/table";
import { summaryLine } from "../lib/entity-fields";

const PAGE = 20;
const COUNT = new Intl.NumberFormat("en-US");

/** Every kind's `summary` field names, each once, in ontology order: the columns one find asks for when its rows are of mixed kinds (ADR 0082). */
const summaryFields = (kinds: UiKind[]): string[] => [...new Set(kinds.flatMap((kind) => kind.summary ?? []))];

/**
 * The entities inside a container, newest write first, a page at a time, with how many of each kind there are. The one
 * find asks for the summary columns of every kind; a row's Summary cell is its own kind's summary fields read from `fields`.
 */
export function Contains({ entity, kinds, now }: { entity: EntityRead; kinds: UiKind[]; now: Date }) {
  const pages = useFindPages({
    parent: entity.ref,
    order: "-when",
    limit: PAGE,
    counts: ["type"],
    fields: summaryFields(kinds),
  });
  return (
    <section aria-label="Contains">
      <Block query={mapped(pages, (data) => data.pages)} label="Contains" lines={4}>
        {(all) => {
          const rows: EntityRow[] = all.flatMap((page) => page.items ?? []);
          const total = all[0]?.total ?? rows.length;
          const counts = (all[0]?.counts ?? []).flatMap((facet) => facet.values ?? []);
          return (
            <>
              <SectionTitle note={total === 1 ? "1 entity" : `${COUNT.format(total)} entities`}>Contains</SectionTitle>
              {rows.length === 0 ? (
                <Tile>
                  <Empty className="p-4 md:p-4">
                    <EmptyDescription>Nothing is inside this yet.</EmptyDescription>
                  </Empty>
                </Tile>
              ) : (
                <>
                  {counts.length ? (
                    <p data-slot="contains-counts" className="mb-3 text-sm text-soft">
                      {counts.map((count) => `${count.value} ${count.count}`).join(" · ")}
                    </p>
                  ) : null}
                  <Sheet className="px-2.5 pt-5.5 pb-3">
                    <Table aria-label="Contents">
                      <TableHeader>
                        <TableRow className="hover:bg-transparent">
                          <DataHead>Title</DataHead>
                          <DataHead>Kind</DataHead>
                          <DataHead>Summary</DataHead>
                          <DataHead numeric>Written</DataHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {rows.map((row) => {
                          const name = rowKind(row);
                          const stub = Boolean(row.withheld) || (Boolean(row.sensitivity) && !row.title);
                          return (
                            <DataRow key={row.ref} data-slot="child-row">
                              {stub ? (
                                <>
                                  <DataCell tone="name">
                                    <Status shape="idle" label="private" />
                                  </DataCell>
                                  <TableCell colSpan={3} />
                                </>
                              ) : (
                                <>
                                  <DataCell tone="name">
                                    <span className="flex items-center gap-2">
                                      <Stamp kind={name} size="sm" />
                                      <Anchor tone="quiet" href={`/ui/e/${row.ref}`}>
                                        {row.title ?? row.ref}
                                      </Anchor>
                                    </span>
                                  </DataCell>
                                  <DataCell tone="soft">{name}</DataCell>
                                  <DataCell tone="soft">
                                    {summaryLine(
                                      kinds.find((candidate) => candidate.name === name),
                                      row.fields ?? {},
                                      now,
                                    )}
                                  </DataCell>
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
                      </TableBody>
                    </Table>
                  </Sheet>
                  {pages.hasNextPage ? (
                    <p className="mt-3.5 text-center">
                      <Button
                        variant="outline"
                        className={FOCUS_RING}
                        disabled={pages.isFetchingNextPage}
                        onClick={() => {
                          void pages.fetchNextPage();
                        }}
                      >
                        Load more
                      </Button>
                    </p>
                  ) : null}
                </>
              )}
            </>
          );
        }}
      </Block>
    </section>
  );
}
