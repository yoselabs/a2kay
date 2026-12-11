import { useMemo, useState } from "react";
import { PulseCell, QuietCell } from "@/shared/components/pulse-cell";
import { type PulseDay, pulseGrid } from "../lib/pulse";

const HINT = "Hover or focus a square for that day's writes";
const describe = (day: PulseDay) => `${day.date}: ${day.counts.map(([kind, n]) => `${kind} ${n}`).join(", ")}`;

/**
 * The year as one square a day, in the hue of the kind written most that day, brighter above the 90th percentile.
 * A square with writes is focusable and reads its per-kind counts on hover or focus (a native title as well); the others are blank.
 */
export function PulseStrip({ days, today }: { days: Record<string, Record<string, number>>; today?: Date }) {
  const grid = useMemo(() => pulseGrid(days, today ?? new Date()), [days, today]);
  const [reading, setReading] = useState<string | null>(null);
  return (
    <>
      <div className="flex">
        {/* biome-ignore lint/a11y/useSemanticElements: a fieldset is a form control group; this is a labelled group of day squares, laid out as a grid */}
        <div
          role="group"
          aria-label="Activity, last 53 weeks"
          className="grid w-full grid-flow-col grid-cols-[repeat(53,minmax(0,1fr))] grid-rows-7 gap-0.75"
        >
          {grid.map((day) =>
            day.top ? (
              <PulseCell
                key={day.date}
                kind={day.top}
                high={day.hi}
                aria-label={describe(day)}
                title={describe(day)}
                onMouseEnter={() => setReading(describe(day))}
                onFocus={() => setReading(describe(day))}
                onMouseLeave={() => setReading(null)}
                onBlur={() => setReading(null)}
              />
            ) : (
              <QuietCell key={day.date} className={day.future ? "invisible" : undefined} />
            ),
          )}
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-3.5 text-muted-foreground text-xs">
        <span>
          Quiet <i className="ml-1 inline-block size-[11px] rounded-[3px] bg-muted align-[-1px]" />
        </span>
        <span data-slot="pulse-readout" aria-live="polite">
          {reading ?? HINT}
        </span>
      </div>
    </>
  );
}
