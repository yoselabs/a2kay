// The entity page's related panels (ADR 0078): which questions to ask about an entity of each kind, and how an answer
// reads as rows. `plan` and `shape` are pure (no DOM, no fetch), so they are tested under node; app.js asks the
// questions of the owner API and draws the rows. A panel is data: {title, query | edge | edges, row}.

import { ago, span, utc } from "./humanize.js";

const LIVE = { status: "@live" };
const ITEM_FIELDS = ["text", "status", "owed_by", "due"];
const TASK_FIELDS = ["status", "due"];

/** A catalog or kind name as a label: "action_item" reads "Action item". */
export const labelOf = (name) => {
  const text = String(name).replace(/[_-]+/g, " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
};

const kindOf = (ref) => ref.split("/")[0];
const day = (iso) => String(iso || "").slice(0, 10);
const daysBetween = (from, to) => Math.round((Date.parse(day(to)) - Date.parse(day(from))) / 86400000);

const itemsOfCall = (call, extra = {}) => ({ type: "action_item", where: { conversation: call, ...extra }, fields: ITEM_FIELDS, order: "-when", limit: 20 });

// What to ask for each kind, in the order the panels show. `edge` reads the entity's own links (no question to ask).
const KIND_PANELS = {
  conversation: (e) => [
    { title: "Action items", query: itemsOfCall(e.ref), row: "item" },
    { title: "People", edge: "people", row: "link" },
    { title: "Projects", edge: "projects", row: "link" },
    { title: "Companies", edge: "companies", row: "link" },
    { title: "Tasks from this call", query: { type: "task", backlinks_of: e.ref, edge: "sources", fields: TASK_FIELDS, limit: 10 }, row: "task" },
  ],
  person: (e) => [
    { title: "Recent calls", query: { type: "conversation", backlinks_of: e.ref, edge: "people", order: "-when", limit: 6 }, row: "call" },
    { title: "Projects", query: { type: "project", backlinks_of: e.ref, limit: 8 }, row: "plain" },
  ],
  project: (e) => [
    { title: "Open tasks", query: { type: "task", parent: e.ref, where: LIVE, fields: TASK_FIELDS, limit: 10 }, row: "task" },
    { title: "Open action items", query: { type: "action_item", backlinks_of: e.ref, where: LIVE, fields: ITEM_FIELDS, order: "-when", limit: 8 }, row: "item" },
    { title: "Recent calls", query: { type: "conversation", backlinks_of: e.ref, edge: "projects", order: "-when", limit: 6 }, row: "call" },
    { title: "Contains", query: { parent: e.ref, limit: 10 }, row: "plain" },
  ],
  // An action item is a line of its call's minutes, not an entity: it has no page, so no panels.
  task: () => [{ title: "Source calls", edge: "sources", row: "link" }],
};

/** The panels of an entity (the `entity_read` result): the kind's own, the links no panel shows, then who links here. */
export function plan(entity) {
  const kind = kindOf(entity.ref);
  const panels = (KIND_PANELS[kind] || (() => []))(entity);
  const covered = new Set(panels.filter((p) => p.edge).map((p) => p.edge));
  const rest = [...new Set((entity.links || []).filter((l) => l.dir === "out" && !covered.has(l.edge)).map((l) => l.edge))];
  if (rest.length) panels.push({ title: "Links", edges: rest, row: "link" });
  panels.push({ title: "Linked from", query: { backlinks_of: entity.ref, limit: 40 }, row: "backlink" });
  return panels;
}

// A fact is one small thing said about a row: who, when it is due, how long it has waited. `text` is plain words and
// `title` the exact UTC time for the hover. Facts replace the "a · b · c" strings: the page draws each its own way.
export const ownerFact = (name) => ({ icon: "person", text: name });
export function dueFact(due, status, now) {
  const late = status === "open" && day(due) < day(now);
  const text = late ? `overdue by ${span(daysBetween(due, now))}` : `due ${ago(due, now)}`;
  return { icon: "due", text, title: utc(due), ...(late ? { tone: "late" } : {}) };
}
export const ageFact = (when, now) => ({ icon: "age", text: `${span(daysBetween(when, now))} old`, title: utc(when) });

// An action item: its text, who owes it, when it is due, and how long it has waited while open.
export function itemRow(item, now, entity) {
  const f = item.fields || {};
  const open = f.status === "open";
  const facts = [f.owed_by && ownerFact(f.owed_by), f.due && dueFact(f.due, f.status, now), open && item.when && ageFact(item.when, now)].filter(Boolean);
  const late = facts.some((x) => x.tone === "late");
  // An action item has no page of its own: it links to its call, unless this is that call.
  const to = item.derived_from && item.derived_from !== entity.ref ? item.derived_from : null;
  return { ref: item.ref, to, title: f.text || item.title, facts, chip: f.status || "", ...(late ? { tone: "late" } : {}) };
}

const dueOnly = (t, now) => (t.fields?.due ? [dueFact(t.fields.due, t.fields.status, now)] : []);
const kindRow = (r) => ({ ref: r.ref, kind: kindOf(r.ref), title: r.title, chip: labelOf(kindOf(r.ref)) });

const ROWS = {
  item: itemRow,
  task: (t, now) => ({ ref: t.ref, title: t.title, facts: dueOnly(t, now), chip: t.fields?.status || "" }),
  call: (c, now) => ({ ref: c.ref, title: c.title, facts: c.when ? [{ icon: "time", text: ago(c.when, now), title: utc(c.when) }] : [] }),
  plain: kindRow,
  backlink: kindRow,
};

/** A panel's rows. `answer` is the `find` page its query got; a panel of links reads the entity's own. `now` is a date. */
export function shape(panel, entity, answer, now) {
  const edges = panel.edges || (panel.edge ? [panel.edge] : null);
  const rows = edges
    ? (entity.links || []).filter((l) => l.dir === "out" && edges.includes(l.edge)).map((l) => ({ ref: l.ref, kind: kindOf(l.ref), title: l.title, ...(panel.edges ? { chip: l.edge } : {}) }))
    : ((answer && answer.items) || []).filter((r) => r.ref !== entity.ref).map((r) => ROWS[panel.row](r, now, entity));
  return { title: panel.title, rows, total: edges ? rows.length : Math.max(answer?.total ?? 0, rows.length) };
}
