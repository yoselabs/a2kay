import type { EntityRead, EntityRow, UiKind } from "@/gen/types.gen";
import { useFindPages } from "@/shared/api/reads";
import { Block, mapped } from "@/shared/components/block";
import { Stamp } from "@/shared/components/stamp";
import { Status } from "@/shared/components/status";
import { relativeDay } from "@/shared/lib/time";
import { Button } from "@/shared/ui/button";
import { Sheet, Tile } from "@/shared/ui/surface";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";
import { summaryLine } from "../lib/entity-fields";
import { kindOf } from "../lib/entity-links";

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
              <h2 className="sec">
                Contains <small>{total === 1 ? "1 entity" : `${COUNT.format(total)} entities`}</small>
              </h2>
              {rows.length === 0 ? (
                <Tile className="empty">
                  <p>Nothing is inside this yet.</p>
                </Tile>
              ) : (
                <>
                  {counts.length ? (
                    <p className="st-line" data-slot="contains-counts">
                      {counts.map((count) => `${count.value} ${count.count}`).join(" · ")}
                    </p>
                  ) : null}
                  <Sheet className="tb">
                    <Table aria-label="Contents">
                      <TableHeader>
                        <TableRow>
                          <TableHead scope="col">Title</TableHead>
                          <TableHead scope="col">Kind</TableHead>
                          <TableHead scope="col">Summary</TableHead>
                          <TableHead scope="col" numeric>
                            Written
                          </TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {rows.map((row) => {
                          const name = row.type ?? kindOf(row.ref);
                          const stub = Boolean(row.withheld) || (Boolean(row.sensitivity) && !row.title);
                          return (
                            <TableRow key={row.ref} data-slot="child-row">
                              {stub ? (
                                <>
                                  <TableCell className="nm kd">
                                    <Status shape="idle" label="private" />
                                  </TableCell>
                                  <TableCell colSpan={3} />
                                </>
                              ) : (
                                <>
                                  <TableCell className="nm kd">
                                    <Stamp kind={name} size="sm" />
                                    <a className="ttl" href={`/ui/e/${row.ref}`}>
                                      {row.title ?? row.ref}
                                    </a>
                                  </TableCell>
                                  <TableCell className="kd">{name}</TableCell>
                                  <TableCell className="kd">
                                    {summaryLine(
                                      kinds.find((candidate) => candidate.name === name),
                                      row.fields ?? {},
                                      now,
                                    )}
                                  </TableCell>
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
                      </TableBody>
                    </Table>
                  </Sheet>
                  {pages.hasNextPage ? (
                    <p className="more">
                      <Button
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
