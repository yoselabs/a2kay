// Plain words for the page (ADR 0078): names, times and spans a person reads, never the raw field. Pure functions, so
// they are tested under node. A time shows as "last month" and carries its UTC time for the hover (`utc`).

const DAY = 86400000;
const TIMESTAMP = /^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?$/;

/** True for an ISO date or datetime and nothing else. */
export const isTimestamp = (value) => typeof value === "string" && TIMESTAMP.test(value);

const hasTime = (value) => value.includes("T");
const plural = (n, unit) => `${n} ${unit}${n === 1 ? "" : "s"}`;
// A date-only value is the whole day in UTC; a datetime is its instant.
const instant = (value) => Date.parse(hasTime(value) ? value : `${value}T00:00:00Z`);
const utcDay = (ms) => Math.floor(ms / DAY);

/** A span of whole days as the largest plain unit: "5 days", "5 weeks", "2 months", "1 year". */
export function span(days) {
  if (days < 14) return plural(Math.max(days, 0), "day");
  if (days < 60) return plural(Math.floor(days / 7), "week");
  if (days < 365) return plural(Math.floor(days / 30), "month");
  return plural(Math.floor(days / 365), "year");
}

/** When something was or will be, relative to `now`: "yesterday", "3 weeks ago", "last year", "in 4 days". */
export function ago(value, now) {
  const then = instant(value);
  const at = instant(now);
  const days = utcDay(at) - utcDay(then);
  if (days === 0 && hasTime(value)) {
    const minutes = Math.round((at - then) / 60000);
    if (minutes >= 0 && minutes < 2) return "just now";
    if (minutes >= 2 && minutes < 60) return `${minutes} min ago`;
    if (minutes >= 60) return `${Math.floor(minutes / 60)} h ago`;
    return minutes > -60 ? `in ${-minutes} min` : `in ${Math.floor(-minutes / 60)} h`;
  }
  if (days === 0) return "today";
  const past = days > 0;
  const far = Math.abs(days);
  const said = (text, last, next) => (text === null ? (past ? last : next) : past ? `${text} ago` : `in ${text}`);
  if (far === 1) return said(null, "yesterday", "tomorrow");
  if (far < 7) return said(plural(far, "day"));
  if (far < 14) return said(null, "last week", "next week");
  if (far < 30) return said(plural(Math.round(far / 7), "week"));
  if (far < 60) return said(null, "last month", "next month");
  if (far < 365) return said(plural(Math.floor(far / 30), "month"));
  if (far < 730) return said(null, "last year", "next year");
  return said(plural(Math.floor(far / 365), "year"));
}

/** The exact time for a hover, always UTC: "2026-10-06 10:00 UTC"; a date stays a date. */
export function utc(value) {
  if (!hasTime(value)) return value;
  return `${new Date(instant(value)).toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

/** Seconds as "45 s", "42 min", "1 h 10 min". */
export function duration(seconds) {
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const rest = minutes % 60;
  return `${Math.floor(minutes / 60)} h${rest ? ` ${rest} min` : ""}`;
}

/** A field name as a label: "started_at" reads "Started", "owed_by" reads "Owed by". */
export function label(name) {
  const base = String(name).replace(/_(at|sec|seconds)$/, "").replace(/[_-]+/g, " ").trim();
  return base.charAt(0).toUpperCase() + base.slice(1);
}

/** A field of an entity as the page shows it: {label, text, kind, title?}; `kind` "raw" is left to the page to draw. */
export function fieldView(key, value, now) {
  const name = label(key);
  if (isTimestamp(value)) return { label: name, text: ago(value, now), title: utc(value), kind: "time", value };
  if (/_(sec|seconds)$/.test(key) && typeof value === "number") return { label: name, text: duration(value), kind: "duration" };
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") return { label: name, text: String(value), kind: "text" };
  return { label: name, kind: "raw" };
}
