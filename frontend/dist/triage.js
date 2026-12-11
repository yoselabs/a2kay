// Triage (ADR 0078, 0082): what waits for the owner, from every kind whose ontology `ui.queue` hint says its items wait
// (a status class, who owes it, when it is due). Pure (no DOM, no fetch), so it is tested under node: `queues` writes the
// questions, `queue` turns their answers into age lanes of cards. The page only draws it; nothing here writes.

import { span } from "./humanize.js";
import { cells, rowOf, rowSpec } from "./panels.js";

const LIMIT = 200;
const SCALARS = new Set(["string", "int", "float", "bool", "datetime"]);

/** Whether an item waits by the kind's queue hint: its status is in the waiting class, or (an `empty` queue) its field is blank.
 * The server filters a status class; an empty-test is made here, since `find` has no such operator (ADR 0086).
 *
 * @param {import("./types").QueuedKind} def
 * @param {import("./types").Item} item
 * @returns {boolean}
 */
const waits = (def, item) => {
  const hint = def.ui.queue;
  if (!hint.empty) return true;
  const value = item.fields?.[hint.empty];
  return value === undefined || value === null || value === "" || (Array.isArray(value) && !value.length);
};

/**
 * How many items of a queue's answer wait.
 *
 * @param {import("./types").QueuedKind} def
 * @param {import("./types").Page | null | undefined} page
 * @returns {number}
 */
export const waiting = (def, page) => (def.ui.queue.empty ? ((page?.items) || []).filter((i) => waits(def, i)).length : (page?.total ?? ((page?.items) || []).length));

/**
 * One question per kind with a queue hint, as {kind, def, query}: its waiting items, the origin first (`when`).
 *
 * @param {import("./types").Kinds} kinds
 */
export function queues(kinds) {
  return /** @type {import("./types").QueuedKind[]} */ ([...kinds.values()].filter((def) => def.ui?.queue))
    .map((def) => ({
      kind: def.name,
      def,
      query: {
        type: def.name,
        ...(def.ui.queue.empty ? {} : { where: { [/** @type {string} */ (def.ui.queue.status)]: `@${def.ui.queue.waiting}` } }),
        // `title` is the row's own: a kind that also declares it as a field (the question of an ask) is not asked for it twice.
        fields: def.fields.filter((f) => SCALARS.has(f.type) && !f.many && f.name !== "title").map((f) => f.name),
        order: "when",
        limit: LIMIT,
      },
    }));
}

/**
 * @param {string | null | undefined} iso
 * @returns {string}
 */
const day = (iso) => String(iso || "").slice(0, 10);
/**
 * @param {string | undefined} from
 * @param {string} to
 * @returns {number}
 */
const daysBetween = (from, to) => Math.round((Date.parse(day(to)) - Date.parse(day(from))) / 86400000);

/**
 * What the owner pastes to an agent to review one item: the decision is filed only after the owner decides in chat.
 *
 * @param {import("./types").TriageCard} card
 * @returns {string}
 */
function command(card) {
  if (card.empty) {
    return [
      "Help me answer this question from the system, and set the answer only after I decide.",
      `Question: "${card.title}" (${card.ref})`,
      ...Object.entries(card.fields).map(([name, value]) => `${name}: ${value}`),
      `Read it, then call update(ref, version, fields={${card.empty}: <my answer>}); the one who asked applies it and deletes the question.`,
    ].join("\n");
  }
  return [
    "Review this item with me, and file it only after I decide.",
    `Where it came from: ${card.origin?.title || card.origin?.ref || "unknown"} (${card.origin?.ref || card.ref})`,
    `Item: "${card.title}" (${card.itemRef}), ${card.facts.map((f) => f.text).join(", ")}`,
    ...Object.entries(card.fields).map(([name, value]) => `${name}: ${value}`),
    `Read it for its version, then call update(ref, version, fields={${card.status}: <my decision>}) with the status I choose.`,
  ].join("\n");
}

// Oldest waiting first: a lane is how long its items have waited.
/** @type {[string, string, number][]} */
const LANES = [
  ["month", "Waited over a month", 30],
  ["weeks", "Two to four weeks", 14],
  ["recent", "Under two weeks", 0],
];

/** The queue from each queue's answer, `sources` as [{def, page}], the titles of their origins ({ref: title}) and `now`
 * (a date): age lanes of cards, each lane oldest first, and the counts the tiles show.
 *
 * @param {{ def: import("./types").QueuedKind, page: import("./types").Page | null | undefined }[]} sources
 * @param {Record<string, string>} titles
 * @param {string} now
 */
export function queue(sources, titles, now) {
  /** @type {(import("./types").TriageCard & { copy: string })[]} */
  const cards = [];
  let total = 0;
  for (const { def, page } of sources) {
    const hint = def.ui.queue;
    const row = rowOf(rowSpec(def));
    total += waiting(def, page);
    for (const item of ((page?.items) || []).filter((i) => waits(def, i))) {
      const made = row(item, now, { ref: null });
      const origin = item.derived_from ? { ref: item.derived_from, title: titles[item.derived_from] || item.derived_from } : null;
      const fields = Object.fromEntries(Object.entries(item.fields || {}).filter(([, v]) => v !== null && v !== ""));
      const card = { ...made, kind: def.name, empty: hint.empty, status: hint.status, itemRef: item.ref, origin, fields, owner: cells(item.fields)[/** @type {string} */ (hint.owner)], started: item.when ?? undefined, days: Math.max(daysBetween(item.when ?? undefined, now), 0) };
      cards.push({ ...card, copy: command(card) });
    }
  }
  cards.sort((a, b) => String(a.started).localeCompare(String(b.started)));
  const lanes = LANES.map(([key, title, min], i) => ({
    key,
    title,
    cards: cards.filter((c) => c.days >= min && (i === 0 || c.days < /** @type {[string, string, number]} */ (LANES[i - 1])[2])),
  })).filter((lane) => lane.cards.length);
  const late = (/** @type {import("./types").TriageCard} */ c) => c.tone === "late";
  return {
    total,
    counts: { total: cards.length, overdue: cards.filter(late).length, mine: cards.filter((c) => c.owner === "me").length, others: cards.filter((c) => c.owner && c.owner !== "me").length },
    oldest: cards.length ? span(Math.max(...cards.map((c) => c.days))) : null,
    lanes,
  };
}
