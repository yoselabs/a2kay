// The kind map (a2kay-d824.8): the whole vault at its smallest, one node per kind and one line per pair of kinds that
// reference each other, from `graph_activity` (entities per kind) and `graph_kind_links` (references per pair). Kinds are
// only ever read from the data and never named (ADR 0082). No DOM here: app.js draws.

import { settle } from "./graph.js";

const RADIUS = { min: 8, max: 30 };
const NAME_ROOM = 120; // a name is set to the right of its dot
const WIDTH = { min: 1, max: 8 };

/** Nodes (kind, count, loops inside the kind, how many other kinds it reaches, radius), and one undirected line per pair
 * of kinds with the references both ways added. A kind that only links, with no file of its own, is a node of size zero. */
export function kindMap(kinds, links, titleOf = (kind) => kind, biggest = 0) {
  const counts = kinds || {};
  const lines = new Map();
  const loops = new Map();
  for (const { source, target, count } of links || []) {
    if (source === target) {
      loops.set(source, (loops.get(source) || 0) + count);
      continue;
    }
    const [from, to] = source < target ? [source, target] : [target, source];
    const key = `${from}\u0000${to}`;
    lines.set(key, { from, to, count: (lines.get(key)?.count || 0) + count });
  }
  const names = new Set([...Object.keys(counts), ...[...lines.values()].flatMap((l) => [l.from, l.to]), ...loops.keys()]);
  const degree = new Map();
  for (const { from, to } of lines.values()) for (const end of [from, to]) degree.set(end, (degree.get(end) || 0) + 1);
  const top = Math.max(1, biggest, ...Object.values(counts));
  const busiest = Math.max(1, ...[...lines.values()].map((l) => l.count));
  const nodes = [...names].sort().map((kind) => {
    const count = counts[kind] || 0;
    return {
      uri: kind,
      kind,
      title: titleOf(kind),
      count,
      self: loops.get(kind) || 0,
      degree: degree.get(kind) || 0,
      radius: RADIUS.min + (RADIUS.max - RADIUS.min) * Math.sqrt(count / top),
      center: false,
    };
  });
  const edges = [...lines.values()]
    .sort((a, b) => b.count - a.count || a.from.localeCompare(b.from) || a.to.localeCompare(b.to))
    .map((l) => ({ ...l, type: "link", width: WIDTH.min + (WIDTH.max - WIDTH.min) * Math.sqrt(l.count / busiest) }));
  return { nodes, edges };
}

/** The lines worth drawing unasked: the `limit` busiest, and for every kind its own busiest, so none is left floating. */
export function strongest(map, limit = 30) {
  const own = new Set();
  const seen = new Set();
  for (const e of map.edges) {
    for (const end of [e.from, e.to]) {
      if (!seen.has(end)) { seen.add(end); own.add(e); }
    }
  }
  const top = new Set(map.edges.slice(0, limit));
  return map.edges.filter((e) => top.has(e) || own.has(e));
}

/** What a click on one kind shows: every line it has, and the kinds those reach (itself included). */
export function focus(map, kind) {
  const edges = map.edges.filter((e) => e.from === kind || e.to === kind);
  return { edges, near: [...new Set([kind, ...edges.flatMap((e) => [e.from, e.to])])] };
}

/** The months to step through: from the first month holding over 1% of everything dated (one old date alone does not
 * start the story) to the last. */
export function timeline(months) {
  const all = Object.keys(months || {}).sort();
  const sum = (m) => Object.values(months[m]).reduce((a, b) => a + b, 0);
  const total = all.reduce((acc, m) => acc + sum(m), 0);
  const start = all.findIndex((m) => sum(m) > total * 0.01);
  return start < 0 ? [] : all.slice(start);
}

/** What the vault held per kind at the end of `month`: every month up to it added up. */
export function asOf(months, month) {
  const held = {};
  for (const [m, kinds] of Object.entries(months || {})) {
    if (m > month) continue;
    for (const [kind, n] of Object.entries(kinds)) held[kind] = (held[kind] || 0) + n;
  }
  return held;
}

/** The last day of "2026-02", for asking the server what the vault was then. */
export const monthEnd = (month) => {
  const [y, m] = month.split("-").map(Number);
  return new Date(Date.UTC(y, m, 0)).toISOString().slice(0, 10);
};

/** What happened per kind in the last `days` days up to `today` ("2026-11-12"), from the heatmap's per-day counts. */
export function recent(days, today, window = 30) {
  const from = new Date(Date.parse(today) - window * 86400000).toISOString().slice(0, 10);
  const out = {};
  for (const [day, kinds] of Object.entries(days || {})) {
    if (day <= from || day > today) continue;
    for (const [kind, n] of Object.entries(kinds)) out[kind] = (out[kind] || 0) + n;
  }
  return out;
}

/** Groups of kinds that link among themselves more than outward: each line is weighed against how much both of its ends
 * link in all (so one busy kind does not pull everything to it), and kinds settle on the group they link to most, in a
 * fixed order so it is the same every time. A kind that stays alone, or whose pull is shared out, is in no group. */
export function clusters(map) {
  const total = new Map();
  for (const e of map.edges) for (const end of [e.from, e.to]) total.set(end, (total.get(end) || 0) + e.count);
  const near = new Map(map.nodes.map((n) => [n.uri, []]));
  for (const e of map.edges) {
    const w = e.count / Math.sqrt(total.get(e.from) * total.get(e.to));
    near.get(e.from).push([e.to, w]);
    near.get(e.to).push([e.from, w]);
  }
  const label = new Map(map.nodes.map((n) => [n.uri, n.uri]));
  const order = [...label.keys()].sort();
  for (let round = 0; round < 25; round += 1) {
    let moved = false;
    for (const kind of order) {
      const pull = new Map();
      for (const [other, w] of near.get(kind)) pull.set(label.get(other), (pull.get(label.get(other)) || 0) + w);
      const best = [...pull.entries()].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))[0];
      if (best && best[0] !== label.get(kind)) { label.set(kind, best[0]); moved = true; }
    }
    if (!moved) break;
  }
  const groups = new Map();
  for (const [kind, name] of label) {
    const pulls = near.get(kind);
    const inside = pulls.filter(([other]) => label.get(other) === name).reduce((sum, [, w]) => sum + w, 0);
    const all = pulls.reduce((sum, [, w]) => sum + w, 0);
    if (all > 0 && inside / all >= 0.6) groups.set(name, [...(groups.get(name) || []), kind]); // most of its pull goes to this group
  }
  const count = new Map(map.nodes.map((n) => [n.uri, n.count]));
  return [...groups.values()]
    .filter((kinds) => kinds.length > 1 && kinds.every((k) => near.get(k).some(([other]) => kinds.includes(other))))
    .map((kinds) => ({ kinds: kinds.sort(), count: kinds.reduce((sum, k) => sum + count.get(k), 0) }))
    .sort((a, b) => b.count - a.count || (a.kinds[0] < b.kinds[0] ? -1 : 1));
}

/** Where to write each line's count: on the line, as near the smaller dot as a clear spot allows (the big end is where
 * lines crowd). Strongest first; a count with no spot clear of every dot, every placed count and every `obstacles` box
 * (the names already drawn: `{x, y, w, h}`) is left out. Returns `{count, x, y}` with (x, y) the text's centre. */
export function countSpots(edges, positions, nodes, obstacles = [], widthOf = (text) => text.length * 7 + 4) {
  const radius = Object.fromEntries(nodes.map((n) => [n.uri, n.radius]));
  const taken = [
    ...obstacles,
    ...nodes.filter((n) => positions[n.uri]).map((n) => ({ x: positions[n.uri][0] - n.radius, y: positions[n.uri][1] - n.radius, w: 2 * n.radius, h: 2 * n.radius })),
  ];
  const spots = [];
  for (const e of [...edges].sort((a, b) => b.count - a.count)) {
    const [small, big] = radius[e.from] <= radius[e.to] ? [e.from, e.to] : [e.to, e.from];
    const [s, b] = [positions[small], positions[big]];
    if (!s || !b) continue;
    const text = String(e.count);
    const w = widthOf(text);
    for (let step = 1; step <= 9; step += 1) {
      const t = step / 10;
      const x = s[0] + (b[0] - s[0]) * t;
      const y = s[1] + (b[1] - s[1]) * t;
      const box = { x: x - w / 2, y: y - 8, w, h: 14 };
      if (taken.some((o) => box.x < o.x + o.w && o.x < box.x + box.w && box.y < o.y + o.h && o.y < box.y + box.h)) continue;
      taken.push(box);
      spots.push({ count: e.count, x, y });
      break;
    }
  }
  return spots;
}

/** Where each kind goes: the local graph's layout, which keys nodes by `uri`, held back from the edges by the biggest dot
 * (so none is cut off) and from the right edge by the room a name needs. */
export function settleMap(map, { width, height }) {
  const margin = Math.ceil(Math.max(RADIUS.min, ...map.nodes.map((n) => n.radius))) + 2;
  return settle(map, { width: width - NAME_ROOM, height }, 300, margin);
}
