// The kind map (a2kay-d824.8): the whole vault at its smallest, one node per kind and one line per pair of kinds that
// reference each other, from `graph_activity` (entities per kind) and `graph_kind_links` (references per pair). Kinds are
// only ever read from the data and never named (ADR 0082). No DOM here: app.js draws.

import { settle } from "./graph.js";

const RADIUS = { min: 8, max: 30 };
const NAME_ROOM = 120; // a name is set to the right of its dot
const WIDTH = { min: 1, max: 8 };

/** Nodes (kind, count, loops inside the kind, how many other kinds it reaches, radius), and one undirected line per pair
 * of kinds with the references both ways added. A kind that only links, with no file of its own, is a node of size zero.
 *
 * @param {Record<string, number> | null | undefined} kinds
 * @param {{ source: string, target: string, count: number }[] | null | undefined} links
 * @param {(kind: string) => string} titleOf
 * @param {number} biggest
 * @returns {import("./types").KindMap}
 */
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

/**
 * The lines worth drawing unasked: the `limit` busiest, and for every kind its own busiest, so none is left floating.
 *
 * @param {import("./types").KindMap} map
 * @param {number} limit
 * @returns {import("./types").KMEdge[]}
 */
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

/**
 * What a click on one kind shows: every line it has, and the kinds those reach (itself included).
 *
 * @param {import("./types").KindMap} map
 * @param {string} kind
 * @returns {{ edges: import("./types").KMEdge[], near: string[] }}
 */
export function focus(map, kind) {
  const edges = map.edges.filter((e) => e.from === kind || e.to === kind);
  return { edges, near: [...new Set([kind, ...edges.flatMap((e) => [e.from, e.to])])] };
}

/** The kinds that hold a real share (at least `floor`) of what happened, most first, each with its count and share: a ring
 * on nearly every kind says nothing, so only these get one. `happened` is `{kind: count}`.
 *
 * @param {Record<string, number> | null | undefined} happened
 * @param {number} floor
 * @returns {{ kind: string, count: number, share: number }[]}
 */
export function busiest(happened, floor = 0.08) {
  const total = Object.values(happened || {}).reduce((a, b) => a + b, 0);
  return Object.entries(happened || {})
    .map(([kind, count]) => ({ kind, count, share: count / total }))
    .filter((k) => k.share >= floor)
    .sort((a, b) => b.count - a.count || (a.kind < b.kind ? -1 : 1));
}

/** The months to step through: from the first month holding over 1% of everything dated (one old date alone does not
 * start the story) to the last.
 *
 * @param {Record<string, Record<string, number>> | null | undefined} months
 * @returns {string[]}
 */
export function timeline(months) {
  const byMonth = months || {};
  const all = Object.keys(byMonth).sort();
  const sum = (/** @type {string} */ m) => Object.values(byMonth[m] || {}).reduce((a, b) => a + b, 0);
  const total = all.reduce((acc, m) => acc + sum(m), 0);
  const start = all.findIndex((m) => sum(m) > total * 0.01);
  return start < 0 ? [] : all.slice(start);
}

/**
 * What the vault held per kind at the end of `month`: every month up to it added up.
 *
 * @param {Record<string, Record<string, number>> | null | undefined} months
 * @param {string} month
 * @returns {Record<string, number>}
 */
export function asOf(months, month) {
  /** @type {Record<string, number>} */
  const held = {};
  for (const [m, kinds] of Object.entries(months || {})) {
    if (m > month) continue;
    for (const [kind, n] of Object.entries(kinds)) held[kind] = (held[kind] || 0) + n;
  }
  return held;
}

/**
 * The last day of "2026-02", for asking the server what the vault was then.
 *
 * @param {string} month
 * @returns {string}
 */
export const monthEnd = (month) => {
  const [y, m] = /** @type {[number, number]} */ (month.split("-").map(Number));
  return new Date(Date.UTC(y, m, 0)).toISOString().slice(0, 10);
};

/**
 * What happened per kind in the last `days` days up to `today` ("2026-11-12"), from the heatmap's per-day counts.
 *
 * @param {Record<string, Record<string, number>> | null | undefined} days
 * @param {string} today
 * @param {number} window
 * @returns {Record<string, number>}
 */
export function recent(days, today, window = 30) {
  const from = new Date(Date.parse(today) - window * 86400000).toISOString().slice(0, 10);
  /** @type {Record<string, number>} */
  const out = {};
  for (const [day, kinds] of Object.entries(days || {})) {
    if (day <= from || day > today) continue;
    for (const [kind, n] of Object.entries(kinds)) out[kind] = (out[kind] || 0) + n;
  }
  return out;
}

/** Groups of kinds that link among themselves more than the links of the vault as a whole would give: kinds start alone and
 * the two groups whose merge adds most modularity are joined, again and again, and the cut with the best modularity is
 * kept. Lines count as written (loops inside a kind do not), and ties break by name, so it is the same every time. A kind
 * with no line to another is in no group; the rest are in the group they link to most.
 *
 * @param {import("./types").KindMap} map
 * @returns {{ kinds: string[], count: number }[]}
 */
export function clusters(map) {
  const w = new Map();
  const total = new Map();
  let m2 = 0;
  for (const e of map.edges) {
    w.set(`${e.from}|${e.to}`, e.count);
    w.set(`${e.to}|${e.from}`, e.count);
    total.set(e.from, (total.get(e.from) || 0) + e.count);
    total.set(e.to, (total.get(e.to) || 0) + e.count);
    m2 += 2 * e.count;
  }
  if (!m2) return [];
  /** @type {Map<string, string[]>} */
  let groups = new Map([...total.keys()].sort().map((k) => [k, [k]]));
  const degree = (/** @type {string[]} */ members) => members.reduce((sum, k) => sum + (total.get(k) || 0), 0);
  const between = (/** @type {string[]} */ x, /** @type {string[]} */ y) => x.reduce((sum, a) => sum + y.reduce((s, b) => s + (w.get(`${a}|${b}`) || 0), 0), 0);
  const quality = (/** @type {Map<string, string[]>} */ all) => [...all.values()].reduce((q, members) => q + between(members, members) / m2 - (degree(members) / m2) ** 2, 0);
  let best = quality(groups);
  let bestGroups = new Map(groups);
  for (;;) {
    const names = [...groups.keys()].sort();
    const members = (/** @type {string} */ name) => /** @type {string[]} */ (groups.get(name));
    /** @type {[string, string] | null} */
    let pick = null;
    let gain = -Infinity;
    for (let i = 0; i < names.length; i += 1) {
      for (let j = i + 1; j < names.length; j += 1) {
        const [a, b] = /** @type {[string, string]} */ ([names[i], names[j]]);
        const link = between(members(a), members(b));
        if (!link) continue;
        const dq = 2 * (link / m2 - (degree(members(a)) * degree(members(b))) / (m2 * m2));
        if (dq > gain) { gain = dq; pick = [a, b]; }
      }
    }
    if (!pick) break;
    groups = new Map(groups);
    groups.set(pick[0], [...members(pick[0]), ...members(pick[1])]);
    groups.delete(pick[1]);
    const q = quality(groups);
    if (q > best) { best = q; bestGroups = new Map(groups); }
  }
  const count = new Map(map.nodes.map((n) => [n.uri, n.count]));
  return [...bestGroups.values()]
    .filter((kinds) => kinds.length > 1)
    .map((kinds) => ({ kinds: [...kinds].sort(), count: kinds.reduce((sum, k) => sum + (count.get(k) || 0), 0) }))
    .sort((a, b) => b.count - a.count || (String(a.kinds[0]) < String(b.kinds[0]) ? -1 : 1));
}

/** Where to write each line's count: on the line, as near the smaller dot as a clear spot allows (the big end is where
 * lines crowd). Strongest first; a count with no spot clear of every dot, every placed count and every `obstacles` box
 * (the names already drawn: `{x, y, w, h}`) is left out. Returns `{count, x, y}` with (x, y) the text's centre.
 *
 * @param {import("./types").KMEdge[]} edges
 * @param {import("./types").Positions} positions
 * @param {import("./types").KMNode[]} nodes
 * @param {import("./types").Box[]} obstacles
 * @param {(text: string) => number} widthOf
 * @returns {{ count: number, x: number, y: number }[]}
 */
export function countSpots(edges, positions, nodes, obstacles = [], widthOf = (text) => text.length * 7 + 4) {
  const radius = Object.fromEntries(nodes.map((n) => [n.uri, n.radius]));
  const taken = [
    ...obstacles,
    ...nodes.flatMap((n) => { const p = positions[n.uri]; return p ? [{ x: p[0] - n.radius, y: p[1] - n.radius, w: 2 * n.radius, h: 2 * n.radius }] : []; }),
  ];
  const spots = [];
  for (const e of [...edges].sort((a, b) => b.count - a.count)) {
    const [small, big] = /** @type {number} */ (radius[e.from]) <= /** @type {number} */ (radius[e.to]) ? [e.from, e.to] : [e.to, e.from];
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
 * (so none is cut off) and from the right edge by the room a name needs.
 *
 * @param {import("./types").KindMap} map
 * @param {import("./types").Size} size
 * @returns {import("./types").Positions}
 */
export function settleMap(map, { width, height }) {
  const margin = Math.ceil(Math.max(RADIUS.min, ...map.nodes.map((n) => n.radius))) + 2;
  const at = settle(map, { width: width - NAME_ROOM, height }, 300, margin);
  return apart(map.nodes, at, { width: width - NAME_ROOM, height }, margin);
}

/** Circles pushed apart until a gap of `GAP` px is left between any two (the force layout alone leaves the big kinds touching),
 * kept inside the same margins. Deterministic: a fixed number of passes over the nodes in order. */
const GAP = 14;
/**
 * @param {import("./types").KMNode[]} nodes
 * @param {import("./types").Positions} at
 * @param {import("./types").Size} size
 * @param {number} margin
 * @returns {import("./types").Positions}
 */
function apart(nodes, at, { width, height }, margin) {
  for (let pass = 0; pass < 60; pass += 1) {
    let moved = false;
    for (let i = 0; i < nodes.length; i += 1) {
      for (let j = i + 1; j < nodes.length; j += 1) {
        const [ni, nj] = /** @type {[import("./types").KMNode, import("./types").KMNode]} */ ([nodes[i], nodes[j]]);
        const a = /** @type {import("./types").Point} */ (at[ni.uri]);
        const b = /** @type {import("./types").Point} */ (at[nj.uri]);
        let dx = b[0] - a[0];
        let dy = b[1] - a[1];
        let d = Math.hypot(dx, dy);
        const need = ni.radius + nj.radius + GAP;
        if (d >= need) continue;
        if (d < 0.01) { dx = 1; dy = 0; d = 1; }
        const push = (need - d) / 2 / d;
        a[0] -= dx * push; a[1] -= dy * push;
        b[0] += dx * push; b[1] += dy * push;
        moved = true;
      }
    }
    for (const node of nodes) {
      const p = /** @type {import("./types").Point} */ (at[node.uri]);
      p[0] = Math.min(width - margin, Math.max(margin, p[0]));
      p[1] = Math.min(height - margin, Math.max(margin, p[1]));
    }
    if (!moved) break;
  }
  return at;
}
