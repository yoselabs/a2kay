import type { EntityRead, UiKind } from "@/gen/types.gen";
import { MarkdownBlock, type WikilinkRenderer } from "@/shared/components/markdown";
import { Stamp } from "@/shared/components/stamp";
import { Status } from "@/shared/components/status";
import { relativeTime } from "@/shared/lib/time";
import { Tile } from "@/shared/ui/surface";
import { type BodyBlock, bodyBlocks, type MarginRow, mentionResolver } from "../lib/entity-body";

const WRITTEN = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

/** The unresolved link's gloss: its words as written, the bad shape, and why it is not a link. */
const WAITS = "link waits for its target";

function Gloss({ row }: { row: MarginRow }) {
  if (row.ref === null) {
    return (
      <div data-slot="gloss">
        <span aria-hidden />
        <span>
          <Status shape="bad" label={row.title} />
          <small>{WAITS}</small>
        </span>
      </div>
    );
  }
  if (row.withheld) {
    return (
      <div data-slot="gloss">
        <span aria-hidden />
        <span>
          <Status shape="idle" label="private" />
        </span>
      </div>
    );
  }
  return (
    <div data-slot="gloss">
      <Stamp kind={row.kind ?? ""} size="sm" />
      <span>
        <a href={`/ui/e/${row.ref}`}>{row.title}</a>
        <small>{row.label}</small>
      </span>
    </div>
  );
}

function Paragraph({ block, wikilink }: { block: BodyBlock; wikilink: WikilinkRenderer }) {
  return (
    <div className="par" data-slot="par">
      <MarkdownBlock token={block.token} wikilink={wikilink} />
      {block.margin.length ? (
        <aside className="gloss" aria-label="Mentioned here">
          {block.margin.map((row) => (
            <Gloss key={row.key} row={row} />
          ))}
        </aside>
      ) : null}
    </div>
  );
}

/**
 * The body sheet: each Markdown block is a row of the text and, beside it, the entities that block names (design section 2).
 * No body: the sheet is not drawn. A body the server cut keeps its lead and says so, with the section titles of the whole.
 */
export function EntityBody({ entity, kind, now }: { entity: EntityRead; kind: UiKind | undefined; now: Date }) {
  const body = entity.body ?? "";
  if (!body.trim()) {
    return (
      <Tile className="empty" data-slot="no-body">
        <p>No body. This entity has fields and links but no text.</p>
      </Tile>
    );
  }
  const resolve = mentionResolver(kind, entity.fields ?? {}, entity.links ?? []);
  const wikilink: WikilinkRenderer = (link) => {
    const mention = resolve(link);
    const label = link.alias ?? mention?.title ?? link.target;
    return mention?.ref && !mention.withheld ? <a href={`/ui/e/${mention.ref}`}>{label}</a> : label;
  };
  const written = entity.meta?.created ? WRITTEN.format(new Date(entity.meta.created)) : null;
  const changed = entity.meta?.updated ? relativeTime(entity.meta.updated, now) : null;
  const outline = entity.outline ?? [];
  return (
    <>
      <h2 className="sec">
        Body <small>read as written; links beside the paragraph that holds them</small>
      </h2>
      <article className="sheet" aria-label="Body">
        <h2 className="sh">{entity.title ?? entity.ref}</h2>
        {written || changed ? (
          <p className="meta">
            {[written && `Written ${written}`, changed && `last changed ${changed}`].filter(Boolean).join(" · ")}
          </p>
        ) : null}
        {entity.meta?.truncated ? (
          <div className="note" role="note" data-slot="body-cut">
            <span>Showing the lead and outline</span>
          </div>
        ) : null}
        {entity.meta?.truncated && outline.length ? (
          <ul className="outline" aria-label="Outline">
            {outline.map((entry) => (
              <li key={entry.id ?? entry.heading} data-level={entry.level}>
                {entry.heading}
              </li>
            ))}
          </ul>
        ) : null}
        <div className="prose">
          {bodyBlocks(body, resolve).map((block) => (
            <Paragraph key={block.key} block={block} wikilink={wikilink} />
          ))}
        </div>
      </article>
    </>
  );
}
