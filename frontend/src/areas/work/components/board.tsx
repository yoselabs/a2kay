import { useGraphQuery } from "@/gen/api/graph/graph";
import { FOCUS_RING } from "@/shared/components/link";
import { cn } from "@/shared/lib/utils";
import { Tabs, TabsList, TabsTrigger } from "@/shared/ui/tabs";
import { type BoardKind, laneCountArgs, lanesOf } from "../lib/board";
import { Lane } from "./lane";

/** The board of one kind: its lanes in enum order, each total from one `counts` call. */
function Lanes({
  board,
  today,
  selected,
  onSelect,
}: {
  board: BoardKind;
  today: Date;
  selected: string | null;
  onSelect: (ref: string) => void;
}) {
  const counts = useGraphQuery(laneCountArgs(board));
  const totals = new Map(
    (counts.data?.counts?.find((c) => c.field === board.field.name)?.values ?? []).map((v) => [v.value ?? "", v.count]),
  );
  return (
    <div data-slot="board" className="flex items-start gap-4 overflow-x-auto pb-1">
      {lanesOf(board).map((lane) => (
        <Lane
          key={lane.value}
          board={board}
          value={lane.value}
          open={lane.open}
          total={counts.data ? (totals.get(lane.value) ?? 0) : null}
          today={today}
          selected={selected}
          onSelect={onSelect}
        />
      ))}
    </div>
  );
}

/**
 * The board: a switcher between the kinds that draw one (only when there is more than one) and the lanes of the chosen kind.
 * Read only: the lanes hold flat cards and the one control is the switcher.
 */
export function BoardSection({
  boards,
  current,
  onKind,
  today,
  selected,
  onSelect,
}: {
  boards: BoardKind[];
  current: BoardKind;
  onKind: (name: string) => void;
  today: Date;
  selected: string | null;
  onSelect: (ref: string) => void;
}) {
  return (
    <div className="grid gap-3">
      {boards.length > 1 ? (
        <Tabs value={current.name} onValueChange={onKind}>
          <TabsList aria-label="Kind" variant="default" className="bg-muted">
            {boards.map((b) => (
              <TabsTrigger key={b.name} value={b.name} className={cn("flex-none px-3.5", FOCUS_RING)}>
                {b.name}
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
      ) : null}
      <Lanes key={current.name} board={current} today={today} selected={selected} onSelect={onSelect} />
    </div>
  );
}
