import { useState } from "react";
import { useFindPages } from "@/shared/api/reads";
import { Block } from "@/shared/components/block";
import { FOCUS_RING } from "@/shared/components/link";
import { cn } from "@/shared/lib/utils";
import { Button } from "@/shared/ui/button";
import { type BoardKind, laneArgs } from "../lib/board";
import { WorkCard } from "./work-card";

/** An open lane pages 20 at a time (the server's default); a folded one shows its latest two until the owner asks for more. */
const PAGE = 20;
const LATEST = 2;
const COUNT = new Intl.NumberFormat("en-US");

/**
 * One lane of the board: an open column with a 3 px top rule and no well (a filled slot reads as a drop target), its name and exact
 * total, then its cards. A lane that is folded (a done class) shows its latest two; "More" opens it and pages on by the cursor.
 * It reads for itself, so one that fails shows its own error and Retry and leaves the other lanes alone.
 */
export function Lane({
  board,
  value,
  open,
  total,
  today,
  selected,
  onSelect,
}: {
  board: BoardKind;
  value: string;
  open: boolean;
  /** The exact count of the lane from the board's one `counts` call; `null` while that read is not back. */
  total: number | null;
  today: Date;
  selected: string | null;
  onSelect: (ref: string) => void;
}) {
  const [asked, setAsked] = useState(false);
  const wide = open || asked;
  const pages = useFindPages(laneArgs(board, value, wide ? PAGE : LATEST));
  const label = `${value} lane`;
  return (
    <section
      aria-label={label}
      data-slot="lane"
      data-open={open}
      className={cn("min-w-0 border-t-3 pt-2.5", open ? "flex-1 border-navy-ink" : "flex-[0.62] border-border")}
    >
      <h3 className="mb-2.5 flex items-baseline justify-between px-0.5 font-bold text-sm">
        {value}
        <span className="font-normal text-muted-foreground text-xs tabular-nums">
          {total === null ? "" : COUNT.format(total)}
        </span>
      </h3>
      <Block query={pages} label={label} lines={3}>
        {(data) => {
          const rows = data.pages.flatMap((page) => page.items ?? []);
          const known = total ?? data.pages[0]?.total ?? rows.length;
          const shown = wide ? rows : rows.slice(0, LATEST);
          const more = wide ? Boolean(pages.hasNextPage) : known > shown.length;
          return (
            <>
              <ol className="grid gap-2">
                {shown.map((row) => (
                  <WorkCard
                    key={row.ref}
                    row={row}
                    board={board}
                    live={open}
                    today={today}
                    selected={selected === row.ref}
                    onSelect={onSelect}
                  />
                ))}
              </ol>
              {known > shown.length || more ? (
                <p className="mt-2 flex items-center justify-between gap-2 text-soft text-xs">
                  <span data-slot="lane-count">{`${COUNT.format(shown.length)} of ${COUNT.format(known)}`}</span>
                  {more ? (
                    <Button
                      variant="link"
                      size="sm"
                      className={cn("h-auto p-0 font-semibold text-primary", FOCUS_RING)}
                      disabled={pages.isFetchingNextPage}
                      onClick={() => {
                        if (wide) void pages.fetchNextPage();
                        else setAsked(true);
                      }}
                    >
                      More
                    </Button>
                  ) : null}
                </p>
              ) : null}
            </>
          );
        }}
      </Block>
    </section>
  );
}
