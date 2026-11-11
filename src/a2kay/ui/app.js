// The owner's read-only web UI (ADR 0078): plain ES modules, no build, no dependencies.
// Every read is a POST to /api/<verb>; the server answers only a local page and nothing here writes.

import { toDom } from "./markdown.js";

const view = document.getElementById("view");
const WIKILINK = /\[\[([^\]|]+)(?:\|([^\]]*))?\]\]/g;

export async function api(verb, args = {}) {
  const reply = await fetch(`/api/${verb}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(args) });
  const data = await reply.json();
  if (!reply.ok) throw new Error(data?.error?.message || data?.message || `${verb} failed (${reply.status})`);
  return data;
}

function el(tag, attrs = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v; else node.setAttribute(k, v);
  }
  for (const kid of kids) node.append(kid);
  return node;
}

// A catalog name (plugin, group, kind) as a label: "action_item" reads "Action item".
const labelOf = (name) => { const t = String(name).replace(/[_-]+/g, " ").trim(); return t.charAt(0).toUpperCase() + t.slice(1); };

const entityLink = (ref, text) => el("a", { href: `#/e/${ref}` }, text || ref);

// A search snippet is a few lines of text: wikilinks become links, everything else stays a text node.
function renderSnippet(text) {
  const out = document.createDocumentFragment();
  let last = 0;
  for (const m of text.matchAll(WIKILINK)) {
    out.append(text.slice(last, m.index));
    const target = m[1].trim();
    out.append(/^[a-z_]+\/[^\s]+$/.test(target) ? entityLink(target, m[2] || target) : m[0]);
    last = m.index + m[0].length;
  }
  out.append(text.slice(last));
  return out;
}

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
    return document.createTextNode(JSON.stringify(value));
  }
  return document.createTextNode(String(value));
}

const refOfUri = (uri) => uri.replace(/^kay:\/\/entity\//, "");

// A titled card for the entity page's side rail.
function panel(title, body, count) {
  const head = el("h3", {}, title);
  if (count !== undefined) head.append(el("span", { class: "count" }, String(count)));
  return el("section", { class: "panel" }, head, body);
}

async function showEntity(ref) {
  const [type, ...rest] = ref.split("/");
  const id = rest.join("/");
  const [entity, back] = await Promise.all([api("entity_read", { ref }), api("graph_backlinks", { type, id })]);
  const crumbs = el("div", { class: "crumbs" });
  (entity.ancestors || []).forEach((a) => { crumbs.append(entityLink(a.ref, a.title), " / "); });
  const head = el("header", { class: "entity-head" }, crumbs, el("h1", {}, entity.title || ref), el("div", { class: "kind" }, el("span", { class: "chip first" }, labelOf(type)), ` ${id}${entity.handle ? ` · ${entity.handle}` : ""}`));
  const mainCol = el("div", { class: "min-w-0" }, head);
  if (entity.body) mainCol.append(el("div", { class: "body" }, toDom(entity.body)));
  else mainCol.append(el("p", { class: "empty" }, "No body."));

  const rail = el("aside", { class: "rail" });
  const fields = Object.entries(entity.fields || {});
  if (fields.length) {
    const list = el("dl");
    fields.forEach(([k, v]) => list.append(el("dt", {}, k), el("dd", {}, renderValue(v))));
    rail.append(panel("Fields", list));
  }
  const outs = (entity.links || []).filter((l) => l.dir === "out");
  rail.append(panel("Links", rows(outs.map((l) => [l.ref, l.title, l.edge])), outs.length));
  const items = back.items || [];
  rail.append(panel("Backlinks", rows(items.map((b) => [refOfUri(b.source_uri), null, b.edge_type])), items.length));
  view.replaceChildren(el("article", { class: "entity" }, mainCol, rail));
}

function rows(entries) {
  if (!entries.length) return el("p", { class: "empty" }, "None.");
  const list = el("ul", { class: "rows" });
  for (const [ref, title, edge] of entries) {
    const li = el("li", {}, ref ? entityLink(ref, title) : (title || "(waiting for its target)"));
    if (edge) li.append(el("span", { class: "chip" }, edge));
    list.append(li);
  }
  return list;
}

async function showSearch(text) {
  const result = await api("search_search", { query: text, limit: 25 });
  const items = result.items || [];
  const page = el("section", {}, el("h2", {}, `Search: ${text}`));
  if (!items.length) page.append(el("p", { class: "empty" }, "Nothing found."));
  const list = el("ul", { class: "rows" });
  for (const hit of items) {
    list.append(el("li", {}, entityLink(hit.ref, hit.title), el("span", { class: "chip" }, hit.type), el("div", { class: "snippet" }, renderSnippet(hit.snippet || ""))));
  }
  page.append(list);
  view.replaceChildren(page);
}

// Open asks: the ask entities nobody has answered yet. View only; an answer is set elsewhere.
async function showAsks() {
  const found = (await api("graph_query", { type: "ask", limit: 200 })).items || [];
  const asks = (await Promise.all(found.map((i) => api("entity_read", { ref: i.ref })))).filter((a) => !a.fields?.answer);
  const page = el("section", {}, el("h2", {}, `Needs my attention (${asks.length})`));
  if (!asks.length) page.append(el("p", { class: "empty" }, "No open asks."));
  for (const ask of asks) {
    const f = ask.fields || {};
    const meta = el("div", { class: "meta" }, `asked by ${f.asked_by || "?"}`);
    if (f.about) meta.append(" · about ", renderValue(f.about));
    if (f.options?.length) meta.append(" · options: ", f.options.join(" / "));
    page.append(el("div", { class: "ask" }, entityLink(ask.ref, ask.title), meta));
  }
  view.replaceChildren(page);
}

// Action items of calls on a timeline: day headings by the call's date, newest first, then the call, then its lines.
// A filter picks open, done or all (default all). View only: filing or dismissing a line happens elsewhere (ADR 0075).
const ACTION_FILTERS = { all: {}, open: { where: { status: "@live" } }, done: { where: { status: "@done" } } };

async function showActions(filter) {
  const pick = ACTION_FILTERS[filter] ? filter : "all";
  const query = { type: "action_item", ...ACTION_FILTERS[pick], order: "-when", fields: ["text", "status", "owed_by", "due", "conversation"], limit: 200 };
  const [found, calls] = await Promise.all([api("graph_query", query), api("graph_query", { type: "conversation", limit: 200 })]);
  const lines = found.items || [];
  const titles = new Map((calls.items || []).map((c) => [c.ref, c.title]));
  const days = new Map();
  for (const line of lines) {
    const day = (line.when || "").slice(0, 10) || "undated";
    const call = line.fields?.conversation || line.derived_from;
    if (!days.has(day)) days.set(day, new Map());
    if (!days.get(day).has(call)) days.get(day).set(call, []);
    days.get(day).get(call).push(line);
  }
  const tabs = el("div", { class: "tabs" });
  for (const name of Object.keys(ACTION_FILTERS)) tabs.append(el("a", { href: `#/actions/${name}`, class: name === pick ? "here" : "" }, name));
  const page = el("section", {}, el("h2", {}, `Action items of calls (${found.total ?? lines.length})`), tabs);
  if (!lines.length) page.append(el("p", { class: "empty" }, "No action items."));
  for (const [day, byCall] of days) {
    page.append(el("h3", { class: "day" }, day));
    for (const [ref, items] of byCall) {
      const list = el("ul", { class: "rows" });
      for (const item of items) {
        const done = item.fields?.status === "done";
        list.append(el("li", { class: done ? "done" : "" }, `${done ? "☑" : "☐"} ${item.fields?.text || item.title}`, el("span", { class: "chip" }, item.fields?.owed_by || ""), ...(item.fields?.due ? [el("span", { class: "chip" }, `due ${String(item.fields.due).slice(0, 10)}`)] : [])));
      }
      page.append(el("div", { class: "call" }, el("h3", {}, entityLink(ref, titles.get(ref))), list));
    }
  }
  view.replaceChildren(page);
}

// What changed lately, newest first across kinds; each row says whether the entity is new or was changed.
async function showRecent() {
  const rows_ = (await api("graph_recent", { limit: 50 })).items || [];
  const page = el("section", {}, el("h2", {}, "Recent"));
  if (!rows_.length) page.append(el("p", { class: "empty" }, "Nothing yet."));
  const list = el("ul", { class: "rows" });
  for (const row of rows_) {
    const when = (row.change === "new" ? row.created : row.updated) || "";
    list.append(el("li", {}, entityLink(row.ref, row.title), el("span", { class: "chip" }, row.change), el("span", { class: "chip" }, row.type), el("span", { class: "chip" }, when.replace("T", " ").slice(0, 16))));
  }
  page.append(list);
  view.replaceChildren(page);
}

// Problems: four groups, each from its reads. A group is "ok" with nothing listed, or says what is wrong; a read
// that fails is that group's problem, not the page's.
const HISTORY_FINE = new Set(["ok", "pending", "no_remote", "off", "untracked"]);

async function settled(call) {
  try { return { value: await call() }; } catch (error) { return { error: error.message }; }
}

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

const asProblems = (r, fn) => (r.error ? r : { problems: fn(r.value) });

async function showProblems() {
  const [health, hist, valid, doctor, pending, jobs, info] = await Promise.all([
    settled(() => api("admin_health")), settled(() => api("admin_history_status")), settled(() => api("graph_validate_vault")),
    settled(() => api("graph_doctor")), settled(() => api("graph_pending")), settled(() => api("admin_list_jobs")),
    settled(() => api("admin_instance_info")),
  ]);
  const healthz = await settled(async () => (await fetch("/healthz")).json());
  const statuses = jobs.value ? await Promise.all((jobs.value.items || []).map((j) => settled(() => api("admin_job_status", { name: j.name })))) : [];
  const h = health.value || {};
  const history = hist.value?.history || h.history || {};

  const vault = group("Vault health", [
    asProblems(health, (v) => [
      ...["vault_writable", "dot_a2kay_present", "graph_db_present", "config_readable"].filter((k) => v[k] === false).map((k) => `${k} is false`),
      ...(v.vault_format !== v.code_format ? [`vault format ${v.vault_format} differs from code format ${v.code_format}`] : []),
    ]),
    asProblems(hist, (v) => [
      ...(HISTORY_FINE.has(v.history?.state) ? [] : [`history is ${v.history?.state}`]),
      ...(v.history?.unpushed > 0 ? [`${v.history.unpushed} commit(s) not pushed`] : []),
    ]),
  ], [["history", history.state], ["unpushed", history.unpushed], ["kinds registered", h.types_registered]]);

  const findings = (doctor.value?.schema_findings || []);
  const quality = group("Data quality", [
    asProblems(valid, (v) => Object.entries(v.summary || {}).filter(([, n]) => n > 0).map(([k, n]) => `${n} ${k.replaceAll("_", " ")}`)),
    asProblems(doctor, () => findings.filter((f) => f.severity !== "info").map((f) => `${f.type}: ${f.reason}`)),
  ], [["notes (info)", findings.filter((f) => f.severity === "info").length]]);

  const cov = healthz.value?.search?.coverage || {};
  const pipeline = group("Pipeline state", [
    asProblems(pending, (v) => ((v.items || []).length ? [`${v.items.length} link(s) pending in the projection queue`] : [])),
    asProblems(healthz, () => (cov.pending > 0 ? [`${cov.pending} entity(ies) waiting to be embedded`] : [])),
    ...statuses.map((s, i) => asProblems(s, (v) => (v.found && v.status && v.status !== "success" ? [`job ${(jobs.value.items[i]).name}: ${v.status}${v.error ? ` (${v.error})` : ""}`] : []))),
  ], [
    ["embedded", cov.total === undefined ? undefined : `${cov.embedded} / ${cov.total} (${cov.percent}%)`],
    ["jobs", (jobs.value?.items || []).map((j, i) => `${j.name}${j.schedule ? ` every ${j.schedule}` : ""}: ${statuses[i]?.value?.found ? statuses[i].value.status : "never ran"}`).join("; ")],
  ]);

  const z = healthz.value || {};
  const server = group("Server state", [
    asProblems(healthz, () => [...(z.ready ? [] : [`not ready: ${z.stage} ${z.message || ""}`]), ...(z.lock?.state && z.lock.state !== "ok" ? [`lock is ${z.lock.state}`] : [])]),
    info.error ? info : { problems: [] },
  ], [["version", z.version], ["stage", z.stage], ["search", z.search?.state], ["rerank", z.rerank?.state], ["instance", info.value?.instance], ["entities", info.value?.node_count]]);

  view.replaceChildren(el("section", {}, el("h2", {}, "Problems"), vault, pipeline, quality, server));
}

const COLUMNS = ["open", "doing", "done", "dropped"];

// The board: tasks as columns by status, in the order the verb returns them. No card moves.
async function showBoard() {
  const tasks = (await api("graph_query", { type: "task", fields: ["status", "urgency", "owed_by", "waiting_on"], limit: 200 })).items || [];
  const board = el("div", { class: "board" });
  for (const status of COLUMNS) {
    const column = el("div", { class: "column" }, el("h3", {}, status));
    for (const task of tasks.filter((t) => (t.fields?.status || "open") === status)) {
      const f = task.fields || {};
      const meta = [f.urgency, f.owed_by && `owed by ${f.owed_by}`, f.waiting_on && `waiting on ${f.waiting_on}`, !task.when_source && task.when && `due ${task.when.slice(0, 10)}`];
      column.append(el("div", { class: "card" }, entityLink(task.ref, task.title), el("div", { class: "meta" }, meta.filter(Boolean).join(" · "))));
    }
    board.append(column);
  }
  view.replaceChildren(el("section", {}, el("h2", {}, `Board (${tasks.length})`), board));
}

function showHome() {
  view.replaceChildren(el("p", { class: "empty" }, "Pick a kind in the sidebar, or search the vault."));
}

// One page of the catalog (the same `intro` an agent reads), following its cursor to the end.
async function catalog(args) {
  const items = [];
  let cursor;
  do {
    const page = (await api("meta_intro", { ...args, ...(cursor ? { cursor } : {}) })).catalog || {};
    items.push(...(page.items || []));
    cursor = page.next_cursor;
  } while (cursor);
  return items;
}

// What kinds can hold others: only their entities get a twisty in the sidebar.
const shapes = new Map();

// A folder that fills when first opened.
function folderOf(label, fill) {
  const folder = el("details", {}, el("summary", {}, labelOf(label)));
  folder.addEventListener("toggle", async () => {
    if (!folder.open || folder.dataset.filled) return;
    folder.dataset.filled = "1";
    try { await fill(folder); } catch (error) { folder.append(el("p", { class: "error" }, error.message)); }
    markHere();
  });
  return folder;
}

// The sidebar: the views, then the catalog as plugin > group > kind, and a kind opens onto its entities.
async function buildSidebar() {
  const box = document.getElementById("kinds");
  try {
    for (const kind of (await api("ontology_list_types")).items || []) shapes.set(kind.name, kind.shape);
    for (const plugin of await catalog({})) {
      box.append(folderOf(plugin.name, async (folder) => {
        for (const group of await catalog(plugin.next.args)) {
          folder.append(folderOf(group.name, async (inner) => {
            for (const kind of await catalog(group.next.args)) inner.append(folderOf(kind.name, (leaf) => fillKind(leaf, kind.name)));
          }));
        }
      }));
    }
  } catch (error) {
    box.append(el("p", { class: "error" }, error.message));
  }
  markHere();
}

async function fillKind(folder, type) {
  const items = (await api("graph_query", { type, limit: 200 })).items || [];
  if (!items.length) { folder.append(el("p", { class: "empty" }, "Empty.")); return; }
  const list = el("ul");
  for (const item of items) list.append(treeRow(item.ref, item.title, shapes.get(type) === "container"));
  folder.append(list);
}

// Highlight where the page is: the entity or view link that matches the address.
function markHere() {
  const here = location.hash || "#/";
  for (const link of document.querySelectorAll("#sidebar a")) {
    const on = link.getAttribute("href") === here;
    link.classList.toggle("here", on);
    if (on) for (let d = link.closest("details"); d; d = d.parentElement?.closest("details")) d.open = true;
  }
}

// One entity in the sidebar tree: a link, and a twisty that lists what it contains (loaded when first opened).
function treeRow(ref, title, canHold) {
  if (!canHold) return el("li", {}, el("span", { class: "twisty" }), entityLink(ref, title));
  const twisty = el("button", { class: "twisty", type: "button", "aria-label": "Show what it contains", "aria-expanded": "false" }, "▸");
  const row = el("li", {}, twisty, entityLink(ref, title));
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
        for (const child of found) children.append(treeRow(refOfUri(child.source_uri), child.title, shapes.get(child.type) === "container"));
      } catch (error) {
        children.append(el("li", { class: "error" }, error.message));
      }
      markHere();
    }
    twisty.textContent = children.hidden ? "▸" : "▾";
    twisty.setAttribute("aria-expanded", String(!children.hidden));
  });
  return row;
}

async function showKind(type) {
  const result = await api("graph_query", { type, limit: 200 });
  const items = result.items || [];
  const page = el("section", {}, el("h2", {}, labelOf(type), el("span", { class: "count" }, String(result.total ?? items.length))));
  page.append(rows(items.map((i) => [i.ref, i.title, null])));
  view.replaceChildren(page);
}

async function route() {
  const hash = decodeURIComponent(location.hash.replace(/^#\/?/, ""));
  try {
    if (hash.startsWith("e/")) await showEntity(hash.slice(2));
    else if (hash === "asks") await showAsks();
    else if (hash === "board") await showBoard();
    else if (hash === "actions" || hash.startsWith("actions/")) await showActions(hash.slice(8));
    else if (hash === "recent") await showRecent();
    else if (hash === "problems") await showProblems();
    else if (hash.startsWith("kind/")) await showKind(hash.slice(5));
    else if (hash.startsWith("search/")) await showSearch(hash.slice(7));
    else showHome();
  } catch (error) {
    view.replaceChildren(el("p", { class: "error" }, error.message));
  }
}

document.getElementById("search").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = document.getElementById("q").value.trim();
  if (text) location.hash = `#/search/${encodeURIComponent(text)}`;
});

window.addEventListener("hashchange", () => { markHere(); route(); });
route();
buildSidebar();
