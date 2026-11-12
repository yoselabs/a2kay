// Triage (ADR 0078, 0082): what waits for the owner, from every kind whose ontology `ui.queue` hint says its items wait
// (a status class, who owes it, when it is due). Pure (no DOM, no fetch), so it is tested under node: `queues` writes the
// questions, `queue` turns their answers into age lanes of cards. The page only draws it; nothing here writes.

import { span } from "./humanize.js";
import { rowOf, rowSpec } from "./panels.js";

const LIMIT = 200;
const SCALARS = new Set(["string", "int", "float", "bool", "datetime"]);

/** One question per kind with a queue hint, as {kind, def, query}: its waiting items, the origin first (`when`). */
export function queues(kinds) {
  return [...kinds.values()]
    .filter((def) => def.ui?.queue)
    .map((def) => ({
      kind: def.name,
      def,
      query: {
        type: def.name,
        where: { [def.ui.queue.status]: `@${def.ui.queue.waiting}` },
        fields: def.fields.filter((f) => SCALARS.has(f.type) && !f.many).map((f) => f.name),
        order: "when",
        limit: LIMIT,
      },
    }));
}

const day = (iso) => String(iso || "").slice(0, 10);
const daysBetween = (from, to) => Math.round((Date.parse(day(to)) - Date.parse(day(from))) / 86400000);

/** What the owner pastes to an agent to review one item: the decision is filed only after the owner decides in chat. */
export function command(card) {
  return [
    "Review this item with me, and file it only after I decide.",
    `Where it came from: ${card.origin?.title || card.origin?.ref || "unknown"} (${card.origin?.ref || card.ref})`,
    `Item: "${card.title}", ${card.facts.map((f) => f.text).join(", ")}`,
    ...Object.entries(card.fields).map(([name, value]) => `${name}: ${value}`),
    "Read the origin for its version, then call update(ref, version, review={line_key, decision}) with my decision: confirmed, waiting, done, not_mine or dismissed.",
  ].join("\n");
}

// Oldest waiting first: a lane is how long its items have waited.
const LANES = [
  ["month", "Waited over a month", 30],
  ["weeks", "Two to four weeks", 14],
  ["recent", "Under two weeks", 0],
];

/** The queue from each queue's answer, `sources` as [{def, page}], the titles of their origins ({ref: title}) and `now`
 * (a date): age lanes of cards, each lane oldest first, and the counts the tiles show. */
export function queue(sources, titles, now) {
  const cards = [];
  let total = 0;
  for (const { def, page } of sources) {
    const hint = def.ui.queue;
    const row = rowOf(rowSpec(def));
    total += page?.total ?? (page?.items || []).length;
    for (const item of (page && page.items) || []) {
      const made = row(item, now, { ref: null });
      const origin = item.derived_from ? { ref: item.derived_from, title: titles[item.derived_from] || item.derived_from } : null;
      const fields = Object.fromEntries(Object.entries(item.fields || {}).filter(([, v]) => v !== null && v !== ""));
      const card = { ...made, kind: def.name, origin, fields, owner: item.fields?.[hint.owner], started: item.when, days: Math.max(daysBetween(item.when, now), 0) };
      cards.push({ ...card, copy: command(card) });
    }
  }
  cards.sort((a, b) => String(a.started).localeCompare(String(b.started)));
  const lanes = LANES.map(([key, title, min], i) => ({
    key,
    title,
    cards: cards.filter((c) => c.days >= min && (i === 0 || c.days < LANES[i - 1][2])),
  })).filter((lane) => lane.cards.length);
  const late = (c) => c.tone === "late";
  return {
    total,
    counts: { total: cards.length, overdue: cards.filter(late).length, mine: cards.filter((c) => c.owner === "me").length, others: cards.filter((c) => c.owner !== "me").length },
    oldest: cards.length ? span(Math.max(...cards.map((c) => c.days))) : null,
    lanes,
  };
}
