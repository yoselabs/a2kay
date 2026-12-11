import { utcDay } from "@/shared/lib/time";

const WEEKS = 53;

export interface PulseDay {
  date: string;
  total: number;
  /** The kind written most that day (ties by name); `null` on a quiet day. */
  top: string | null;
  /** Every kind written that day, most first. */
  counts: [string, number][];
  /** Above the 90th percentile of the year's busy days. */
  hi: boolean;
  /** After today, in the last week: drawn blank. */
  future: boolean;
}

/**
 * The year strip: 53 weeks of 7 days, Monday first, the last week being today's, in the order a column-first grid fills.
 * The calendar is UTC, as the server's day keys are: its "today" is the UTC day, so the newest key never lands after it.
 * A day after today is blank whatever the server sent.
 * Computed once from `graph_activity.days`; nothing here names a kind.
 */
export function pulseGrid(days: Record<string, Record<string, number>>, today: Date): PulseDay[] {
  const todayKey = utcDay(today);
  const dayMs = 86_400_000;
  const base = Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate());
  const monday = base - ((today.getUTCDay() + 6) % 7) * dayMs;
  const cells = Array.from({ length: WEEKS * 7 }, (_, n) => {
    const key = utcDay(new Date(monday + (n - (WEEKS - 1) * 7) * dayMs));
    const future = key > todayKey;
    const counts = Object.entries(future ? {} : (days[key] ?? {}))
      .filter(([, n]) => n > 0)
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    return {
      date: key,
      total: counts.reduce((sum, [, n]) => sum + n, 0),
      top: counts[0]?.[0] ?? null,
      counts,
      hi: false,
      future,
    };
  });
  const busy = cells
    .map((c) => c.total)
    .filter((total) => total > 0)
    .sort((a, b) => a - b);
  const p90 = busy[Math.ceil(busy.length * 0.9) - 1] ?? Number.POSITIVE_INFINITY;
  return cells.map((c) => ({ ...c, hi: c.total > p90 }));
}
