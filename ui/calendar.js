// The calendar (ADR 0078, 0082): a month of days, each listing what happened that day. Which kinds appear, and on which
// of their fields, is the ontology's `time` (the kind's domain time); nothing here names a kind. Pure (no DOM, no
// fetch), so it is tested under node: `queries` writes the month's questions, `calendar` turns their answers into a grid.

import { fieldsOf, rowOf, rowSpec } from "./panels.js";

const LIMIT = 200;
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const DAY = 86400000;
/**
 * @param {number} ms
 * @returns {string}
 */
const iso = (ms) => new Date(ms).toISOString().slice(0, 10);
/**
 * @param {string} date
 * @returns {number}
 */
const utcMs = (date) => Date.parse(`${date}T00:00:00Z`);
/**
 * @param {string} day
 * @returns {string}
 */
const monthOf = (day) => String(day).slice(0, 7);

/**
 * The kinds the calendar shows: each with a `time` field, as {kind, field}.
 *
 * @param {import("./types").Kinds} kinds
 * @returns {{ kind: string, field: string }[]}
 */
export function sources(kinds) {
  return [...kinds.values()].filter((def) => def.time?.length).map((def) => ({ kind: def.name, field: /** @type {string} */ (def.time[0]) }));
}

/**
 * One question per timed kind for `month` ("2026-11"): what happened in it, by that kind's own time field.
 *
 * @param {import("./types").Kinds} kinds
 * @param {string} month
 */
export function queries(kinds, month) {
  const [y, m] = /** @type {[number, number]} */ (month.split("-").map(Number));
  const start = `${month}-01`;
  const end = iso(Date.UTC(m === 12 ? y + 1 : y, m === 12 ? 0 : m, 1));
  return sources(kinds).map(({ kind, field }) => ({
    kind,
    field,
    query: { type: kind, where: { [field]: { ">=": start, "<": end } }, fields: [...new Set([...fieldsOf(rowSpec(/** @type {import("./types").Kind} */ (kinds.get(kind)))), field])], order: "when", limit: LIMIT },
  }));
}

/**
 * The weeks of a month, Monday first, as rows of seven days {date, inMonth}.
 *
 * @param {string} month
 * @returns {{ date: string, inMonth: boolean }[][]}
 */
export function weeks(month) {
  const [y, m] = /** @type {[number, number]} */ (month.split("-").map(Number));
  const first = Date.UTC(y, m - 1, 1);
  const lead = (new Date(first).getUTCDay() + 6) % 7;
  const last = Date.UTC(y, m, 0);
  const trail = 6 - ((new Date(last).getUTCDay() + 6) % 7);
  const out = [];
  for (let ms = first - lead * DAY; ms <= last + trail * DAY; ms += 7 * DAY) {
    out.push(Array.from({ length: 7 }, (_, i) => ({ date: iso(ms + i * DAY), inMonth: monthOf(iso(ms + i * DAY)) === month })));
  }
  return out;
}

/**
 * @param {string} month
 * @param {number} by
 * @returns {string}
 */
const step = (month, by) => { const [y, m] = /** @type {[number, number]} */ (month.split("-").map(Number)); return iso(Date.UTC(y, m - 1 + by, 1)).slice(0, 7); };

/** A month as a grid, from the answers: `answers` as [{def, field, page}], `changes` the `graph_recent` rows, `today` a
 * date, `now` the moment (rows say how long ago from it). Each cell carries its count and a count per kind; `days` holds, for a day, its rows by kind and what changed.
 *
 * @param {{ def: import("./types").Kind, field: string, page: import("./types").Page | null }[]} answers
 * @param {Record<string, any>[] | null} changes
 * @param {string} month
 * @param {string} today
 * @param {string} now
 */
export function calendar(answers, changes, month, today, now = today) {
  /** @type {Record<string, { groups: Map<string, any[]>, changes: any[] }>} */
  const days = {};
  const dayOf = (/** @type {string} */ date) => (days[date] ||= { groups: new Map(), changes: [] });
  for (const { def, field, page } of answers) {
    const row = rowOf(rowSpec(def));
    for (const item of (page && page.items) || []) {
      const date = String(item.fields?.[field] || item.when || "").slice(0, 10);
      if (monthOf(date) !== month) continue;
      const group = dayOf(date).groups;
      if (!group.has(def.name)) group.set(def.name, []);
      /** @type {any[]} */ (group.get(def.name)).push(row(item, now, { ref: null }));
    }
  }
  for (const c of changes || []) {
    const date = String((c.change === "new" ? c.created : c.updated) || "").slice(0, 10);
    if (monthOf(date) === month) dayOf(date).changes.push({ ref: c.ref, kind: c.type, title: c.title, change: c.change });
  }
  const shown = Object.fromEntries(Object.entries(days).map(([date, d]) => [date, { groups: [...d.groups].map(([kind, rows]) => ({ kind, rows })).sort((a, b) => a.kind.localeCompare(b.kind)), changes: d.changes }]));
  const count = (/** @type {string} */ date) => (shown[date]?.groups || []).map((g) => ({ kind: g.kind, count: g.rows.length }));
  const [y, m] = /** @type {[number, number]} */ (month.split("-").map(Number));
  return {
    month,
    title: `${MONTHS[m - 1]} ${y}`,
    prev: step(month, -1),
    next: step(month, 1),
    weeks: weeks(month).map((w) => w.map((d) => ({ ...d, today: d.date === today, kinds: d.inMonth ? count(d.date) : [] }))),
    days: shown,
  };
}
