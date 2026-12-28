import type { EntityRead, UiKind } from "@/gen/types";
import { GlossNote, GlossRow } from "@/shared/components/gloss";
import { SectionTitle } from "@/shared/components/headings";
import { Anchor } from "@/shared/components/link";
import { MarkdownBlock, type WikilinkRenderer } from "@/shared/components/markdown";
import { Stamp } from "@/shared/components/stamp";
import { Status } from "@/shared/components/status";
import { Sheet, Tile } from "@/shared/components/tile";
import { relativeTime } from "@/shared/lib/time";
import { Alert } from "@/shared/ui/alert";
import { Empty, EmptyDescription } from "@/shared/ui/empty";
import { type BodyBlock, bodyBlocks, type MarginRow, mentionResolver } from "../lib/entity-body";

const WRITTEN = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

const WAITS = "link waits for its target";

function Gloss({ row }: { row: MarginRow }) {
  if (row.ref === null) {
    return (
      <GlossRow lead={<span aria-hidden />}>
        <Status shape="bad" label={row.title} />
        <GlossNote>{WAITS}</GlossNote>
      </GlossRow>
    );
  }
  if (row.withheld) {
    return (
      <GlossRow lead={<span aria-hidden />}>
        <Status shape="idle" label="private" />
      </GlossRow>
    );
  }
  return (
    <GlossRow lead={<Stamp kind={row.kind ?? ""} size="sm" />}>
      <Anchor className="block font-semibold no-underline" href={`/ui/e/${row.ref}`}>
        {row.title}
      </Anchor>
      <GlossNote>{row.label}</GlossNote>
    </GlossRow>
  );
}

function Paragraph({ block, wikilink }: { block: BodyBlock; wikilink: WikilinkRenderer }) {
  return (
    <div data-slot="par" className="grid grid-cols-[minmax(0,62ch)_minmax(9.5rem,1fr)] gap-x-7">
      {}
      <div className="min-w-0 max-w-full wrap-break-word">
        <MarkdownBlock token={block.token} wikilink={wikilink} />
      </div>
      {block.margin.length ? (
        <aside
          aria-label="Mentioned here"
          className="grid content-start gap-2 pt-1.5 font-sans text-soft text-xs leading-snug"
        >
          {block.margin.map((row) => (
            <Gloss key={row.key} row={row} />
          ))}
        </aside>
      ) : null}
    </div>
  );
}

const INDENT: Record<number, string> = { 1: "", 2: "pl-3.5", 3: "pl-7", 4: "pl-10.5", 5: "pl-10.5", 6: "pl-10.5" };

export function EntityBody({ entity, kind, now }: { entity: EntityRead; kind: UiKind | undefined; now: Date }) {
  const body = entity.body ?? "";
  if (!body.trim()) {
    return (
      <Tile data-slot="no-body">
        <Empty className="p-4 md:p-4">
          <EmptyDescription>No body. This entity has fields and links but no text.</EmptyDescription>
        </Empty>
      </Tile>
    );
  }
  const resolve = mentionResolver(kind, entity.fields ?? {}, entity.links ?? []);
  const wikilink: WikilinkRenderer = (link) => {
    const mention = resolve(link);
    const label = link.alias ?? mention?.title ?? link.target;
    return mention?.ref && !mention.withheld ? <Anchor href={`/ui/e/${mention.ref}`}>{label}</Anchor> : label;
  };
  const written = entity.meta?.created ? WRITTEN.format(new Date(entity.meta.created)) : null;
  const changed = entity.meta?.updated ? relativeTime(entity.meta.updated, now) : null;
  const outline = entity.outline ?? [];
  return (
    <>
      <SectionTitle note="read as written; links beside the paragraph that holds them">Body</SectionTitle>
      <article aria-label="Body">
        <Sheet>
          <h2 className="mb-1 font-serif text-2xl leading-tight tracking-tight">{entity.title ?? entity.ref}</h2>
          {written || changed ? (
            <p className="mb-5 text-muted-foreground text-sm">
              {[written && `Written ${written}`, changed && `last changed ${changed}`].filter(Boolean).join(" · ")}
            </p>
          ) : null}
          {entity.meta?.truncated ? (
            <Alert
              role="note"
              data-slot="body-cut"
              className="mb-4.5 rounded-xl border-0 bg-muted px-3.5 py-2 text-soft text-sm shadow-(--press-s)"
            >
              <span className="col-start-2">Showing the lead and outline</span>
            </Alert>
          ) : null}
          {entity.meta?.truncated && outline.length ? (
            <ul aria-label="Outline" className="mb-4.5 list-none text-soft text-sm">
              {outline.map((entry) => (
                <li key={entry.id ?? entry.heading} data-level={entry.level} className={INDENT[entry.level]}>
                  {entry.heading}
                </li>
              ))}
            </ul>
          ) : null}
          <div className="font-serif text-[17px] leading-[1.72]">
            {bodyBlocks(body, resolve).map((block) => (
              <Paragraph key={block.key} block={block} wikilink={wikilink} />
            ))}
          </div>
        </Sheet>
      </article>
    </>
  );
}
