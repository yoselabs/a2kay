import { ChevronDown } from "lucide-react";
import { FOCUS_RING, Link } from "@/shared/components/link";
import { Stamp } from "@/shared/components/stamp";
import { relativeDay } from "@/shared/lib/time";
import { cn } from "@/shared/lib/utils";
import { Button } from "@/shared/ui/button";
import { Card } from "@/shared/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/shared/ui/collapsible";
import type { KindTile } from "../lib/tiles";

const COUNT = new Intl.NumberFormat("en-US");

/** The grid of kinds that hold entities, each a link to the kind's list; the kinds with none fold into one disclosure. */
export function KindTiles({ tiles, empty, now }: { tiles: KindTile[]; empty: string[]; now: Date }) {
  return (
    <>
      <div className="grid grid-cols-4 gap-3.5">
        {tiles.map((tile) => (
          <Link
            key={tile.name}
            to="/k/$kind"
            params={{ kind: tile.name }}
            data-slot="kind-tile"
            className="group block rounded-2xl text-foreground no-underline"
          >
            <Card className="grid grid-cols-[1.75rem_minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 rounded-2xl border-0 px-4 py-3.5 shadow-(--clay-s) group-hover:shadow-(--clay)">
              <Stamp kind={tile.name} />
              <b data-slot="kind-name" className="font-bold text-base">
                {tile.name}
              </b>
              <span data-slot="kind-count" className="font-bold font-serif text-xl tabular-nums">
                {COUNT.format(tile.count)}
              </span>
              <small data-slot="kind-line" className="col-span-2 col-start-2 text-muted-foreground text-xs">
                {[tile.group, tile.shape, tile.lastWrite ? relativeDay(tile.lastWrite, now) : null]
                  .filter(Boolean)
                  .join(" · ")}
              </small>
            </Card>
          </Link>
        ))}
      </div>
      {empty.length ? (
        <Collapsible className="mt-3.5 text-sm text-soft" data-slot="empty-kinds">
          <CollapsibleTrigger asChild>
            <Button variant="link" size="xs" className={cn("group/fold h-auto p-0 font-semibold text-sm", FOCUS_RING)}>
              {`${empty.length} empty ${empty.length === 1 ? "kind" : "kinds"}`}
              <ChevronDown className="transition-transform group-data-[state=open]/fold:rotate-180" />
            </Button>
          </CollapsibleTrigger>
          <CollapsibleContent>
            <ul className="mt-2.5 flex flex-wrap gap-x-4.5 gap-y-1.5">
              {empty.map((name) => (
                <li key={name}>
                  <Link to="/k/$kind" params={{ kind: name }}>
                    {name}
                  </Link>
                </li>
              ))}
            </ul>
          </CollapsibleContent>
        </Collapsible>
      ) : null}
    </>
  );
}
