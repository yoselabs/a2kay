/** A value the wire sends as a date (`2026-12-10`) or a datetime (`2026-12-10T08:00:00Z`), as a `Date`; `null` when it is neither. */
export function parseWhen(value: unknown): Date | null {
  if (typeof value !== "string" || !value) return null;
  const day = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  // A date has no zone: it is the owner's local day, not midnight UTC.
  const date = day ? new Date(Number(day[1]), Number(day[2]) - 1, Number(day[3])) : new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

const DAY_MS = 86_400_000;
const localDay = (d: Date) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / DAY_MS;

/** Whole calendar days from `now` to `value`: negative in the past. `null` when `value` is no date. The clock time never moves it. */
export function dayDiff(value: unknown, now: Date): number | null {
  const when = parseWhen(value);
  return when ? localDay(when) - localDay(now) : null;
}

const unit = (n: number, name: string) => `${n} ${name}${n === 1 ? "" : "s"}`;

/** Day precision, relative to `now` (injected, so a test owns the clock): "today", "3 days ago", "in 2 weeks". `null` when `value` is no date. */
export function relativeDay(value: unknown, now: Date): string | null {
  const diff = dayDiff(value, now);
  if (diff === null) return null;
  if (diff === 0) return "today";
  if (diff === -1) return "yesterday";
  if (diff === 1) return "tomorrow";
  const n = Math.abs(diff);
  const span =
    n < 7
      ? unit(n, "day")
      : n < 30
        ? unit(Math.floor(n / 7), "week")
        : n < 365
          ? unit(Math.floor(n / 30), "month")
          : unit(Math.floor(n / 365), "year");
  return diff < 0 ? `${span} ago` : `in ${span}`;
}

/** Seconds as the two largest non-zero units: "52 min", "1 h 5 min", "1 d 1 h". */
export function formatDuration(seconds: number): string {
  const total = Math.max(0, Math.round(seconds));
  const parts: [number, string][] = [
    [Math.floor(total / 86_400), "d"],
    [Math.floor((total % 86_400) / 3600), "h"],
    [Math.floor((total % 3600) / 60), "min"],
    [total % 60, "s"],
  ];
  const shown = parts.filter(([n]) => n > 0).slice(0, 2);
  return shown.length ? shown.map(([n, u]) => `${n} ${u}`).join(" ") : "0 s";
}

/** Like `relativeDay`, but a write less than a day old reads in minutes or hours ("12 min ago", "3 h ago"); `null` when `value` is no date. */
export function relativeTime(value: unknown, now: Date): string | null {
  const when = parseWhen(value);
  if (!when) return null;
  if (/^\d{4}-\d{2}-\d{2}$/.test(String(value))) return relativeDay(value, now); // a date has no clock time
  const minutes = Math.floor((now.getTime() - when.getTime()) / 60_000);
  if (minutes < 0 || minutes >= 24 * 60) return relativeDay(value, now);
  if (minutes < 1) return "just now";
  return minutes < 60 ? `${minutes} min ago` : `${Math.floor(minutes / 60)} h ago`;
}

/** A day as `YYYY-MM-DD` in the owner's own zone (the form `graph_activity` keys its days by and a `find` date filter takes). */
export function isoDay(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** A day as `YYYY-MM-DD` in UTC: the key `graph_activity` buckets writes by (days after today are clamped to today's). Wording about a due date or an instant uses the local day instead (`dayDiff`, `isoDay`). */
export function utcDay(date: Date): string {
  return date.toISOString().slice(0, 10);
}
