// The owner's read-only web UI (ADR 0078): plain ES modules, no build, no dependencies.
// Every read is a POST to /api/<verb>; the server answers only a local page and nothing here writes.

import { toDom } from "./markdown.js";
import { canvasPoint, hideTip, installTips, showTip } from "./interact.js";
import { ago, fieldView, parts, tidy, utc } from "./humanize.js";
import { look } from "./look.js";
import { kindsOf } from "./model.js";
import { fieldLayout, fieldsOf, labelOf, plan, rowOf, rowSpec, shape } from "./panels.js";
import { graph, labelled, pick, shortTitle, visible } from "./graph.js";
import { MOTION, TONE_FILL, edgeCss, liveGraph } from "./livegraph.js";
import { asOf as graphAsOf, monthName, monthsOf, thin } from "./evolve.js";
import { calendar, queries as calendarQueries } from "./calendar.js";
import { growth, heat, line, tiles as kindTiles } from "./dashboard.js";
import { asOf, busiest, clusters, countSpots, focus, kindMap, monthEnd, recent, settleMap, strongest, timeline } from "./kindmap.js";
import { queue, queues, waiting } from "./triage.js";
import { badgeOf, firstLine, messageOf, pathOf, personName, pluralOf, refOfUri, routeOf, titleOf } from "./route.js";
import { doctorProblems, embedProblems, healthProblems, historyProblems, homeTrouble, infoCount, jobProblems, pendingProblems, serverProblems, validateProblems } from "./problems.js";

const view = /** @type {HTMLElement} */ (document.getElementById("view"));
const WIKILINK = /\[\[([^\]|]+)(?:\|([^\]]*))?\]\]/g;

/**
 * @param {string} verb
 * @param {Record<string, any>} [args]
 * @returns {Promise<any>} the reply, as the contract's sample for this verb shows it
 */
export async function api(verb, args = {}) {
  const reply = await fetch(`/api/${verb}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(args) });
  const data = await reply.json();
  if (!reply.ok) throw new Error(data?.error?.message || data?.message || `${verb} failed (${reply.status})`);
  return data;
}

/**
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {Record<string, string>} [attrs]
 * @param {...(Node | string)} kids
 * @returns {HTMLElementTagNameMap[K]}
 */
function el(tag, attrs = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v; else node.setAttribute(k, v);
  }
  for (const kid of kids) node.append(kid);
  return node;
}

/** @param {string} ref @param {string} [text] */
const entityLink = (ref, text) => el("a", { href: `#/e/${ref}` }, text || ref);

const nowIso = () => new Date().toISOString();

// A time as plain words ("last month"), its exact UTC time on hover.
const timeEl = (/** @type {string} */ value) => el("time", { datetime: value, title: utc(value) }, ago(value, nowIso()));

// The ontology as the server derives it (ontology_ui), read once at start: every kind by name.
/** @type {import("./types").Kinds} */
const model = new Map();
async function loadModel() {
  try {
    for (const [name, kind] of kindsOf(await api("ontology_ui"))) model.set(name, kind);
  } catch { /* the pages still draw, every kind with the plain look */ }
}
const kindLook = (/** @type {string} */ kind) => look(kind, model.get(kind)?.shape);

// A kind as a chip: its icon and colour, the same everywhere the kind is named.
/** @param {string} kind @param {string} [text] */
function kindChip(kind, text) {
  return el("span", { class: "chip tone-slate" }, text || labelOf(kind));
}

// A person as round initials. "me" and "others" are the owner and everyone else; the rest get a colour from the name.
/** @param {string} name */
function avatar(name) {
  const { initials, tone } = badgeOf(name);
  return el("span", { class: `avatar av-${tone}`, "aria-hidden": "true" }, initials);
}

// One small thing said about a row (panels.js `facts`): who, when due, how long it has waited.
/** @param {import("./types").Fact} f */
function factEl(f) {
  const body = f.icon === "owner" ? [avatar(f.text), personName(f.text)] : f.icon === "text" ? [f.text] : [el("span", { class: "fact-label" }, f.icon === "due" ? "due" : f.icon === "age" ? "waiting" : "at"), f.text];
  return el("span", { class: `fact${f.tone ? ` fact-${f.tone}` : ""}`, ...(f.title ? { title: f.title } : {}) }, ...body);
}
const factsEl = (/** @type {import("./types").Fact[]} */ facts) => el("div", { class: "facts" }, ...facts.map(factEl));

// A search snippet is a few lines of text: wikilinks become links, everything else stays a text node.
/** @param {string} raw */
function renderSnippet(raw) {
  const text = tidy(raw);
  const out = document.createDocumentFragment();
  let last = 0;
  for (const m of text.matchAll(WIKILINK)) {
    out.append(text.slice(last, m.index));
    const target = (m[1] ?? "").trim();
    out.append(/^[a-z_]+\/[^\s]+$/.test(target) ? entityLink(target, m[2] || target) : m[0]);
    last = m.index + m[0].length;
  }
  out.append(text.slice(last));
  return out;
}

/** @param {any} value @returns {Node} */
function renderValue(value) {
  if (value === null || value === undefined) return document.createTextNode("");
  if (Array.isArray(value)) {
    const box = el("span");
    value.forEach((v, i) => { if (i) box.append(", "); box.append(renderValue(v)); });
    return box;
  }
  if (typeof value === "object") {
    if ("ref" in value && value.ref) return entityLink(value.ref, value.title);
    if ("ref" in value) return document.createTextNode(value.title || "");
    const nested = el("dl", { class: "nested" });
    for (const part of parts(value) ?? []) nested.append(el("dt", {}, part.label), el("dd", {}, renderValue(part.value)));
    return nested;
  }
  return document.createTextNode(String(value));
}

// Each navigation is a number. A page that was slow to answer paints only while it is still the page asked for, so it
// never covers the one the owner moved on to.
let navigation = 0;
const paint = (/** @type {number} */ mine, /** @type {(Node | string)[]} */ ...nodes) => { if (mine === navigation) view.replaceChildren(...nodes); };

// A titled card for the entity page's side rail.
/** @param {string} title @param {Node} body @param {number} [count] */
function panel(title, body, count) {
  const head = el("h3", {}, title);
  if (count !== undefined) head.append(el("span", { class: "count" }, String(count)));
  return el("section", { class: "panel" }, head, body);
}

// One row of a related panel: the name (a link when it has a page), a chip, and the facts under it.
/** @param {import("./types").Row & { kind?: string }} row */
function panelRow(row) {
  const name = row.to === null ? el("span", {}, row.title) : entityLink(row.to || row.ref, row.title);
  const main = el("div", { class: "row-main" }, name);
  if (row.chip) main.append(row.kind ? kindChip(row.kind, row.chip) : el("span", { class: `chip ${row.tone || row.chip}` }, row.chip));
  const li = el("li", {}, main);
  if (row.facts?.length) li.append(factsEl(row.facts));
  return li;
}

// The graph on screen stops its layout when the page changes (`route` calls this): a layout left running would keep the
// page's timers busy for a canvas nobody sees.
/** @type {(() => void) | null} */
let leave = null;

// What each edge type in a graph looks like, as a legend (its colour on the canvas, then its name).
/** @param {import("./types").Graph} g */
function edgeKey(g) {
  const types = [...new Set(g.edges.map((e) => e.type))].sort();
  return types.map((t) => {
    const swatch = el("i", { class: "graph-swatch" });
    swatch.style.background = edgeCss(t);
    return el("span", { class: "graph-key" }, swatch, labelOf(t));
  });
}

// What a graph says on hover: the name, its kind, and how many links.
const nodeTip = (/** @type {import("./types").GNode | null | undefined} */ node, /** @type {number} */ links) => [node ? node.title : "", node ? labelOf(node.kind) : "", `${links} ${links === 1 ? "link" : "links"} · click to open, drag to move`];

// Zoom in, zoom out, frame everything, shade the groups: the buttons beside a graph canvas.
/** @param {ReturnType<typeof liveGraph>} live */
function viewButtons(live) {
  let remembered = "alive";
  try { remembered = (localStorage.getItem("graph-motion") ?? "") in MOTION ? localStorage.getItem("graph-motion") ?? "alive" : "alive"; } catch { /* no storage: the default */ }
  const button = (/** @type {string} */ text, /** @type {string} */ label, /** @type {() => void} */ run) => {
    const b = el("button", { class: "btn btn-sm", type: "button", "aria-label": label, title: label }, text);
    b.addEventListener("click", run);
    return b;
  };
  const groups = el("input", { type: "checkbox", checked: "" });
  groups.addEventListener("change", () => live.groups(groups.checked));
  const mood = el("select", { "aria-label": "How much the graph moves" }, ...Object.entries(MOTION).map(([name, m]) => new Option(m.label, name, name === remembered, name === remembered)));
  mood.addEventListener("change", () => {
    live.motion(mood.value);
    try { localStorage.setItem("graph-motion", mood.value); } catch { /* private window: the choice lasts the visit */ }
  });
  live.motion(remembered);
  return [button("+", "Zoom in", () => live.zoomBy(1.4)), button("−", "Zoom out", () => live.zoomBy(1 / 1.4)), button("Fit", "Frame everything", () => live.fitView()), el("label", { class: "graph-filter" }, groups, " Groups"), mood];
}

// The local graph: one entity's neighbourhood, asked for when the owner opens it (a page never pays for it unasked).
/** @param {string} ref */
function graphPanel(ref) {
  const [type = "", ...rest] = ref.split("/");
  const body = el("div", { class: "graph" });
  const open = el("button", { class: "btn btn-sm", type: "button" }, "Show graph");
  body.append(open);
  const hidden = { kinds: new Set(), edges: new Set() };
  let steps = 1;
  /** @type {ReturnType<typeof liveGraph> | null} */
  let live = null;
  const canvas = el("canvas", { class: "graph-canvas", "aria-label": "Graph of what this entity links to" });
  const controls = el("div", { class: "graph-controls" });
  const filters = el("details", { class: "graph-filters" }, el("summary", {}, "Filters"), controls);
  const note = el("p", { class: "empty" });
  const key = el("div", { class: "graph-controls" });
  /** @type {import("./types").Graph | null} */
  let whole = null;

  const relayout = () => {
    if (!whole || !live) return;
    const shown = visible(whole, { kinds: [...hidden.kinds], edges: [...hidden.edges] });
    live.show(shown);
    key.replaceChildren(...edgeKey(shown));
  };
  const toggle = (/** @type {Set<string>} */ set, /** @type {string} */ name, /** @type {string} */ label) => {
    const box = el("input", { type: "checkbox", checked: "" });
    box.addEventListener("change", () => { if (box.checked) set.delete(name); else set.add(name); relayout(); });
    return el("label", { class: "graph-filter" }, box, ` ${label}`);
  };
  const load = async () => {
    open.disabled = true;
    note.textContent = "Walking the links…";
    try {
      const walk = await api("graph_walk", { type, id: rest.join("/"), steps });
      whole = graph(walk, ref);
      controls.replaceChildren(
        ...whole.kinds.map((k) => toggle(hidden.kinds, k, labelOf(k))),
        ...whole.edgeTypes.map((t) => toggle(hidden.edges, t, labelOf(t))),
      );
      note.textContent = whole.truncated ? `Showing the first ${whole.nodes.length} entities; there are more.` : whole.nodes.length < 2 ? "Nothing links here yet." : "";
      relayout();
    } catch (error) {
      note.textContent = messageOf(error);
    }
    open.disabled = false;
  };
  const hops = el("button", { class: "btn btn-sm", type: "button" }, "2 hops");
  hops.addEventListener("click", async () => { steps = steps === 1 ? 2 : 1; hops.textContent = steps === 1 ? "2 hops" : "1 hop"; await load(); });
  open.addEventListener("click", async () => {
    open.hidden = true;
    const bar = el("div", { class: "graph-bar" }, hops);
    body.append(canvas, bar, key, filters, note);
    live = liveGraph(canvas, { tone: (k) => kindLook(k).tone, describe: nodeTip, open: (uri) => { location.hash = `#/e/${refOfUri(uri)}`; }, pinCentre: true, height: 460 });
    bar.append(...viewButtons(live));
    const alive = live;
    leave = () => alive.dispose();
    await load();
  });
  return panel("Graph", body);
}

// The related panels fill in as their questions are answered; an empty one stays out of the page.
/** @param {HTMLElement} rail @param {any} entity @param {HTMLElement} article */
function fillPanels(rail, entity, article) {
  const today = nowIso();
  const panels = plan(entity, model);
  const slots = panels.map(() => rail.appendChild(el("div", { class: "contents" })));
  article.firstElementChild?.append(graphPanel(entity.ref)); // wide, under the body: a graph needs room
  const blocks = fieldLayout(entity, model);
  const fieldsOfKind = new Map((model.get(entity.ref.split("/")[0])?.fields || []).map((f) => [f.name, f]));
  if (blocks.length) {
    const list = el("dl");
    const one = (/** @type {{ name: string, value: any }} */ { name, value }) => fieldView(name, value, nowIso(), fieldsOfKind.get(name));
    const drawn = (/** @type {ReturnType<typeof fieldView>} */ v, /** @type {any} */ value) => (v.kind === "raw" ? renderValue(value) : v.kind === "time" ? timeEl(value) : v.kind === "chip" ? el("span", { class: `chip ml-0 ${v.tone || ""}` }, v.text ?? "") : (v.text ?? ""));
    blocks.forEach((/** @type {any} */ b) => {
      if (b.group) {
        const facts = b.group.map((/** @type {{ name: string, value: any }} */ e) => { const v = one(e); return el("span", { class: "fact" }, `${v.label} `, drawn(v, e.value)); });
        list.append(el("dt", {}), el("dd", {}, el("div", { class: "facts" }, ...facts)));
      } else {
        const v = one(b);
        list.append(el("dt", {}, v.label), el("dd", {}, drawn(v, b.value)));
      }
    });
    const at = panels.findIndex((p) => p.key === "links" || p.key === "linked_from");
    slots[at]?.before(panel("Fields", list));
  }
  panels.forEach(async (p, i) => {
    let answer = null;
    try {
      if (p.query) answer = await api("graph_query", p.query);
    } catch (error) {
      if (view.firstChild === article) slots[i]?.append(panel(p.title, el("p", { class: "error" }, messageOf(error))));
      return;
    }
    if (view.firstChild !== article) return; // the owner moved on
    const shaped = shape(p, entity, answer, today);
    if (!shaped.rows.length) return;
    const list = el("ul", { class: "rows" });
    for (const row of /** @type {any[]} */ (shaped.rows)) list.append(panelRow(row));
    slots[i]?.append(panel(p.title, list, shaped.total));
  });
}

// A body's [[links]] show the target's title, and a target that does not exist is marked as broken. The title read is the
// cheap one (an outline carries the title and no body); at most MAX_LINKS distinct links are asked about per page.
const MAX_LINKS = 30;
/** @param {HTMLElement} root @param {number} mine */
async function resolveLinks(root, mine) {
  const links = [...root.querySelectorAll('a[href^="#/e/"]')];
  /** @type {Map<string, Element[]>} */
  const byRef = new Map();
  for (const a of links) {
    const ref = decodeURIComponent((a.getAttribute("href") ?? "").slice(4));
    if (a.textContent === ref && !byRef.has(ref) && byRef.size < MAX_LINKS) byRef.set(ref, []);
    if (a.textContent === ref) byRef.get(ref)?.push(a);
  }
  await Promise.all([...byRef].map(async ([ref, anchors]) => {
    try {
      const found = await api("entity_read", { ref, outline: true });
      if (mine !== navigation) return;
      for (const a of anchors) { a.textContent = found.title || ref; /** @type {HTMLElement} */ (a).dataset.tip = ref; }
    } catch (error) {
      if (mine !== navigation || !messageOf(error).startsWith("not_found")) return;
      for (const a of anchors) { a.classList.add("broken"); /** @type {HTMLElement} */ (a).dataset.tip = `${ref}\nThere is no such entity`; }
    }
  }));
}

/** @param {string} ref */
async function showEntity(ref) {
  const mine = navigation;
  const entity = await api("entity_read", { ref, section: "*" }); // the whole body: the page is where it is read
  document.title = `${entity.title || ref} · A2K`;
  const [type = "", ...rest] = ref.split("/");
  const crumbs = el("div", { class: "crumbs" });
  (entity.ancestors || []).forEach((/** @type {{ ref: string, title: string }} */ a) => { crumbs.append(entityLink(a.ref, a.title), " / "); });
  const head = el("header", { class: "entity-head" }, crumbs, el("h1", {}, entity.title || ref), el("div", { class: "kind" }, kindChip(type), el("code", {}, rest.join("/")), ...(entity.handle ? [el("span", {}, entity.handle)] : [])));
  const mainCol = el("div", { class: "min-w-0" }, head);
  if (entity.truncated) mainCol.append(el("p", { class: "empty" }, "This body is shown in part; the server cut it. Read the rest through an agent or the file."));
  if (entity.body) {
    const body = el("div", { class: "body" }, toDom(entity.body));
    mainCol.append(body);
    resolveLinks(body, mine);
  }
  else mainCol.append(el("p", { class: "empty" }, "No body."));
  const rail = el("aside", { class: "rail" });
  const article = el("article", { class: "entity" }, mainCol, rail);
  paint(mine, article);
  fillPanels(rail, entity, article);
}

/** @param {[string | null, string | null, string | null][]} entries */
function rows(entries) {
  if (!entries.length) return el("p", { class: "empty" }, "None.");
  const list = el("ul", { class: "rows" });
  for (const [ref, title, edge] of entries) {
    const li = el("li", {}, ref ? entityLink(ref, title ?? undefined) : (title || "(waiting for its target)"));
    if (edge) li.append(el("span", { class: "chip" }, edge));
    list.append(li);
  }
  return list;
}

/** @param {string} text */
async function showSearch(text) {
  const mine = navigation;
  const result = await api("search_search", { query: text, limit: 25 });
  const items = result.items || [];
  const page = el("section", {}, el("h2", {}, `Search: ${text}`));
  if (!items.length) page.append(el("p", { class: "empty" }, "Nothing found."));
  const list = el("ul", { class: "rows" });
  for (const hit of items) {
    list.append(el("li", {}, entityLink(hit.ref, hit.title), el("span", { class: "chip" }, hit.type), el("div", { class: "snippet" }, renderSnippet(hit.snippet || ""))));
  }
  page.append(list);
  paint(mine, page);
}

// The nav's count of what waits in triage: open action items. A missing count hides the badge.
/** @param {number} total */
function setTriageCount(total) {
  const badge = document.getElementById("triage-count");
  if (!badge) return;
  badge.textContent = total ? String(total) : "";
  badge.hidden = !total;
  const review = document.getElementById("review-link");
  if (review) {
    review.textContent = total ? `${total} to review` : "";
    review.hidden = !total;
  }
}
// Every queue the ontology declares, one question each.
/** @param {Record<string, any>} [args] */
async function askQueues(args = {}) {
  // An empty-test queue is filtered here, so its page must hold the items: a count-only call keeps its limit.
  return Promise.all(queues(model).map(async (q) => ({ def: q.def, page: await api("graph_query", { ...q.query, ...(q.def.ui.queue.empty ? {} : args) }) })));
}
async function refreshTriageCount() {
  try { setTriageCount((await askQueues({ limit: 0 })).reduce((sum, { def, page }) => sum + waiting(def, page), 0)); } catch { setTriageCount(0); }
}

// Put text on the clipboard; the button says it did.
/** @param {string} text */
function copyButton(text) {
  const button = el("button", { class: "btn btn-sm", type: "button", title: "Copy a request to hand to your agent" }, "Copy for agent");
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const area = el("textarea", { class: "sr-only" }); area.value = text; document.body.append(area); area.select(); document.execCommand("copy"); area.remove();
    }
    button.textContent = "Copied";
    setTimeout(() => { button.textContent = "Copy for agent"; }, 1600);
  });
  return button;
}

/** @param {any} value @param {string} label @param {string} [tone] */
const tile = (value, label, tone) => el("div", { class: `tile${tone ? ` tile-${tone}` : ""}` }, el("div", { class: "tile-n" }, String(value ?? "–")), el("div", { class: "tile-l" }, label));

// Titles of where the waiting items came from (a call, a note...), by the kind each origin ref names.
/** @param {{ page: import("./types").Page }[]} sources */
async function originTitles(sources) {
  const kinds = new Set(sources.flatMap(({ page }) => (page.items || []).map((i) => i.derived_from).filter(/** @returns {r is string} */ (r) => Boolean(r)).map((r) => r.split("/")[0])));
  /** @type {Record<string, string>} */
  const titles = {};
  for (const kind of kinds) for (const row of (await api("graph_query", { type: kind, limit: 200 })).items || []) titles[row.ref] = row.title;
  return titles;
}

// One waiting item: its words, where it came from, the facts under it and a button to hand it to an agent.
/** @param {import("./types").TriageCard & { copy: string }} c */
function card(c) {
  const head = el("div", { class: "row-main" }, c.to ? entityLink(c.to, c.title) : el("span", {}, c.title), copyButton(c.copy));
  const from = c.origin ? el("div", { class: "facts" }, el("span", { class: "fact" }, "from ", entityLink(c.origin.ref, c.origin.title))) : "";
  return el("li", { class: `card${c.tone === "late" ? " ring-red-400 dark:ring-red-500" : ""}` }, head, from, factsEl(c.facts));
}

// Triage: everything the ontology says waits for the owner, in lanes by how long it has waited, oldest lane first.
// View only (ADR 0078): to file or dismiss an item the owner hands the copied request to an agent.
async function showTriage() {
  const mine = navigation;
  const sources = await askQueues();
  const q = queue(sources, await originTitles(sources), nowIso());
  setTriageCount(q.total);
  const root = el("section", {}, el("h2", {}, "Triage", el("span", { class: "count" }, String(q.total))));
  if (!q.counts.total) {
    root.append(el("p", { class: "empty" }, "Nothing waits."));
    paint(mine, root);
    return;
  }
  root.append(el("div", { class: "tiles" }, tile(q.counts.overdue, "overdue", q.counts.overdue ? "late" : ""), tile(q.counts.mine, "mine"), tile(q.counts.others, "waiting on others"), tile(q.oldest, "longest wait")));
  for (const lane of q.lanes) {
    const list = el("ul", { class: "m-0 list-none p-0" });
    for (const c of lane.cards) list.append(card(c));
    root.append(el("h3", { class: "sect" }, lane.title, el("span", { class: "count" }, String(lane.cards.length))), list);
  }
  if (q.total > q.counts.total) root.append(el("p", { class: "empty" }, `Showing the ${q.counts.total} oldest of ${q.total}.`));
  paint(mine, root);
}

// The history of a queue kind (the ontology's `ui.queue` hint) by day of where its items came from, newest first.
// A filter picks one of the status field's classes (default all). View only: filing an item happens elsewhere (ADR 0075).
/** @param {string} kind @param {string} [filter] */
async function showQueueKind(kind, filter) {
  const mine = navigation;
  const entry = queues(model).find((q) => q.kind === kind);
  if (!entry) throw new Error(`${kind} has no queue`);
  const def = entry.def;
  const hint = def.ui.queue;
  const classes = Object.keys((hint.status && def.fields.find((f) => f.name === hint.status)?.classes) || {});
  const pick = filter !== undefined && classes.includes(filter) ? filter : "all";
  const { where, ...base } = entry.query;
  const found = await api("graph_query", { ...base, ...(pick === "all" ? {} : { where: { [/** @type {string} */ (hint.status)]: `@${pick}` } }), order: "-when" });
  const items = found.items || [];
  const titles = await originTitles([{ page: found }]);
  const row = rowOf(rowSpec(def));
  /** @type {Map<string, Map<string | undefined, any[]>>} */
  const days = new Map();
  for (const item of items) {
    const day = (item.when || "").slice(0, 10) || "undated";
    const byOrigin = days.get(day) ?? new Map();
    days.set(day, byOrigin);
    const group = byOrigin.get(item.derived_from) ?? [];
    byOrigin.set(item.derived_from, group);
    group.push(item);
  }
  const tabs = el("div", { class: "tabs" });
  for (const name of ["all", ...classes]) tabs.append(el("a", { href: `#/queue/${kind}/${name}`, class: name === pick ? "here" : "" }, name));
  const page = el("section", {}, el("h2", {}, `${pluralOf(labelOf(kind))} (${found.total ?? items.length})`), tabs);
  if (!items.length) page.append(el("p", { class: "empty" }, "Nothing here."));
  for (const [day, byOrigin] of days) {
    page.append(el("h3", { class: "day", title: day }, day === "undated" ? day : ago(day, nowIso())));
    for (const [origin, group] of byOrigin) {
      const list = el("ul", { class: "rows" });
      for (const item of group) {
        const r = row(item, nowIso(), { ref: null });
        list.append(el("li", { class: r.tone === "done" ? "done" : "" }, el("div", { class: "row-main" }, el("span", {}, r.title)), ...(r.facts.length ? [factsEl(r.facts)] : [])));
      }
      page.append(el("div", { class: "call" }, el("h3", {}, origin ? entityLink(origin, titles[origin]) : "No origin"), list));
    }
  }
  paint(mine, page);
}

// The calendar: a month of days with what happened on each, by every kind's own time (the ontology's `time`).
// `#/calendar` is this month, `#/calendar/2026-10` a month, `#/calendar/2026-10-06` a month with that day open.
/** @param {string} arg */
async function showCalendar(arg) {
  const mine = navigation;
  const today = nowIso().slice(0, 10);
  const picked = /^\d{4}-\d{2}-\d{2}$/.test(arg) ? arg : /^\d{4}-\d{2}$/.test(arg) ? null : today;
  const month = (picked || arg || today).slice(0, 7);
  const asked = calendarQueries(model, month);
  const [answers, recent] = await Promise.all([
    Promise.all(asked.map(async (q) => ({ def: /** @type {import("./types").Kind} */ (model.get(q.kind)), field: q.field, page: await api("graph_query", q.query) }))),
    api("graph_recent", { limit: 200 }),
  ]);
  const cal = calendar(answers, recent.items || [], month, today, nowIso());
  const head = el("div", { class: "cal-head" }, el("a", { href: `#/calendar/${cal.prev}` }, "‹"), el("h2", {}, cal.title), el("a", { href: `#/calendar/${cal.next}` }, "›"), el("a", { class: "cal-today", href: "#/calendar" }, "Today"));
  const grid = el("div", { class: "cal" });
  for (const name of ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]) grid.append(el("div", { class: "cal-dow" }, name));
  for (const week of cal.weeks) {
    for (const d of week) {
      const cell = el("a", { class: `cal-day${d.inMonth ? "" : " out"}${d.today ? " today" : ""}${d.date === picked ? " picked" : ""}`, href: `#/calendar/${d.date}` }, el("span", { class: "cal-n" }, String(Number(d.date.slice(8)))));
      for (const k of d.kinds) {
        const look = kindLook(k.kind);
        cell.append(el("span", { class: "chip tone-slate", title: `${labelOf(k.kind)}: ${k.count}` }, `${look.icon} ${k.count}`));
      }
      const total = d.kinds.reduce((sum, k) => sum + k.count, 0);
      cell.dataset.tip = total ? [d.date, ...d.kinds.map((k) => `${labelOf(k.kind)}: ${k.count}`), "click to list them"].join("\n") : `${d.date}\nNothing happened`;
      grid.append(cell);
    }
  }
  const page = el("section", {}, head, grid);
  if (picked) {
    const day = cal.days[picked] || { groups: [], changes: [] };
    page.append(el("h3", { class: "day", title: picked }, `${ago(picked, nowIso())} (${picked})`));
    if (!day.groups.length && !day.changes.length) page.append(el("p", { class: "empty" }, "Nothing on this day."));
    for (const g of day.groups) {
      const list = el("ul", { class: "rows" });
      for (const r of g.rows) list.append(el("li", {}, el("div", { class: "row-main" }, r.to === null ? el("span", {}, r.title) : entityLink(r.to || r.ref, r.title), ...(r.chip ? [el("span", { class: `chip ${r.tone || r.chip}` }, r.chip)] : [])), ...(r.facts.length ? [factsEl(r.facts)] : [])));
      page.append(el("div", { class: "call" }, el("h3", {}, kindChip(g.kind, pluralOf(labelOf(g.kind)))), list));
    }
    if (day.changes.length) {
      const list = el("ul", { class: "rows" });
      for (const c of day.changes) list.append(el("li", {}, el("div", { class: "row-main" }, entityLink(c.ref, c.title), kindChip(c.kind), el("span", { class: "fact" }, c.change === "new" ? "new" : "changed"))));
      page.append(el("div", { class: "call" }, el("h3", {}, "Created or changed"), list));
    }
  }
  paint(mine, page);
}

// What changed lately, newest first across kinds; each row says whether the entity is new or was changed.
async function showRecent() {
  const mine = navigation;
  const rows_ = (await api("graph_recent", { limit: 50 })).items || [];
  const page = el("section", {}, el("h2", {}, "Recent"));
  if (!rows_.length) page.append(el("p", { class: "empty" }, "Nothing yet."));
  const list = el("ul", { class: "rows" });
  for (const row of rows_) {
    const when = (row.change === "new" ? row.created : row.updated) || "";
    list.append(el("li", {}, el("div", { class: "row-main" }, entityLink(row.ref, row.title), kindChip(row.type)), el("div", { class: "facts" }, el("span", { class: "fact" }, row.change === "new" ? "new " : "changed ", when ? timeEl(when) : ""))));
  }
  page.append(list);
  paint(mine, page);
}

// Problems: four groups, each from its reads. A group is "ok" with nothing listed, or says what is wrong; a read
// that fails is that group's problem, not the page's.
// A read that fails says which one, and keeps only the first line of the server's message (its trace id is for the log).
/**
 * @template T
 * @param {() => Promise<T>} call
 * @param {string} [name]
 * @returns {Promise<{ value: T, error?: undefined } | { error: string, value?: undefined }>}
 */
async function settled(call, name = "") {
  try { return { value: await call() }; } catch (error) { return { error: `${name ? `${name}: ` : ""}${firstLine(error)}` }; }
}

/** @param {string} title @param {{ error?: string, problems?: string[] }[]} parts @param {[string, any][]} facts */
function group(title, parts, facts) {
  const problems = parts.flatMap((p) => (p.error ? [`could not read: ${p.error}`] : p.problems || []));
  const box = el("div", { class: "group" });
  box.append(el("h3", {}, title, " ", el("span", { class: problems.length ? "bad" : "ok" }, problems.length ? `${problems.length} to look at` : "ok")));
  if (problems.length) box.append(el("ul", {}, ...problems.map((p) => el("li", {}, p))));
  const dl = el("dl");
  for (const [k, v] of facts.filter(([, v]) => v !== undefined && v !== null)) dl.append(el("dt", {}, k), el("dd", {}, String(v)));
  if (dl.children.length) box.append(dl);
  return box;
}

const asProblems = (/** @type {any} */ r, /** @type {(value: any) => string[]} */ fn) => (r.error ? r : { problems: fn(r.value) });

async function showProblems() {
  const mine = navigation;
  const slot = (/** @type {string} */ title) => el("div", { class: "group" }, el("h3", {}, title, " ", el("span", { class: "empty" }, "checking…")));
  /** @type {Record<string, HTMLElement>} */
  const slots = { vault: slot("Vault health"), pipeline: slot("Pipeline state"), server: slot("Server state") };
  const quality = el("div", { class: "group" });
  paint(mine, el("section", {}, el("h2", {}, "Problems"), ...[slots.vault, slots.pipeline, quality, slots.server].filter((n) => n !== undefined)));
  const fill = (/** @type {string} */ key, /** @type {Node} */ box) => { if (mine === navigation) slots[key]?.replaceWith(box); };
  const healthz = settled(async () => (await fetch("/healthz")).json(), "healthz");

  // The two reads that walk the whole vault (validate, doctor) wait for the owner: on a large vault they take minutes.
  const dataChecks = () => {
    const button = el("button", { class: "btn btn-sm", type: "button" }, "Run the data checks");
    quality.replaceChildren(el("h3", {}, "Data quality"), el("p", { class: "empty" }, "These read the whole vault and can take a while."), button);
    button.addEventListener("click", async () => {
      button.disabled = true;
      button.textContent = "Checking…";
      const [valid, doctor] = await Promise.all([settled(() => api("graph_validate_vault"), "graph_validate_vault"), settled(() => api("graph_doctor"), "graph_doctor")]);
      const findings = /** @type {{ severity: string, type: string, reason: string }[]} */ (doctor.value?.schema_findings || []);
      if (mine !== navigation) return;
      quality.replaceWith(group("Data quality", [
        asProblems(valid, validateProblems),
        asProblems(doctor, () => doctorProblems(findings)),
      ], [["notes (info)", infoCount(findings)]]));
    });
  };
  dataChecks();

  (async () => {
    const [health, hist] = await Promise.all([settled(() => api("admin_health"), "admin_health"), settled(() => api("admin_history_status"), "admin_history_status")]);
    const h = health.value || {};
    const history = hist.value?.history || h.history || {};
    fill("vault", group("Vault health", [
      asProblems(health, healthProblems),
      asProblems(hist, historyProblems),
    ], [["history", history.state], ["unpushed", history.unpushed], ["kinds registered", h.types_registered]]));
  })();

  (async () => {
    const [pending, jobs, z] = await Promise.all([settled(() => api("graph_pending"), "graph_pending"), settled(() => api("admin_list_jobs"), "admin_list_jobs"), healthz]);
    /** @type {{ name: string, schedule?: string }[]} */
    const jobItems = jobs.value?.items || [];
    const statuses = jobs.value ? await Promise.all(jobItems.map((j) => settled(() => api("admin_job_status", { name: j.name }), "admin_job_status"))) : [];
    const cov = z.value?.search?.coverage || {};
    fill("pipeline", group("Pipeline state", [
      asProblems(pending, pendingProblems),
      asProblems(z, embedProblems),
      ...statuses.map((st, i) => asProblems(st, (v) => jobProblems(jobItems[i]?.name, v))),
    ], [
      ["embedded", cov.total === undefined ? undefined : `${cov.embedded} / ${cov.total} (${cov.percent}%)`],
      ["jobs", jobItems.map((j, i) => `${j.name}${j.schedule ? ` every ${j.schedule}` : ""}: ${statuses[i]?.value?.found ? statuses[i]?.value?.status : "never ran"}`).join("; ")],
    ]));
  })();

  (async () => {
    const [info, z] = await Promise.all([settled(() => api("admin_instance_info"), "admin_instance_info"), healthz]);
    const zv = z.value || {};
    fill("server", group("Server state", [
      asProblems(z, serverProblems),
      info.error ? info : { problems: [] },
    ], [["version", zv.version], ["stage", zv.stage], ["search", zv.search?.state], ["rerank", zv.rerank?.state], ["instance", info.value?.instance], ["entities", info.value?.node_count]]));
  })();
}

// A kind's board (its `ui.options.board` hint names the enum field): columns by that field's values, in the order the
// ontology lists them, cards by the kind's summary. No card moves.
/** @param {string} kind */
async function showBoard(kind) {
  const mine = navigation;
  const def = model.get(kind);
  const field = def?.fields.find((f) => f.name === def.ui?.options?.board);
  if (!def || !field) throw new Error(`${kind} has no board`);
  const spec = rowSpec(def);
  const found = await api("graph_query", { type: kind, fields: [...new Set([...fieldsOf(spec), field.name])], limit: 200 });
  const items = found.items || [];
  const row = rowOf(spec);
  const board = el("div", { class: "board" });
  (field.enum || []).forEach((value) => {
    const column = el("div", { class: "column" }, el("h3", {}, value));
    for (const item of items.filter((/** @type {import("./types").Item} */ i) => (i.fields?.[field.name] ?? field.enum?.[0]) === value)) {
      const r = row(item, nowIso(), { ref: null });
      column.append(el("div", { class: "card" }, entityLink(r.to || r.ref, r.title), el("div", { class: "facts" }, ...r.facts.map(factEl))));
    }
    board.append(column);
  });
  paint(mine, el("section", {}, el("h2", {}, `${labelOf(kind)} board (${found.total ?? items.length})`), board));
}

// The views the ontology's hints offer, as nav links: a board per kind that names one, a history per queue kind.
function buildViewLinks() {
  const after = document.getElementById("menu")?.querySelector('a[href="#/triage"]');
  if (!after) return;
  /** @type {[string, string][]} */
  const links = [];
  for (const def of model.values()) {
    if (def.ui?.options?.board) links.push([`#/board/${def.name}`, `${labelOf(def.name)} board`]);
    if (def.ui?.queue) links.push([`#/queue/${def.name}`, pluralOf(labelOf(def.name))]);
  }
  after.after(...links.map(([href, text]) => el("a", { class: "nav-link", href }, text)));
}

// SVG needs its own namespace; the rest of the page is built with `el`.
/** @param {string} tag @param {Record<string, string | number>} [attrs] @param {...(Node | string)} kids @returns {SVGElement} */
function svg(tag, attrs = {}, ...kids) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  for (const kid of kids) node.append(kid);
  return node;
}

// A year of activity: a week per column, Monday at the top, a day darker the more happened on it.
/** @param {Record<string, Record<string, number>>} days @param {string} today */
function heatmap(days, today) {
  const { weeks, total } = heat(days, today);
  const cell = 11;
  const gap = 3;
  const box = svg("svg", { class: "heat", viewBox: `0 0 ${weeks.length * (cell + gap)} ${7 * (cell + gap)}`, role: "img", "aria-label": `${total} things happened in the last year` });
  for (const [w, week] of weeks.entries()) {
    for (const [d, day] of week.entries()) {
      if (day.future) continue;
      box.append(svg("rect", { class: `heat-${day.level}`, x: w * (cell + gap), y: d * (cell + gap), width: cell, height: cell, rx: 2 }, svg("title", {}, `${day.date}: ${day.count}`)));
    }
  }
  return el("div", { class: "heat-wrap" }, box, el("p", { class: "empty" }, `${total} in the last year`));
}

// Growth: the running total of entities by month.
/** @param {Record<string, Record<string, number>>} months */
function growthChart(months) {
  const series = growth(months);
  if (series.length < 2) return el("p", { class: "empty" }, "Not enough dated history yet.");
  const width = 640;
  const height = 120;
  const { points, max } = line(series.map((m) => m.total), width, height);
  const path = points.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const box = svg("svg", { class: "growth", viewBox: `0 0 ${width} ${height}`, preserveAspectRatio: "none", role: "img", "aria-label": `${max} entities dated by month` });
  box.append(svg("polygon", { class: "growth-area", points: `0,${height} ${path} ${width},${height}` }), svg("polyline", { class: "growth-line", points: path, fill: "none" }));
  return el("div", { class: "growth-wrap" }, box, el("p", { class: "empty" }, `${series[0]?.month} to ${series[series.length - 1]?.month}: ${max} dated`));
}

// Home: what the vault holds, a year of activity, how it grew, what waits, what changed, and whether anything is wrong.
// The sections fill as their reads finish, so one slow read never holds the page.
function showHome() {
  const mine = navigation;
  const slot = (/** @type {string} */ title) => el("div", { class: "home-block" }, el("h3", { class: "sect" }, title), el("p", { class: "empty" }, "Loading…"));
  /** @type {Record<string, HTMLElement>} */
  const blocks = { kinds: slot("What the vault holds"), heat: slot("The last year"), growth: slot("Growth"), triage: slot("Waiting for you"), recent: slot("Recent"), problems: slot("Problems") };
  paint(mine, el("section", {}, el("h2", {}, "Home"), ...[blocks.kinds, blocks.heat, blocks.growth].filter((n) => n !== undefined), el("div", { class: "home-grid" }, ...[blocks.triage, blocks.recent].filter((n) => n !== undefined)), ...[blocks.problems].filter((n) => n !== undefined)));
  const fill = (/** @type {string} */ key, /** @type {(Node | string)[]} */ ...nodes) => { if (mine === navigation) blocks[key]?.replaceChildren(el("h3", { class: "sect" }, blocks[key]?.querySelector("h3")?.textContent ?? ""), ...nodes); };
  const failed = (/** @type {string} */ key) => (/** @type {unknown} */ error) => fill(key, el("p", { class: "error" }, firstLine(error)));

  api("graph_activity").then((a) => {
    const grid = el("div", { class: "tiles" });
    for (const { kind, count } of kindTiles(a.kinds)) {
      const look = kindLook(kind);
      grid.append(el("a", { class: "tile", href: `#/kind/${kind}` }, el("div", { class: "tile-n" }, String(count)), el("div", { class: "tile-l" }, `${look.icon} ${labelOf(kind)}`)));
    }
    fill("kinds", grid, el("p", { class: "empty" }, "Entities with a file of their own; the items inside them (speakers, list entries) are not counted."));
    fill("heat", heatmap(a.days, nowIso().slice(0, 10)));
    fill("growth", growthChart(a.months));
  }).catch((error) => { for (const key of ["kinds", "heat", "growth"]) failed(key)(error); });

  askQueues({ limit: 5 }).then(async (sources) => {
    const q = queue(sources, await originTitles(sources), nowIso());
    setTriageCount(q.total);
    const list = el("ul", { class: "m-0 list-none p-0" });
    for (const c of q.lanes.flatMap((lane) => lane.cards).slice(0, 5)) list.append(card(c));
    fill("triage", q.counts.total ? el("div", { class: "tiles" }, tile(q.counts.overdue, "overdue", q.counts.overdue ? "late" : ""), tile(q.total, "waiting")) : el("p", { class: "empty" }, "Nothing waits."), list, el("p", {}, el("a", { href: "#/triage" }, "All of triage")));
  }).catch(failed("triage"));

  api("graph_recent", { limit: 8 }).then((r) => {
    const list = el("ul", { class: "rows" });
    for (const row of r.items || []) list.append(el("li", {}, el("div", { class: "row-main" }, entityLink(row.ref, row.title), kindChip(row.type)), el("div", { class: "facts" }, el("span", { class: "fact" }, row.change === "new" ? "new " : "changed ", timeEl((row.change === "new" ? row.created : row.updated) || nowIso())))));
    fill("recent", list, el("p", {}, el("a", { href: "#/recent" }, "All recent")));
  }).catch(failed("recent"));

  Promise.all([settled(async () => (await fetch("/healthz")).json(), "healthz"), settled(() => api("admin_health"), "admin_health")]).then(([z, health]) => {
    const trouble = homeTrouble(z, health);
    fill("problems", el("p", { class: trouble.length ? "bad" : "ok" }, trouble.length ? `${trouble.length} to look at` : "All quiet"), ...(trouble.length ? [el("ul", {}, ...trouble.map((t) => el("li", {}, t)))] : []), el("p", {}, el("a", { href: "#/problems" }, "Problems page")));
  });
}

// One page of the catalog (the same `intro` an agent reads), following its cursor to the end.
/** @param {Record<string, any>} args @returns {Promise<any[]>} */
async function catalog(args) {
  const items = [];
  let cursor;
  do {
    /** @type {{ items?: any[], next_cursor?: string }} */
    const page = (await api("meta_intro", { ...args, ...(cursor ? { cursor } : {}) })).catalog || {};
    items.push(...(page.items || []));
    cursor = page.next_cursor;
  } while (cursor);
  return items;
}

// A folder that fills when first opened.
/** @param {string} label @param {(folder: HTMLDetailsElement) => Promise<void>} fill @param {string} [kind] */
function folderOf(label, fill, kind) {
  const title = kind ? el("span", { class: "kind-row" }, el("span", { class: "ico" }, kindLook(kind).icon), labelOf(label)) : labelOf(label);
  const folder = el("details", {}, el("summary", {}, title));
  folder.addEventListener("toggle", async () => {
    if (!folder.open || folder.dataset.filled) return;
    folder.dataset.filled = "1";
    try { await fill(folder); } catch (error) { folder.append(el("p", { class: "error" }, messageOf(error))); }
    markHere();
  });
  return folder;
}

// The sidebar: the views, then the catalog as plugin > group > kind, and a kind opens onto its entities.
async function buildSidebar() {
  const box = /** @type {HTMLElement} */ (document.getElementById("kinds"));
  try {
    for (const plugin of await catalog({})) {
      box.append(folderOf(plugin.name, async (folder) => {
        for (const group of await catalog(plugin.next.args)) {
          folder.append(folderOf(group.name, async (inner) => {
            for (const kind of await catalog(group.next.args)) inner.append(folderOf(kind.name, (leaf) => fillKind(leaf, kind.name), kind.name));
          }));
        }
      }));
    }
  } catch (error) {
    box.append(el("p", { class: "error" }, messageOf(error)));
  }
  markHere();
}

/** @param {HTMLElement} folder @param {string} type */
async function fillKind(folder, type) {
  const items = (await api("graph_query", { type, limit: 200 })).items || [];
  if (!items.length) { folder.append(el("p", { class: "empty" }, "Empty.")); return; }
  const list = el("ul");
  for (const item of items) list.append(treeRow(item.ref, item.title, model.get(type)?.shape === "container"));
  folder.append(list);
}

// Highlight where the page is: the entity or view link that matches the address.
function markHere() {
  const here = location.hash || "#/";
  for (const link of document.querySelectorAll("#sidebar a")) {
    const on = link.getAttribute("href") === here;
    link.classList.toggle("here", on);
    if (on && link.closest("#menu")) requestAnimationFrame(() => link.scrollIntoView({ block: "nearest", inline: "center" }));
    if (on) for (let d = link.closest("details"); d; d = d.parentElement?.closest("details") ?? null) d.open = true;
  }
}

// One entity in the sidebar tree: a link, and a twisty that lists what it contains (loaded when first opened).
/** @param {string} ref @param {string} title @param {boolean} canHold */
function treeRow(ref, title, canHold) {
  if (!canHold) return el("li", {}, el("span", { class: "twisty" }), entityLink(ref, title));
  const twisty = el("button", { class: "twisty", type: "button", "aria-label": "Show what it contains", "aria-expanded": "false" }, "");
  const row = el("li", {}, twisty, entityLink(ref, title));
  /** @type {HTMLElement | null} */
  let children = null;
  twisty.addEventListener("click", async () => {
    if (children) {
      children.hidden = !children.hidden;
    } else {
      const [type, ...rest] = ref.split("/");
      children = el("ul");
      row.append(children);
      try {
        const found = (await api("graph_contains", { type, id: rest.join("/"), transitive: false })).items || [];
        if (!found.length) children.append(el("li", { class: "empty" }, "Nothing inside."));
        for (const child of found) children.append(treeRow(refOfUri(child.source_uri), child.title, model.get(child.type)?.shape === "container"));
      } catch (error) {
        children.append(el("li", { class: "error" }, messageOf(error)));
      }
      markHere();
    }
    twisty.setAttribute("aria-expanded", String(!children.hidden));
  });
  return row;
}

/** @param {string} type */
async function showKind(type) {
  const mine = navigation;
  const result = await api("graph_query", { type, limit: 200 });
  const items = result.items || [];
  const page = el("section", {}, el("h2", {}, labelOf(type), el("span", { class: "count" }, String(result.total ?? items.length))));
  page.append(rows(items.map((/** @type {import("./types").Item} */ i) => [i.ref, i.title, null])));
  paint(mine, page);
}

// The whole-vault graph, only ever filtered: the most linked entities of the kinds and days chosen, never all of them. The
// kinds come from the vault's own count (nothing is named here); a click opens the entity. The cast is chosen once, from the
// vault as it is now, and the slider only reveals it in time: Play grows the graph a month a step, every node keeping its
// place, and Record saves the replay as a video.
async function showGraph() {
  const mine = navigation;
  paint(mine, el("section", {}, el("h2", {}, "Graph"), el("p", { class: "empty" }, "Loading…")));
  const { kinds } = await api("graph_activity");
  if (mine !== navigation) return;
  const picked = new Set();
  const hiddenEdges = new Set();
  /** @type {import("./types").Graph | undefined} */
  let whole; // the cast, as drawn today
  /** @type {import("./types").Graph} */
  let base; // the cast without the hidden edge types
  /** @type {Record<string, string>} */
  let dates = {};
  /** @type {(string | null)[]} */
  let frames = []; // the months to step through, then null for today
  let step = 0;
  /** @type {ReturnType<typeof liveGraph>} */
  let live; // made once the page is on screen; every handler below runs after that
  let timer = 0;
  /** @type {MediaRecorder | null} */
  let recorder = null;
  let leaving = false;
  /** @type {[string, HTMLInputElement][]} */
  const boxes = [];
  const kindBoxes = kindTiles(kinds).map(({ kind }) => {
    const box = el("input", { type: "checkbox" });
    box.addEventListener("change", () => { if (box.checked) picked.add(kind); else picked.delete(kind); });
    boxes.push([kind, box]);
    return el("label", { class: "graph-filter" }, box, ` ${labelOf(kind)}`);
  });
  const tick = (/** @type {boolean} */ on) => () => {
    for (const [kind, box] of boxes) { box.checked = on; if (on) picked.add(kind); else picked.delete(kind); }
  };
  const all = el("button", { class: "btn btn-sm", type: "button", title: "Tick every kind" }, "All");
  const none = el("button", { class: "btn btn-sm", type: "button", title: "Untick every kind: none ticked draws them all" }, "None");
  all.addEventListener("click", tick(true));
  none.addEventListener("click", tick(false));
  const since = el("input", { type: "date", "aria-label": "From" });
  const until = el("input", { type: "date", "aria-label": "To" });
  const degree = el("select", { "aria-label": "At least this many links" }, ...[1, 2, 3, 5, 10, 20].map((n) => new Option(`${n}+ links`, String(n), n === 1, n === 1)));
  const size = el("select", { "aria-label": "How many entities at most" }, ...[40, 60, 150, 300].map((n) => new Option(`top ${n}`, String(n), n === 150, n === 150)));
  const draw = el("button", { class: "btn btn-sm", type: "button" }, "Draw");
  const note = el("p", { class: "empty" }, "Pick kinds and days, or just draw the most linked. Fewer entities read better.");
  const key = el("div", { class: "graph-controls" });
  const canvas = el("canvas", { class: "graph-canvas", "aria-label": "The most linked entities of the vault" });
  const slider = el("input", { type: "range", min: "0", max: "0", value: "0", "aria-label": "Month shown", disabled: "" });
  const when = el("span", { class: "fact" }, "now");
  const play = el("button", { class: "btn btn-sm", type: "button" }, "Play");
  const speed = el("select", { "aria-label": "Playback speed" }, .../** @type {[string, number][]} */ ([["0.5×", 0.5], ["1×", 1], ["2×", 2], ["4×", 4]]).map(([label, v]) => new Option(label, String(v), v === 1, v === 1)));
  const snap = el("button", { class: "btn btn-sm", type: "button", title: "Save the picture as it is now" }, "PNG");
  const record = el("button", { class: "btn btn-sm", type: "button", title: "Play from the start and save the replay as a video" }, "Record");
  if (typeof MediaRecorder === "undefined") record.disabled = true;

  const save = (/** @type {Blob} */ blob, /** @type {string} */ name) => {
    const link = el("a", { href: URL.createObjectURL(blob), download: name });
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 4000);
  };
  const show = () => {
    const g = graphAsOf(base, dates, frames[step] ?? null);
    live.show(g, { groupsOf: base });
    live.caption(monthName(frames[step] ?? null), `${g.nodes.length} entities · ${g.edges.length} links`);
    when.textContent = frames[step] ?? "now";
  };
  const stepTo = (/** @type {number} */ i) => { step = Math.max(0, Math.min(frames.length - 1, i)); slider.value = String(step); show(); };
  const pause = () => { clearTimeout(timer); timer = 0; play.textContent = "Play"; live.playing(false); };
  const run = () => {
    play.textContent = "Pause";
    live.playing(true);
    if (step >= frames.length - 1) stepTo(0);
    const tick = () => {
      if (step >= frames.length - 1) { pause(); if (recorder) setTimeout(() => recorder?.stop(), 1800); return; }
      stepTo(step + 1);
      timer = setTimeout(tick, 700 / Number(speed.value));
    };
    timer = setTimeout(tick, 700 / Number(speed.value));
  };
  const legend = () => {
    const cast = /** @type {import("./types").Graph} */ (whole);
    const types = [...new Set(cast.edges.map((e) => e.type))].sort();
    key.replaceChildren(...edgeKey(cast).map((chip, i) => {
      chip.classList.toggle("off", hiddenEdges.has(types[i]));
      chip.addEventListener("click", () => {
        if (hiddenEdges.has(types[i])) hiddenEdges.delete(types[i]); else hiddenEdges.add(types[i]);
        base = visible(cast, { kinds: [], edges: [...hiddenEdges] });
        live.prime(base);
        legend();
        show();
      });
      return chip;
    }));
  };
  const load = async () => {
    const walk = await api("graph_overview", { kinds: [...picked], since: since.value || null, until: until.value || null, min_degree: Number(degree.value), limit: Number(size.value) });
    if (mine !== navigation) return;
    const all = graph(walk, null);
    // The most linked entities are linked to ones outside the top: a node with no line to another one drawn only floats.
    const linked = new Set(all.edges.flatMap((e) => [e.from, e.to]));
    whole = { ...all, nodes: all.nodes.filter((n) => linked.has(n.uri)) };
    dates = walk.dates || {};
    frames = [...thin(monthsOf(dates)), null];
    base = visible(whole, { kinds: [], edges: [...hiddenEdges] });
    slider.max = String(frames.length - 1);
    slider.disabled = frames.length < 3;
    live.prime(base);
    step = frames.length - 1;
    slider.value = String(step);
    show();
    legend();
    note.textContent = whole.nodes.length ? `${whole.nodes.length} entities${whole.truncated ? ", the most linked; there are more (narrow the kinds or days)" : ""}.` : "Nothing matches.";
  };
  draw.addEventListener("click", async () => {
    draw.disabled = true;
    pause();
    note.textContent = "Drawing…";
    try {
      await load();
    } catch (error) {
      note.textContent = messageOf(error);
    }
    draw.disabled = false;
  });
  slider.addEventListener("input", () => { pause(); stepTo(Number(slider.value)); });
  play.addEventListener("click", () => { if (timer) pause(); else if (whole && frames.length > 2) run(); });
  snap.addEventListener("click", () => canvas.toBlob((blob) => blob && save(blob, `a2kay-graph-${frames[step] || "now"}.png`)));
  record.addEventListener("click", () => {
    if (recorder) { recorder.stop(); return; }
    if (!whole || frames.length < 3) return;
    /** @type {BlobPart[]} */
    const chunks = [];
    const type = ["video/webm;codecs=vp9", "video/webm"].find((t) => MediaRecorder.isTypeSupported(t));
    recorder = new MediaRecorder(canvas.captureStream(30), type ? { mimeType: type, videoBitsPerSecond: 6000000 } : {});
    recorder.addEventListener("dataavailable", (event) => { if (event.data.size) chunks.push(event.data); });
    recorder.addEventListener("stop", () => {
      pause();
      recorder = null;
      record.textContent = "Record";
      if (!leaving) save(new Blob(chunks, { type: "video/webm" }), "a2kay-evolution.webm");
    });
    record.textContent = "Stop";
    stepTo(0);
    recorder.start();
    setTimeout(run, 900);
  });
  const bar = el("div", { class: "graph-bar" });
  paint(mine, el("section", {}, el("h2", {}, "Graph"),
    el("details", { class: "graph-filters", open: "" }, el("summary", {}, "Filters"), el("div", { class: "graph-controls" }, all, none, ...kindBoxes), el("div", { class: "graph-bar" }, since, " to ", until, degree, size, draw)),
    el("div", { class: "graph-bar" }, play, slider, when, speed, snap, record), note, bar, canvas, key));
  live = liveGraph(canvas, { tone: (k) => kindLook(k).tone, describe: nodeTip, open: (uri) => { location.hash = `#/e/${refOfUri(uri)}`; }, height: Math.min(720, Math.max(440, innerHeight - 320)) });
  bar.append(...viewButtons(live));
  leave = () => { leaving = true; clearTimeout(timer); if (recorder) recorder.stop(); live.dispose(); };
  draw.click(); // draw the most linked at once: a graph page opens on a graph
}

// The map: one dot per kind sized by how much it holds, a line per pair of kinds that reference each other (thicker for more),
// a ring on the kinds where things happen, shaded groups of kinds that link among themselves, and a dashed ring on kinds cut
// off from the rest. The slider shows the vault as it was at the end of a month; Play steps through them. A click on a dot
// shows only that kind's lines, counted. The layout is worked out once from the whole vault, so dots grow in place.
const CLUSTER_FILL = ["#6366f1", "#14b8a6", "#f43f5e", "#f59e0b", "#0ea5e9", "#8b5cf6"];

async function showMap() {
  const mine = navigation;
  paint(mine, el("section", {}, el("h2", {}, "Map"), el("p", { class: "empty" }, "Drawing the kinds…")));
  const [activity, found] = await Promise.all([api("graph_activity"), api("graph_kind_links")]);
  if (mine !== navigation) return;
  const today = nowIso().slice(0, 10);
  const months = timeline(activity.months);
  const biggest = Math.max(1, ...Object.values(activity.kinds || {}));
  const whole = kindMap(activity.kinds, found.links, labelOf);
  /** @type {{ map: import("./types").KindMap, alone: Record<string, number>, happening: Record<string, number>, label: string, month: string | null }} */
  let view = { map: whole, alone: found.alone || {}, happening: recent(activity.days, today, 30), label: "now", month: null };
  /** @type {string | null} */
  let focused = null;
  let asked = 0;

  const canvas = el("canvas", { class: "graph-canvas", height: String(Math.min(760, Math.max(480, innerHeight - 280))), "aria-label": "Map of how the kinds of entity link to one another" });
  const status = el("p", { class: "empty" });
  const side = el("div", { class: "home-grid" });
  const slider = el("input", { type: "range", min: "0", max: String(months.length), value: String(months.length), "aria-label": "Month shown" });
  if (!months.length) slider.disabled = true;
  const when = el("span", { class: "fact" }, "now");
  const play = el("button", { class: "btn btn-sm", type: "button" }, "Play");
  const bar = el("div", { class: "graph-bar" }, play, slider, when);
  paint(mine, el("section", {}, el("h2", {}, "Map", el("span", { class: "count" }, String(whole.nodes.length))), bar, status, canvas, side));
  canvas.width = Math.max(320, canvas.parentElement?.clientWidth || 800);
  const positions = settleMap(whole, { width: canvas.width, height: canvas.height });
  const ctx = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
  const at = (/** @type {string} */ uri) => /** @type {import("./types").Point} */ (positions[uri]); // only called for a kind that has a place
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;

  /** @type {import("./types").KMNode[]} */
  let lastPresent = [];
  /** @type {Map<string, { kind: string, count: number, share: number }>} */
  let lastBusy = new Map();
  const draw = () => {
    const present = view.map.nodes.filter((n) => positions[n.uri] && (n.count > 0 || n.degree > 0 || n.self > 0));
    const map = { nodes: present, edges: view.map.edges.filter((e) => positions[e.from] && positions[e.to]) };
    const shown = focused ? focus(map, focused) : { edges: strongest(map), near: null };
    const near = shown.near && new Set(shown.near);
    const groups = clusters(map);
    const cutOff = present.filter((n) => n.degree === 0 && n.count > 0);
    const busy = new Map(busiest(view.happening).map((b) => [b.kind, b]));
    lastPresent = present;
    lastBusy = busy;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.font = "12px system-ui, sans-serif";
    if (!focused) groups.forEach((g, i) => {
      ctx.globalAlpha = dark ? 0.16 : 0.1;
      ctx.fillStyle = /** @type {string} */ (CLUSTER_FILL[i % CLUSTER_FILL.length]);
      ctx.beginPath(); // one path for the whole group, so where its circles overlap the shade is not doubled
      for (const kind of g.kinds) {
        const n = present.find((p) => p.uri === kind);
        const [x, y] = at(kind);
        const r = (n ? n.radius : 8) + 26;
        ctx.moveTo(x + r, y);
        ctx.arc(x, y, r, 0, 2 * Math.PI);
      }
      ctx.fill();
    });
    ctx.strokeStyle = dark ? "#475569" : "#94a3b8";
    ctx.globalAlpha = focused ? 0.8 : 0.55;
    for (const e of shown.edges) {
      const a = at(e.from);
      const b = at(e.to);
      ctx.lineWidth = e.width;
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
    }
    const named = new Set(labelled({ nodes: present }, positions, present.length, (text) => ctx.measureText(text).width));
    for (const n of present) {
      const [x, y] = at(n.uri);
      const faded = near && !near.has(n.uri);
      ctx.globalAlpha = faded ? 0.15 : 1;
      const hot = busy.get(n.kind);
      if (hot) { ctx.strokeStyle = "#f59e0b"; ctx.lineWidth = 2 + 8 * hot.share; ctx.beginPath(); ctx.arc(x, y, n.radius + 3 + ctx.lineWidth / 2, 0, 2 * Math.PI); ctx.stroke(); }
      ctx.fillStyle = /** @type {string} */ (TONE_FILL[kindLook(n.kind).tone]);
      ctx.beginPath(); ctx.arc(x, y, n.radius, 0, 2 * Math.PI); ctx.fill();
      if (n.degree === 0 && n.count > 0) { ctx.strokeStyle = dark ? "#e2e8f0" : "#1e293b"; ctx.lineWidth = 1.5; ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.arc(x, y, n.radius + 2, 0, 2 * Math.PI); ctx.stroke(); ctx.setLineDash([]); }
      if (named.has(n.uri) || n.uri === focused) { ctx.fillStyle = dark ? "#e2e8f0" : "#1e293b"; ctx.fillText(shortTitle(n.title), x + n.radius + 3, y + 4); }
    }
    ctx.globalAlpha = 1;
    if (focused) {
      const names = present.filter((n) => named.has(n.uri) || n.uri === focused).map((n) => ({ x: at(n.uri)[0] + n.radius + 3, y: at(n.uri)[1] - 9, w: ctx.measureText(shortTitle(n.title)).width + 6, h: 16 }));
      ctx.fillStyle = dark ? "#f8fafc" : "#0f172a";
      ctx.textAlign = "center";
      for (const spot of countSpots(shown.edges, positions, present, names, (text) => ctx.measureText(text).width + 6)) ctx.fillText(String(spot.count), spot.x, spot.y + 4);
      ctx.textAlign = "start";
    }
    const list = (/** @type {string} */ title, /** @type {HTMLElement[]} */ rows, /** @type {string} */ empty) => el("div", { class: "home-block" }, el("h3", { class: "sect" }, title), rows.length ? el("ul", { class: "rows" }, ...rows) : el("p", { class: "empty" }, empty));
    const row = (/** @type {string} */ kind, /** @type {string} */ text) => el("li", {}, el("div", { class: "row-main" }, el("a", { href: `#/kind/${kind}` }, labelOf(kind)), el("span", { class: "count" }, text)));
    const happening = [...busy.values()].slice(0, 6);
    const unlinked = present.filter((n) => (view.alone[n.kind] ?? 0) > 0 && n.count > 0).sort((a, b) => (view.alone[b.kind] ?? 0) / b.count - (view.alone[a.kind] ?? 0) / a.count).slice(0, 6);
    side.replaceChildren(
      list(view.month ? `New in ${view.month}` : "New in the last 30 days", happening.map((b) => row(b.kind, `${b.count} · ${Math.round(b.share * 100)}%`)), "Nothing."),
      list("Kinds that link in groups", groups.map((g) => el("li", {}, el("div", { class: "row-main" }, g.kinds.map(labelOf).join(", "), el("span", { class: "count" }, String(g.count))))), "No groups."),
      list("Entities with no link at all", [...cutOff.map((n) => row(n.kind, "no links to other kinds")), ...unlinked.map((n) => row(n.kind, `${view.alone[n.kind]} of ${n.count}`))], "Everything is linked."),
    );
    status.replaceChildren(...(focused
      ? [`${labelOf(focused)}: ${shown.edges.length} linked kinds. `, el("a", { href: `#/kind/${focused}` }, `Open ${labelOf(focused)}`), " · click it again or empty space to go back."]
      : [`The vault ${view.label}. Size is how much a kind holds; the strongest links are drawn; an amber ring is a kind with a big share of what is new; a dashed ring is a kind with no links to the others; shaded areas are kinds that link among themselves. Click a kind to see all of its links.`]));
  };

  const show = async (/** @type {number} */ index) => {
    asked += 1;
    const mineAsk = asked;
    when.textContent = index >= months.length ? "now" : months[index] ?? null;
    if (index >= months.length) view = { map: whole, alone: found.alone || {}, happening: recent(activity.days, today, 30), label: "now", month: null };
    else {
      const month = /** @type {string} */ (months[index]);
      const then = await api("graph_kind_links", { until: monthEnd(month) });
      if (mineAsk !== asked || mine !== navigation) return;
      view = { map: kindMap(asOf(activity.months, month), then.links, labelOf, biggest), alone: then.alone || {}, happening: activity.months[month] || {}, label: `at the end of ${month}`, month };
    }
    draw();
  };
  /** @type {number | null} */
  let timer = null;
  const stop = () => { clearInterval(timer ?? undefined); timer = null; play.textContent = "Play"; };
  slider.addEventListener("input", () => { stop(); show(Number(slider.value)); });
  play.addEventListener("click", () => {
    if (timer) { stop(); return; }
    play.textContent = "Pause";
    let index = Number(slider.value) >= months.length ? 0 : Number(slider.value);
    const step = async () => {
      if (mine !== navigation) { stop(); return; }
      slider.value = String(index);
      await show(index);
      if (index >= months.length) { stop(); return; }
      index += 1;
    };
    step();
    timer = setInterval(step, 900);
  });
  canvas.addEventListener("pointermove", (event) => {
    const hit = pick({ nodes: lastPresent }, positions, ...canvasPoint(canvas, event));
    canvas.style.cursor = hit ? "pointer" : "default";
    const n = hit && lastPresent.find((p) => p.uri === hit);
    if (!n) { hideTip(); return; }
    const hot = lastBusy.get(n.uri);
    const lines = [labelOf(n.uri), `${n.count} ${n.count === 1 ? "entity" : "entities"}`, n.degree ? `links to ${n.degree} other ${n.degree === 1 ? "kind" : "kinds"}` : "no links to other kinds"];
    if (hot) lines.push(`${hot.count} new here, ${Math.round(hot.share * 100)}% of what is new`);
    lines.push(focused === n.uri ? "click to go back" : "click to see only its links");
    showTip(event.clientX, event.clientY, lines);
  });
  canvas.addEventListener("pointerleave", hideTip);
  canvas.addEventListener("click", (event) => {
    const box = canvas.getBoundingClientRect();
    const hit = pick({ nodes: view.map.nodes.filter((n) => positions[n.uri]) }, positions, (event.clientX - box.left) * (canvas.width / box.width), (event.clientY - box.top) * (canvas.height / box.height));
    focused = hit && hit !== focused ? hit : null;
    draw();
  });
  draw();
}

const notFound = (/** @type {string} */ what) => el("section", {}, el("h2", {}, "Not found"), el("p", { class: "empty" }, what), el("p", {}, el("a", { href: "#/" }, "Back to Browse")));

async function route() {
  navigation += 1;
  if (leave) { leave(); leave = null; }
  const mine = navigation;
  const path = pathOf(location.hash);
  document.title = titleOf(path);
  const { page, args } = routeOf(path);
  const [arg = ""] = args;
  try {
    if (page === "entity") await showEntity(arg);
    else if (page === "triage") await showTriage();
    else if (page === "board") await showBoard(arg);
    else if (page === "queue") await showQueueKind(arg, args[1]);
    else if (page === "calendar") await showCalendar(arg);
    else if (page === "map") await showMap();
    else if (page === "graph") await showGraph();
    else if (page === "recent") await showRecent();
    else if (page === "problems") await showProblems();
    else if (page === "kind") await showKind(arg);
    else if (page === "search") await showSearch(arg);
    else if (page === "home") showHome();
    else paint(mine, notFound(`No page at #/${path}`));
  } catch (error) {
    console.error(error); // the page says it in words; the console keeps the stack
    paint(mine, messageOf(error).startsWith("not_found") ? notFound(messageOf(error).replace(/^not_found:\s*/, "")) : el("p", { class: "error" }, messageOf(error)));
  }
}

document.getElementById("search")?.addEventListener("submit", (event) => {
  event.preventDefault();
  const text = /** @type {HTMLInputElement} */ (document.getElementById("q")).value.trim();
  if (text) location.hash = `#/search/${encodeURIComponent(text)}`;
});

window.addEventListener("hashchange", () => { markHere(); route(); });
// A canvas reads the colour scheme when it is drawn, so a change of scheme draws the page again.
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => route());
installTips();
// Keys: "/" or Cmd/Ctrl-K go to the search box, Escape leaves it.
document.addEventListener("keydown", (event) => {
  const field = /** @type {HTMLInputElement} */ (document.getElementById("q"));
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "") || /** @type {HTMLElement | null} */ (document.activeElement)?.isContentEditable;
  if ((event.key === "/" && !typing && !event.metaKey && !event.ctrlKey) || ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k")) {
    event.preventDefault();
    field.focus();
    field.select();
  } else if (event.key === "Escape" && document.activeElement === field) {
    field.blur();
  }
});
loadModel().then(() => { buildViewLinks(); route(); buildSidebar(); });
refreshTriageCount();
