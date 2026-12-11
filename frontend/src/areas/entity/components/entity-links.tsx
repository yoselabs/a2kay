import { useState } from "react";
import type { EntityRead, EntityRow, FindPage, UiKind } from "@/gen/types";
import { useFindPages, useFinds } from "@/shared/api/reads";
import { Block, type BlockQuery, mapped } from "@/shared/components/block";
import { SectionTitle } from "@/shared/components/headings";
import { Anchor, FOCUS_RING } from "@/shared/components/link";
import { Stamp } from "@/shared/components/stamp";
import { Status } from "@/shared/components/status";
import { Tile } from "@/shared/components/tile";
import { cn } from "@/shared/lib/utils";
import { Alert } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { Empty, EmptyDescription } from "@/shared/ui/empty";
import { humanise } from "../lib/entity-fields";
import { incomingGroups, kindOf, type LinkGroup, MENTION, type RefRow } from "../lib/entity-links";

/** Rows a "Linked from" group shows before "All N". */
const HEAD = 5;
/** Rows each "All N" page adds. */
const PAGE = 20;
const COUNT = new Intl.NumberFormat("en-US");

/** One entity of a group: its kind stamp and title as a link; a private one is a word, not a link. */
function Item({ row: { ref, title, withheld, note } }: { row: RefRow }) {
  return (
    <li className="grid grid-cols-[1.75rem_minmax(0,1fr)_auto] items-center gap-2.5 py-1.5">
      {withheld ? (
        <>
          <span aria-hidden />
          <Status shape="idle" label="private" />
        </>
      ) : (
        <>
          <Stamp kind={kindOf(ref)} />
          <Anchor className="truncate font-semibold no-underline hover:underline" href={`/ui/e/${ref}`}>
            {title ?? ref}
          </Anchor>
        </>
      )}
      <span className="font-semibold text-navy-ink text-xs">{note}</span>
    </li>
  );
}

const rowOf = (row: EntityRow): RefRow => ({
  ref: row.ref,
  title: row.title ?? null,
  withheld: Boolean(row.withheld) || (Boolean(row.sensitivity) && !row.title),
  note: row.summary ?? "",
});

function Items({ rows }: { rows: RefRow[] }) {
  return (
    <ul className="list-none">
      {rows.map((row) => (
        <Item key={row.ref} row={row} />
      ))}
    </ul>
  );
}

/** The line over a group: its name, and what the group is. */
function GroupHead({ heading, sub, children }: { heading: string; sub: string; children?: React.ReactNode }) {
  return (
    <div data-slot="group-head" className="mb-1.5 flex items-baseline gap-2.5 text-sm">
      <b className="font-bold">{heading}</b>
      <span className="text-muted-foreground text-xs">{sub}</span>
      {children}
    </div>
  );
}

/** A quiet line of fact inside a tile. */
function Note({ children }: { children: React.ReactNode }) {
  return (
    <Alert role="note" className="mt-3 rounded-xl border-0 bg-muted px-3.5 py-2 text-soft text-sm shadow-(--press-s)">
      <span className="col-start-2">{children}</span>
    </Alert>
  );
}

/** What this entity points to: one group per link field it holds, any other outgoing edge, and the entities its body mentions. */
export function LinksOut({ groups, cut }: { groups: LinkGroup[]; cut: number }) {
  return (
    <section aria-labelledby="h-out">
      <SectionTitle id="h-out" note="what this points to, by field">
        Links
      </SectionTitle>
      <Tile>
        {groups.length ? (
          groups.map((group) => (
            <div className="not-first:mt-4" key={group.key} data-slot="link-group" data-group={group.key}>
              <GroupHead heading={group.heading} sub={group.sub} />
              <Items rows={group.rows} />
            </div>
          ))
        ) : (
          <p>Nothing links out from here.</p>
        )}
        {cut > 0 ? <Note>{`${COUNT.format(cut)} more links are not shown.`}</Note> : null}
      </Tile>
    </section>
  );
}

/** Every row of one group, a page at a time: what "All N" opens. */
function AllRows({ args, total }: { args: Parameters<typeof useFindPages>[0]; total: number }) {
  const pages = useFindPages(args);
  return (
    <Block query={mapped(pages, (data) => data.pages.flatMap((page) => page.items ?? []))} label="The group" lines={3}>
      {(rows) => (
        <>
          <Items rows={rows.map(rowOf)} />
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
                {`More (${COUNT.format(rows.length)} of ${COUNT.format(total)})`}
              </Button>
            </p>
          ) : null}
        </>
      )}
    </Block>
  );
}

const totalOf = (page: FindPage) => page.total ?? page.items?.length ?? 0;

/** One group of "Linked from": its first rows and exact total from the head read; "All N" opens the paged list inline. */
function InGroup({
  heading,
  sub,
  args,
  query,
}: {
  heading: string;
  sub: string;
  args: Parameters<typeof useFindPages>[0];
  query: BlockQuery<FindPage>;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Block query={query} label={`Linked from ${heading}`} lines={2}>
      {(page) => {
        const total = totalOf(page);
        if (total === 0) return null;
        const rows = (page.items ?? []).map(rowOf);
        const more = !open && total > rows.length;
        return (
          <Tile>
            <div data-slot="link-group" data-group={heading}>
              <GroupHead
                heading={heading}
                sub={`${sub}${sub ? " · " : ""}${more ? `${rows.length} of ${COUNT.format(total)}` : COUNT.format(total)}`}
              >
                {more ? (
                  <Button
                    variant="link"
                    className={cn("ml-auto h-auto p-0 font-semibold text-xs", FOCUS_RING)}
                    onClick={() => setOpen(true)}
                  >
                    {`All ${COUNT.format(total)}`}
                  </Button>
                ) : null}
              </GroupHead>
              {open ? <AllRows args={args} total={total} /> : <Items rows={rows} />}
            </div>
          </Tile>
        );
      }}
    </Block>
  );
}

/**
 * Who points here: one group per field of another kind that links to this kind (the ontology's `incoming`), each its own
 * read, then the weaker tier of entities that only mention this one in their text. A group with no entity is not drawn.
 */
export function LinkedFrom({ entity, kind, kinds }: { entity: EntityRead; kind: UiKind | undefined; kinds: UiKind[] }) {
  const groups = incomingGroups(kind, kinds);
  const heads = [
    ...groups.map((group) => ({ backlinks_of: entity.ref, type: group.from, edge: group.field, order: "-when" })),
    { backlinks_of: entity.ref, edge: MENTION, order: "-when" },
  ];
  const queries = useFinds(heads.map((args) => ({ ...args, limit: HEAD })));
  const empty = queries.every((query) => query.data && totalOf(query.data) === 0);
  return (
    <section aria-labelledby="h-in">
      <SectionTitle id="h-in" note="who points here, by field">
        Linked from
      </SectionTitle>
      <div className="grid grid-cols-1 gap-4.5">
        {groups.map((group, n) => (
          <InGroup
            key={group.key}
            heading={group.from}
            sub={humanise(group.field)}
            args={{ ...(heads[n] ?? {}), limit: PAGE }}
            query={queries[n] as BlockQuery<FindPage>}
          />
        ))}
        <InGroup
          heading="mentioned by"
          sub="weaker link"
          args={{ ...(heads[groups.length] ?? {}), limit: PAGE }}
          query={queries[groups.length] as BlockQuery<FindPage>}
        />
        {empty ? (
          <Tile>
            <Empty className="p-4 md:p-4">
              <EmptyDescription>Nothing links here.</EmptyDescription>
            </Empty>
          </Tile>
        ) : null}
      </div>
    </section>
  );
}
