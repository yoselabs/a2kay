// Plain words for the page (ADR 0078): names, times and spans a person reads, never the raw field. Pure functions, so
// they are tested under node. A time shows as "last month" and carries its UTC time for the hover (`utc`).

const DAY = 86400000;
const TIMESTAMP = /^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?$/;

/**
 * True for an ISO date or datetime and nothing else.
 *
 * @param {unknown} value
 * @returns {boolean}
 */
export const isTimestamp = (value) => typeof value === "string" && TIMESTAMP.test(value);

/**
 * @param {string} value
 * @returns {boolean}
 */
const hasTime = (value) => value.includes("T");
/**
 * @param {number} n
 * @param {string} unit
 * @returns {string}
 */
const plural = (n, unit) => `${n} ${unit}${n === 1 ? "" : "s"}`;
// A date-only value is the whole day in UTC; a datetime is its instant.
/**
 * @param {string} value
 * @returns {number}
 */
const instant = (value) => Date.parse(hasTime(value) ? value : `${value}T00:00:00Z`);
/**
 * @param {number} ms
 * @returns {number}
 */
const utcDay = (ms) => Math.floor(ms / DAY);

/**
 * A span of whole days as the largest plain unit: "5 days", "5 weeks", "2 months", "1 year".
 *
 * @param {number} days
 * @returns {string}
 */
export function span(days) {
  if (days < 14) return plural(Math.max(days, 0), "day");
  if (days < 60) return plural(Math.floor(days / 7), "week");
  if (days < 365) return plural(Math.floor(days / 30), "month");
  return plural(Math.floor(days / 365), "year");
}

/**
 * When something was or will be, relative to `now`: "yesterday", "3 weeks ago", "last year", "in 4 days".
 *
 * @param {string} value
 * @param {string} now
 * @returns {string}
 */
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
  const said = (/** @type {string | null} */ text, /** @type {string} */ last = "", /** @type {string} */ next = "") => (text === null ? (past ? last : next) : past ? `${text} ago` : `in ${text}`);
  if (far === 1) return said(null, "yesterday", "tomorrow");
  if (far < 7) return said(plural(far, "day"));
  if (far < 14) return said(null, "last week", "next week");
  if (far < 30) return said(plural(Math.round(far / 7), "week"));
  if (far < 60) return said(null, "last month", "next month");
  if (far < 365) return said(plural(Math.floor(far / 30), "month"));
  if (far < 730) return said(null, "last year", "next year");
  return said(plural(Math.floor(far / 365), "year"));
}

/**
 * The exact time for a hover, always UTC: "2026-10-06 10:00 UTC"; a date stays a date.
 *
 * @param {string} value
 * @returns {string}
 */
export function utc(value) {
  if (!hasTime(value)) return value;
  return `${new Date(instant(value)).toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

/**
 * Seconds as "45 s", "42 min", "1 h 10 min".
 *
 * @param {number} seconds
 * @returns {string}
 */
export function duration(seconds) {
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const rest = minutes % 60;
  return `${Math.floor(minutes / 60)} h${rest ? ` ${rest} min` : ""}`;
}

/**
 * @param {unknown} value
 * @returns {boolean}
 */
const isNumber = (value) => typeof value === "number";

/** A field name as a label: "owed_by" reads "Owed by". The unit its type or format already says is dropped:
 * a datetime's trailing `_at` ("started_at" reads "Started"), a duration's `_sec`.
 *
 * @param {string} name
 * @param {{ type?: string, format?: string } | null} [field]
 * @returns {string}
 */
export function label(name, field) {
  const noise = field?.type === "datetime" ? /_at$/ : field?.format === "duration" ? /_(sec|seconds)$/ : null;
  const base = String(name).replace(noise || /$^/, "").replace(/[_-]+/g, " ").trim();
  return base.charAt(0).toUpperCase() + base.slice(1);
}

/** The labelled parts of a nested object value (`[{label, value}]`, one per key); null for anything that is not a plain object
 * (a list, a scalar, or a `{ref, title}` link, which the page draws as a link).
 *
 * @param {unknown} value
 * @returns {{ label: string, value: any }[] | null}
 */
export function parts(value) {
  if (value === null || typeof value !== "object" || Array.isArray(value) || "ref" in value) return null;
  return Object.entries(value).map(([key, v]) => ({ label: label(key), value: v }));
}

/** A field of an entity as the page shows it, by its type and `format` hint in the ontology model (`field`, the
 * `ontology_ui` field; absent for a key the kind does not declare): {label, text, kind, title?}. `kind` is "time",
 * "duration", "chip" (an enum with lifecycle classes; `tone` "done" for a finished value), "text", or "raw", left to the
 * page to draw (a link, a list, an object).
 *
 * @param {string} key
 * @param {any} value
 * @param {string} now
 * @param {{ type?: string, format?: string, classes?: import("./types").Classes } | null | undefined} field
 * @returns {{ label: string, text?: string, title?: string, kind: string, value?: any, tone?: string }}
 */
export function fieldView(key, value, now, field) {
  const name = label(key, field);
  const type = field?.type ?? (isTimestamp(value) ? "datetime" : null);
  if (type === "datetime" && isTimestamp(value)) return { label: name, text: ago(value, now), title: utc(value), kind: "time", value };
  if (field?.format === "duration" && isNumber(value)) return { label: name, text: duration(value), kind: "duration" };
  if (field?.classes && typeof value === "string") {
    const done = (field.classes.done || []).includes(value);
    return { label: name, text: value, kind: "chip", ...(done ? { tone: "done" } : {}) };
  }
  if (typeof value === "string" || isNumber(value) || typeof value === "boolean") return { label: name, text: String(value), kind: "text" };
  return { label: name, kind: "raw" };
}

/** A search snippet with a wikilink cut at either end made plain: the half at the start (`...|name]]`) and the half at the
 * end (`[[kind/id|na`) show only their words, so no raw brackets reach the page. A whole link is left for the page to draw.
 *
 * @param {string} text
 * @returns {string}
 */
export function tidy(text) {
  const words = (/** @type {string} */ cut) => (cut.includes("|") ? cut.slice(cut.lastIndexOf("|") + 1) : "");
  return String(text)
    .replace(/^([^[]*)\]\]/, (_, /** @type {string} */ cut) => words(cut))
    .replace(/\[\[([^\]]*)$/, (_, /** @type {string} */ cut) => words(cut));
}
