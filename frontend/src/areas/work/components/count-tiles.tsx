import { useGraphQuery } from "@/gen/api/graph/graph";
import { useFinds } from "@/shared/api/reads";
import { FOCUS_RING } from "@/shared/components/link";
import { Tile } from "@/shared/components/tile";
import { attentionCountArgs, overdueCountArgs, type QueueKind } from "@/shared/lib/queue";
import { cn } from "@/shared/lib/utils";
import { type BoardKind, laneCountArgs, lanesOf } from "../lib/board";

const COUNT = new Intl.NumberFormat("en-US");

function CountTile({
  href,
  figure,
  label,
  lead,
}: {
  href: string;
  figure: number | null;
  label: string;
  lead?: boolean;
}) {
  return (
    <a href={href} data-slot="count" className={cn("rounded-(--r)", FOCUS_RING)}>
      <Tile
        className={cn(
          "h-full gap-0.5 py-4",
          lead ? "bg-navy text-on-navy shadow-(--clay-ink)" : "bg-card text-foreground shadow-(--clay-s)",
        )}
      >
        <b className="font-bold font-serif text-3xl leading-none tabular-nums">
          {figure === null ? "–" : COUNT.format(figure)}
        </b>
        <span className="font-semibold text-sm">{label}</span>
      </Tile>
    </a>
  );
}

/**
 * The three counts above the page, each a link to its section: what needs attention (every queue, exact totals), what of it is overdue
 * (counted by the server against today), and what is open on the board of the chosen kind. A count whose reads are not all back is a dash.
 */
export function CountTiles({ queues, board, today }: { queues: QueueKind[]; board: BoardKind | null; today: Date }) {
  const waiting = useFinds(queues.map(attentionCountArgs));
  const overdue = useFinds(queues.flatMap((q) => overdueCountArgs(q, today) ?? []));
  const lanes = useGraphQuery(board ? laneCountArgs(board) : {}, { query: { enabled: board !== null } });
  const sum = (reads: { data?: { total?: number } }[]) =>
    reads.every((r) => r.data !== undefined) ? reads.reduce((n, r) => n + (r.data?.total ?? 0), 0) : null;
  const open = board
    ? (() => {
        const values = lanes.data?.counts?.find((c) => c.field === board.field.name)?.values;
        if (!values) return null;
        const opened = new Set(
          lanesOf(board)
            .filter((l) => l.open)
            .map((l) => l.value),
        );
        return values.filter((v) => opened.has(v.value ?? "")).reduce((n, v) => n + v.count, 0);
      })()
    : null;
  return (
    <section aria-label="Counts" className="mb-1.5 grid grid-cols-3 gap-3.5">
      <CountTile lead href="#attention" figure={sum(waiting)} label="need your attention" />
      <CountTile href="#attention" figure={sum(overdue)} label="overdue" />
      <CountTile href="#board" figure={open} label="open on the board" />
    </section>
  );
}
