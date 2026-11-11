// The triage queue (ADR 0078, a2kay-d824.3): the open action items of every call, in one list that answers "what has
// waited longest, and what is mine". Pure (no DOM, no fetch), so it is tested under node: `QUERY` is the one question,
// `queue` turns its answer into sections of calls with rows. The page only draws it; nothing here writes.

import { span } from "./humanize.js";
import { itemRow } from "./panels.js";

/** The one question: every open action item, the call it came from first (`when` is the call's start). */
export const QUERY = {
  type: "action_item",
  where: { status: "@live" },
  fields: ["text", "status", "owed_by", "due", "line_key", "conversation"],
  order: "when",
  limit: 200,
};

const day = (iso) => String(iso || "").slice(0, 10);
const daysBetween = (from, to) => Math.round((Date.parse(day(to)) - Date.parse(day(from))) / 86400000);

/** What the owner pastes to an agent to review one item: the review verb only runs after the owner decides in chat. */
export function command(row, callTitle) {
  return [
    "Review this action item with me, and file it only after I decide.",
    `Call: ${callTitle || row.call} (${row.call})`,
    `Item: "${row.title}", ${row.facts.map((f) => f.text).join(", ")}`,
    `Line key: ${row.line}`,
    "Read the call for its version, then use the review verb on it with my decision: confirmed, waiting, done, not_mine or dismissed.",
  ].join("\n");
}

const SECTIONS = [
  ["overdue", "Overdue"],
  ["mine", "Mine"],
  ["others", "Waiting on others"],
];

/** The queue from the answer to `QUERY` and a list of calls (for their titles), as of `now` (a date). */
export function queue(page, calls, now) {
  const titles = new Map(((calls && calls.items) || []).map((c) => [c.ref, c.title]));
  const when = new Map(((calls && calls.items) || []).map((c) => [c.ref, c.when]));
  const rows = ((page && page.items) || []).map((item) => {
    const call = item.derived_from || item.fields?.conversation;
    const row = { ...itemRow(item, now, { ref: null }), to: call, call, line: item.fields?.line_key, owedBy: item.fields?.owed_by, started: item.when };
    return { ...row, copy: command(row, titles.get(call)) };
  });
  const bucket = (row) => (row.tone === "late" ? "overdue" : row.owedBy === "me" ? "mine" : "others");
  const sections = SECTIONS.map(([key, title]) => {
    const groups = new Map();
    for (const row of rows.filter((r) => bucket(r) === key)) {
      if (!groups.has(row.call)) groups.set(row.call, { call: { ref: row.call, title: titles.get(row.call) || row.call, when: when.get(row.call) || row.started }, rows: [] });
      groups.get(row.call).rows.push(row);
    }
    return { key, title, groups: [...groups.values()] };
  }).filter((s) => s.groups.length);
  const oldest = rows.length ? Math.max(...rows.map((r) => daysBetween(r.started, now))) : null;
  return {
    total: page?.total ?? rows.length,
    counts: { total: rows.length, overdue: rows.filter((r) => r.tone === "late").length, mine: rows.filter((r) => r.owedBy === "me").length, others: rows.filter((r) => r.owedBy !== "me").length },
    oldest: oldest === null ? null : span(oldest),
    sections,
  };
}
