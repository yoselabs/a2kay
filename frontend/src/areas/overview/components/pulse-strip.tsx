import { useMemo, useState } from "react";
import { kindBucket } from "@/shared/lib/kind";
import { cn } from "@/shared/lib/utils";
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
      <div className="pulse-wrap">
        {/* biome-ignore lint/a11y/useSemanticElements: a fieldset is a form control group; this is a labelled group of day squares, laid out as a grid */}
        <div className="pulse" role="group" aria-label="Activity, last 53 weeks">
          {grid.map((day) =>
            day.top ? (
              <button
                key={day.date}
                type="button"
                className={cn("cell on", `k${kindBucket(day.top)}`, day.hi && "hi")}
                aria-label={describe(day)}
                title={describe(day)}
                onMouseEnter={() => setReading(describe(day))}
                onFocus={() => setReading(describe(day))}
                onMouseLeave={() => setReading(null)}
                onBlur={() => setReading(null)}
              />
            ) : (
              <span key={day.date} aria-hidden className={cn("cell", day.future && "future")} />
            ),
          )}
        </div>
      </div>
      <div className="legend">
        <span>
          Quiet <i className="sw q" />
        </span>
        <span data-slot="pulse-readout" aria-live="polite">
          {reading ?? HINT}
        </span>
      </div>
    </>
  );
}
