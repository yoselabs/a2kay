import type { EntityRow } from "@/gen/types";
import { FieldValue } from "@/shared/components/field-value";
import { Anchor } from "@/shared/components/link";
import { Stamp } from "@/shared/components/stamp";
import { Status } from "@/shared/components/status";
import { isWithheld, rowKind, titledFields } from "@/shared/lib/kind";
import { cn } from "@/shared/lib/utils";
import { type BoardKind, linkField } from "../lib/board";
import { cardMeta } from "../lib/card";
import { SelectToggle } from "./select-toggle";

/**
 * One entity on the board: flat reading-sheet material (a hairline, no raised shadow, nothing to pick up), the title as a link, and a
 * meta line made from the ontology (design section 3). A withheld row is a ring and one word. Selection is a button laid over the card.
 */
export function WorkCard({
  row,
  board,
  live,
  today,
  selected,
  onSelect,
}: {
  row: EntityRow;
  board: BoardKind;
  /** The card sits in an open lane: only then does its due date turn into a shape that asks for attention. */
  live: boolean;
  today: Date;
  selected: boolean;
  onSelect: (ref: string) => void;
}) {
  const stub = isWithheld(row);
  const title = row.title ?? row.ref;
  const meta = stub
    ? []
    : cardMeta({
        kind: board.kind,
        due: board.queue?.due ?? null,
        owner: board.queue?.owner ?? null,
        link: linkField(board.kind),
        fields: titledFields(row),
        live,
        today,
      });
  return (
    <li
      data-slot="work-card"
      data-selected={selected}
      className={cn(
        "relative grid gap-1 rounded-xl bg-sheet px-3 py-2.5 shadow-(--paper)",
        "data-[selected=true]:bg-accent data-[selected=true]:ring-2 data-[selected=true]:ring-navy-ink",
      )}
    >
      {stub ? (
        <Status shape="idle" label="private" />
      ) : (
        <>
          <span className="flex items-start gap-2">
            <Stamp kind={rowKind(row)} size="sm" />
            <Anchor
              tone="quiet"
              className={cn("relative z-1 font-semibold leading-snug", !live && "font-medium text-soft")}
              href={`/ui/e/${row.ref}`}
            >
              {title}
            </Anchor>
          </span>
          {meta.length ? (
            <span data-slot="card-meta" className="flex flex-wrap items-center gap-x-3 gap-y-1 text-soft text-xs">
              {meta.map((item) => {
                if (item.type === "due") return <Status key={item.key} shape={item.shape} label={item.label} />;
                if (item.type === "flag") return <span key={item.key}>{item.label}</span>;
                if (item.type === "link") {
                  return (
                    <span key={item.key}>
                      <Anchor tone="quiet" className="relative z-1" href={`/ui/e/${item.ref}`}>
                        {item.title}
                      </Anchor>
                    </span>
                  );
                }
                return (
                  <span key={item.key}>
                    <FieldValue field={item.field} value={item.value} now={today} />
                  </span>
                );
              })}
            </span>
          ) : null}
          <SelectToggle title={title} selected={selected} onSelect={() => onSelect(row.ref)} />
        </>
      )}
    </li>
  );
}
