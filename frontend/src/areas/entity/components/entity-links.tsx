import { useState } from "react";
import type { EntityRead, EntityRow, FindPage, UiKind } from "@/gen/types";
import { useFindPages, useFinds } from "@/shared/api/reads";
import { Block, type BlockQuery, mapped } from "@/shared/components/block";
import { Stamp } from "@/shared/components/stamp";
import { Status } from "@/shared/components/status";
import { Button } from "@/shared/ui/legacy/button";
import { Tile } from "@/shared/ui/surface";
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
    <li>
      {withheld ? (
        <>
          <span aria-hidden />
          <Status shape="idle" label="private" />
        </>
      ) : (
        <>
          <Stamp kind={kindOf(ref)} />
          <a href={`/ui/e/${ref}`}>{title ?? ref}</a>
        </>
      )}
      <span className="rel">{note}</span>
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
    <ul className="linklist">
      {rows.map((row) => (
        <Item key={row.ref} row={row} />
      ))}
    </ul>
  );
}

/** What this entity points to: one group per link field it holds, any other outgoing edge, and the entities its body mentions. */
export function LinksOut({ groups, cut }: { groups: LinkGroup[]; cut: number }) {
  return (
    <section aria-labelledby="h-out">
      <h2 className="sec" id="h-out">
        Links <small>what this points to, by field</small>
      </h2>
      <Tile>
        {groups.length ? (
          groups.map((group) => (
            <div className="rel-g" key={group.key} data-slot="link-group" data-group={group.key}>
              <div className="rel-h">
                <b>{group.heading}</b>
                <span>{group.sub}</span>
              </div>
              <Items rows={group.rows} />
            </div>
          ))
        ) : (
          <p>Nothing links out from here.</p>
        )}
        {cut > 0 ? <p className="note">{`${COUNT.format(cut)} more links are not shown.`}</p> : null}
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
            <p className="more">
              <Button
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
            <div className="rel-g" data-slot="link-group" data-group={heading}>
              <div className="rel-h">
                <b>{heading}</b>
                <span>{`${sub}${sub ? " · " : ""}${more ? `${rows.length} of ${COUNT.format(total)}` : COUNT.format(total)}`}</span>
                {more ? (
                  <button type="button" className="lnk" onClick={() => setOpen(true)}>
                    {`All ${COUNT.format(total)}`}
                  </button>
                ) : null}
              </div>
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
      <h2 className="sec" id="h-in">
        Linked from <small>who points here, by field</small>
      </h2>
      <div className="stack">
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
          <Tile className="empty">
            <p>Nothing links here.</p>
          </Tile>
        ) : null}
      </div>
    </section>
  );
}
