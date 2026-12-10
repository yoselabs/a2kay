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

/** A day as `YYYY-MM-DD` in the owner's own zone (the form `graph_activity` keys its days by). */
export function isoDay(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/**
 * The year strip: 53 weeks of 7 days, Monday first, the last week being today's, in the order a column-first grid fills.
 * Computed once from `graph_activity.days`; nothing here names a kind.
 */
export function pulseGrid(days: Record<string, Record<string, number>>, today: Date): PulseDay[] {
  const monday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - ((today.getDay() + 6) % 7));
  const cells = Array.from({ length: WEEKS * 7 }, (_, n) => {
    const date = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + n - (WEEKS - 1) * 7);
    const key = isoDay(date);
    const counts = Object.entries(days[key] ?? {})
      .filter(([, n]) => n > 0)
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    return {
      date: key,
      total: counts.reduce((sum, [, n]) => sum + n, 0),
      top: counts[0]?.[0] ?? null,
      counts,
      hi: false,
      future: date.getTime() > today.getTime() && key !== isoDay(today),
    };
  });
  const busy = cells
    .map((c) => c.total)
    .filter((total) => total > 0)
    .sort((a, b) => a - b);
  const p90 = busy[Math.ceil(busy.length * 0.9) - 1] ?? Number.POSITIVE_INFINITY;
  return cells.map((c) => ({ ...c, hi: c.total > p90 }));
}
