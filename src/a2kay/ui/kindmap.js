// The kind map (a2kay-d824.8): the whole vault at its smallest, one node per kind and one line per pair of kinds that
// reference each other, from `graph_activity` (entities per kind) and `graph_kind_links` (references per pair). Kinds are
// only ever read from the data and never named (ADR 0082). No DOM here: app.js draws.

import { settle } from "./graph.js";

const RADIUS = { min: 8, max: 30 };
const NAME_ROOM = 120; // a name is set to the right of its dot
const WIDTH = { min: 1, max: 8 };

/** Nodes (kind, count, loops inside the kind, how many other kinds it reaches, radius), and one undirected line per pair
 * of kinds with the references both ways added. A kind that only links, with no file of its own, is a node of size zero. */
export function kindMap(kinds, links, titleOf = (kind) => kind) {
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
  const top = Math.max(1, ...Object.values(counts));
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

/** Where each kind goes: the local graph's layout, which keys nodes by `uri`, held back from the edges by the biggest dot
 * (so none is cut off) and from the right edge by the room a name needs. */
export function settleMap(map, { width, height }) {
  const margin = Math.ceil(Math.max(RADIUS.min, ...map.nodes.map((n) => n.radius))) + 2;
  return settle(map, { width: width - NAME_ROOM, height }, 300, margin);
}
