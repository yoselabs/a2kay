// The entity page's related panels (ADR 0078): which questions to ask about an entity of each kind, and how an answer
// reads as rows. `plan` and `shape` are pure (no DOM, no fetch), so they are tested under node; app.js asks the
// questions of the owner API and draws the rows. A panel is data: {title, query | edge | edges, row}.

import { ago, fieldView, label, span, utc } from "./humanize.js";

/**
 * A catalog or kind name as a label: "harbor_log" reads "Harbor log".
 *
 * @param {string} name
 * @returns {string}
 */
export const labelOf = (name) => {
  const text = String(name).replace(/[_-]+/g, " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
};

/**
 * @param {string | null | undefined} ref
 * @returns {string}
 */
const kindOf = (ref) => /** @type {string} */ (String(ref ?? "").split("/")[0]);
/**
 * @param {string | null | undefined} iso
 * @returns {string}
 */
const day = (iso) => String(iso || "").slice(0, 10);
/**
 * @param {string} from
 * @param {string} to
 * @returns {number}
 */
const daysBetween = (from, to) => Math.round((Date.parse(day(to)) - Date.parse(day(from))) / 86400000);

const SCALARS = new Set(["string", "int", "float", "bool", "datetime"]);
const PAGE = 10;

// What a row of a kind needs to be drawn, read once from the model: its status field and classes, the queue hint's
// owner and due fields, the scalar summary fields. Data, so `shape` stays pure and the panel carries it.
/**
 * @param {import("./types").Kind} def
 * @returns {import("./types").RowSpec}
 */
export function rowSpec(def) {
  const field = (/** @type {string | undefined} */ name) => def.fields.find((f) => f.name === name);
  const queue = def.ui?.queue || null;
  const status = field(queue?.status) || def.fields.find((f) => f.classes && Object.keys(f.classes).length);
  const skip = new Set([status?.name, queue?.owner, queue?.due]);
  const summary = def.summary.map(field).filter((/** @type {import("./types").Field | undefined} */ f) => f && !skip.has(f.name) && SCALARS.has(f.type) && !f.many).map((f) => /** @type {import("./types").Field} */ (f)).map((f) => ({ name: f.name, type: f.type, format: f.format, classes: f.classes, time: def.time[0] === f.name }));
  return { inline: def.storage === "inline", status: status ? { name: status.name, classes: status.classes || {} } : null, queue, summary };
}

/**
 * @param {import("./types").RowSpec} spec
 * @returns {string[]}
 */
export const fieldsOf = (spec) => [...new Set(/** @type {string[]} */ ([spec.status?.name, spec.queue?.owner, spec.queue?.due, ...spec.summary.map((f) => f.name)].filter(Boolean)))];

/**
 * @param {{ name: string }} def
 * @param {string | null} ref
 * @param {import("./types").Kinds} kinds
 * @returns {import("./types").Panel}
 */
const incoming = (def, ref, kinds) => {
  const other = /** @type {import("./types").Kind} */ (kinds.get(def.name));
  return {
    key: def.name,
    title: pluralOf(labelOf(def.name)),
    query: { type: def.name, backlinks_of: ref, fields: fieldsOf(rowSpec(other)), ...(other.time.length ? { order: "-when" } : {}), limit: PAGE },
    row: "kind",
    spec: rowSpec(other),
  };
};

/**
 * @param {string} word
 * @returns {string}
 */
const pluralOf = (word) => (/s$/.test(word) ? word : `${word}s`);

// The ontology's own hints: `hide` drops a panel (or a field), `order` brings the named ones first, in that order.
/**
 * @template T
 * @param {T[]} items
 * @param {{ hide?: string[], order?: string[] } | undefined} hints
 * @param {(item: T) => string} keyOf
 * @returns {T[]}
 */
function hinted(items, hints, keyOf) {
  const hide = new Set(hints?.hide || []);
  const first = hints?.order || [];
  const rank = (/** @type {T} */ item) => { const at = first.indexOf(keyOf(item)); return at < 0 ? first.length : at; };
  return items.filter((i) => !hide.has(keyOf(i))).map((item, at) => ({ item, at })).sort((a, b) => rank(a.item) - rank(b.item) || a.at - b.at).map((x) => x.item);
}

/** The panels of an entity (the `entity_read` result), from the ontology model (`kinds`, a Map of kind name to kind):
 * what it links to, who links to it by kind, what it contains, then every link no field declares.
 *
 * @param {import("./types").Entity} entity
 * @param {import("./types").Kinds} kinds
 * @returns {import("./types").Panel[]}
 */
export function plan(entity, kinds) {
  const def = kinds.get(kindOf(entity.ref));
  const panels = [];
  const edges = new Set();
  for (const f of def?.fields || []) {
    if (f.type !== "link") continue;
    edges.add(f.name);
    panels.push({ key: f.name, title: labelOf(f.name), edge: f.name, row: "link" });
  }
  for (const kind of new Set((def?.incoming || []).map((i) => i.kind))) if (kinds.has(kind)) panels.push(incoming({ name: kind }, entity.ref, kinds));
  if (def?.shape === "container") panels.push({ key: "contains", title: "Contains", query: { parent: entity.ref, limit: PAGE }, row: "plain" });
  const rest = [...new Set((entity.links || []).filter((l) => l.dir === "out" && !edges.has(l.edge)).map((l) => l.edge))];
  if (rest.length) panels.push({ key: "links", title: "Links", edges: rest, row: "link" });
  const shown = hinted(panels, def?.ui, (p) => p.key);
  shown.push({ key: "linked_from", title: "Linked from", query: { backlinks_of: entity.ref, limit: 40 }, row: "backlink" });
  return shown;
}

/** The fields of an entity a page lists beside its panels: the kind's order first, hidden ones out, links left to their
 * panels, fields the kind says belong `together` as one block. Each block is `{name, value}` or `{group: [...]}`.
 *
 * @param {import("./types").Entity} entity
 * @param {import("./types").Kinds} kinds
 * @returns {({ name: string, value: any } | { group: { name: string, value: any }[] })[]}
 */
export function fieldLayout(entity, kinds) {
  const def = kinds.get(kindOf(entity.ref));
  const links = new Set((def?.fields || []).filter((f) => f.type === "link").map((f) => f.name));
  const entries = Object.entries(entity.fields || {}).filter(([name]) => !links.has(name)).map(([name, value]) => ({ name, value }));
  const ordered = hinted(entries, def?.ui, (e) => e.name);
  const blocks = [];
  const used = new Set();
  for (const entry of ordered) {
    if (used.has(entry.name)) continue;
    const together = (def?.ui?.together || []).find((g) => g.includes(entry.name));
    const group = together ? ordered.filter((e) => together.includes(e.name)) : [];
    if (group.length > 1) {
      for (const e of group) used.add(e.name);
      blocks.push({ group });
    } else blocks.push(entry);
  }
  return blocks;
}

// A fact is one small thing said about a row: who, when it is due, how long it has waited. `text` is plain words and
// `title` the exact UTC time for the hover. Facts replace the "a · b · c" strings: the page draws each its own way.
/**
 * @param {string} name
 * @returns {import("./types").Fact}
 */
const ownerFact = (name) => ({ icon: "owner", text: name });
/**
 * @param {string} due
 * @param {string | undefined} status
 * @param {string} now
 * @returns {import("./types").Fact}
 */
/**
 * @param {string} due
 * @param {boolean} waiting
 * @param {string} now
 * @returns {import("./types").Fact}
 */
function lateFact(due, waiting, now) {
  const late = waiting && day(due) < day(now);
  const text = late ? `overdue by ${span(daysBetween(due, now))}` : `due ${ago(due, now)}`;
  return { icon: "due", text, title: utc(due), ...(late ? { tone: "late" } : {}) };
}
/**
 * @param {string} when
 * @param {string} now
 * @returns {import("./types").Fact}
 */
const ageFact = (when, now) => ({ icon: "age", text: `${span(daysBetween(when, now))} old`, title: utc(when) });

/**
 * @param {import("./types").Item} r
 * @returns {{ ref: string, kind: string, title: string, chip: string }}
 */
const kindRow = (r) => ({ ref: r.ref, kind: kindOf(r.ref), title: r.title || r.ref, chip: labelOf(kindOf(r.ref)) });

/** A row's columns as the wire sends them (a string, or a list of them) as one string each. */
export const cells = (/** @type {Record<string, string | string[]> | null | undefined} */ fields) =>
  Object.fromEntries(Object.entries(fields || {}).map(([name, value]) => [name, Array.isArray(value) ? value.join(", ") : value]));

// A row of any kind, by its spec: the status as a chip (toned by its class), the queue's owner and due, the summary.
/**
 * @param {import("./types").RowSpec} spec
 * @returns {(r: import("./types").Item, now: string, entity: { ref: string | null }) => import("./types").Row}
 */
export function rowOf(spec) {
  return (r, now, entity) => {
    const f = cells(r.fields);
    const q = spec.queue;
    const status = spec.status && f[spec.status.name];
    const waiting = Boolean(q && (q.empty ? !f[q.empty] : status && (/** @type {{ classes: import("./types").Classes }} */ (spec.status).classes[/** @type {string} */ (q.waiting)] || []).includes(status)));
    /** @type {import("./types").Fact[]} */
    const facts = [];
    const owner = q?.owner ? f[q.owner] : undefined;
    if (owner) facts.push(ownerFact(owner));
    const due = q?.due ? f[q.due] : undefined;
    if (due) facts.push(lateFact(due, waiting, now));
    if (waiting && r.when) facts.push(ageFact(r.when, now));
    for (const s of spec.summary) {
      const value = f[s.name];
      if (value === undefined || value === "") continue;
      // A flag says its name when set and nothing when not: "due approximate", never "due approximate: true".
      if (s.type === "bool") {
        if (value === "true") facts.push({ icon: "text", text: label(s.name, s).toLowerCase() });
        continue;
      }
      facts.push(s.type === "datetime" ? { icon: "time", text: `${s.time ? "" : `${label(s.name, s).toLowerCase()} `}${ago(value, now)}`, title: utc(value) } : { icon: "text", text: /** @type {string} */ (fieldView(s.name, value, now, s).text) });
    }
    const late = facts.some((x) => x.tone === "late");
    const done = status && (/** @type {{ classes: import("./types").Classes }} */ (spec.status).classes.done || []).includes(status);
    // An inline kind has no page of its own: it links to its owner, unless this is that owner.
    const to = spec.inline ? (r.derived_from && r.derived_from !== entity.ref ? r.derived_from : null) : r.ref;
    const tone = late ? "late" : done ? "done" : "";
    return { ref: r.ref, to, title: r.title || r.ref, facts, chip: status || "", ...(tone ? { tone } : {}) };
  };
}

/** @type {Record<string, (r: import("./types").Item) => Record<string, any>>} */
const ROWS = { plain: kindRow, backlink: kindRow };

/** The outgoing links of an entity as rows: the `links` of a read, plus what its link fields hold. A read shows a link
 * field's value once, as `{ref, title}` in `fields`, and lists in `links` only what no field holds (a2kay-6cwt.21).
 *
 * @param {import("./types").Entity} entity
 * @returns {import("./types").EntityLink[]}
 */
function outLinks(entity) {
  const held = Object.entries(entity.fields || {}).flatMap(([edge, value]) =>
    (Array.isArray(value) ? value : [value]).filter((v) => v && typeof v.ref === "string").map((v) => ({ ref: v.ref, title: v.title, edge, dir: /** @type {const} */ ("out") })),
  );
  // A link whose target is gone has no ref: nothing to draw a row for, so it is left out rather than breaking the page.
  return [...held, ...(entity.links || []).filter((l) => l.dir === "out")].filter((l) => typeof l.ref === "string" && l.ref);
}

/**
 * A panel's rows. `answer` is the `find` page its query got; a panel of links reads the entity's own. `now` is a date.
 *
 * @param {import("./types").Panel} panel
 * @param {import("./types").Entity} entity
 * @param {import("./types").Page | null | undefined} answer
 * @param {string} now
 * @returns {{ title: string, rows: Record<string, any>[], total: number }}
 */
export function shape(panel, entity, answer, now) {
  const edges = panel.edges || (panel.edge ? [panel.edge] : null);
  const make = /** @type {(r: import("./types").Item, now: string, entity: import("./types").Entity) => Record<string, any>} */ (panel.row === "kind" ? rowOf(/** @type {import("./types").RowSpec} */ (panel.spec)) : ROWS[panel.row]);
  const rows = edges
    ? outLinks(entity).filter((l) => l.edge && edges.includes(l.edge)).map((l) => ({ ref: l.ref, kind: kindOf(l.ref), title: l.title, ...(panel.edges ? { chip: l.edge } : {}) }))
    : ((answer?.items) || []).filter((r) => r.ref !== entity.ref).map((r) => make(r, now, entity));
  return { title: panel.title, rows, total: edges ? rows.length : Math.max(answer?.total ?? 0, rows.length) };
}
