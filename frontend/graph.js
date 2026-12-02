// The local graph (a2kay-d824.4): one entity's neighbourhood from `graph_walk`, as plain data. Kinds are read from each
// uri and never named (ADR 0082), so a kind the UI has never seen is drawn like any other. No DOM here: app.js draws.

/**
 * @param {string} uri
 * @returns {string}
 */
const refOf = (uri) => uri.replace(/^kay:\/\/entity\//, "");
const RADIUS = { min: 4, max: 13 };

/**
 * A walk as nodes (title, kind, degree, radius, which is the centre), edges, and the kinds and edge types to filter by.
 *
 * @param {{ edges?: { source_uri: string, target_uri?: string | null, edge_type: string }[], nodes?: string[], titles?: Record<string, string>, truncated?: boolean }} walk
 * @param {string | null} centerRef
 * @returns {import("./types").Graph}
 */
export function graph(walk, centerRef) {
  // An edge with no target (a link to nothing) has nowhere to be drawn.
  const edges = (walk.edges || []).flatMap((e) => (e.target_uri ? [{ from: e.source_uri, to: e.target_uri, type: e.edge_type }] : []));
  /** @type {Map<string, number>} */
  const degree = new Map();
  for (const e of edges) for (const end of [e.from, e.to]) degree.set(end, (degree.get(end) || 0) + 1);
  const top = Math.max(1, ...degree.values());
  const nodes = (walk.nodes || []).map((uri) => {
    const ref = refOf(uri);
    const d = degree.get(uri) || 0;
    return {
      uri,
      ref,
      kind: /** @type {string} */ (ref.split("/")[0]),
      title: walk.titles?.[uri] || ref.split("/").slice(1).join("/"),
      degree: d,
      radius: RADIUS.min + ((RADIUS.max - RADIUS.min) * Math.sqrt(d / top)),
      center: ref === centerRef,
    };
  });
  return {
    nodes,
    edges,
    kinds: [...new Set(nodes.map((n) => n.kind))].sort(),
    edgeTypes: [...new Set(edges.map((e) => e.type))].sort(),
    truncated: Boolean(walk.truncated),
  };
}

/** The graph with `hidden.kinds` and `hidden.edges` taken out: the centre stays, and so does only what an edge still reaches.
 * A graph with no centre (the whole-vault one) has nothing to reach from: it keeps every node of a shown kind, linked or not.
 *
 * @param {import("./types").Graph} g
 * @param {{ kinds?: string[], edges?: string[] }} hidden
 * @returns {import("./types").Graph}
 */
export function visible(g, hidden) {
  const noKind = new Set(hidden.kinds || []);
  const noEdge = new Set(hidden.edges || []);
  const kept = new Set(g.nodes.filter((n) => n.center || !noKind.has(n.kind)).map((n) => n.uri));
  const edges = g.edges.filter((e) => !noEdge.has(e.type) && kept.has(e.from) && kept.has(e.to));
  if (!g.nodes.some((n) => n.center)) return { ...g, nodes: g.nodes.filter((n) => kept.has(n.uri)), edges };
  const reached = new Set(g.nodes.filter((n) => n.center).map((n) => n.uri));
  let grew = true;
  while (grew) {
    grew = false;
    for (const e of edges) {
      if (reached.has(e.from) !== reached.has(e.to)) {
        reached.add(e.from).add(e.to);
        grew = true;
      }
    }
  }
  return { ...g, nodes: g.nodes.filter((n) => reached.has(n.uri)), edges: edges.filter((e) => reached.has(e.from) && reached.has(e.to)) };
}

/**
 * A force layout run to rest: nodes repel, edges pull, the centre is held in the middle. Deterministic: a ring to start from.
 *
 * @param {import("./types").Layout} g
 * @param {import("./types").Size} size
 * @param {number} rounds
 * @param {number} margin
 * @returns {import("./types").Positions}
 */
export function settle(g, { width, height }, rounds = 200, margin = 8) {
  const n = g.nodes.length;
  const at = new Map();
  g.nodes.forEach((node, i) => {
    const a = (2 * Math.PI * i) / Math.max(1, n);
    const r = node.center ? 0 : Math.min(width, height) * 0.35;
    at.set(node.uri, { x: width / 2 + r * Math.cos(a), y: height / 2 + r * Math.sin(a), vx: 0, vy: 0, center: node.center });
  });
  const list = [...at.values()];
  const keys = [...at.keys()];
  const ideal = Math.sqrt((width * height) / Math.max(1, n)) * 0.6;
  const reach = ideal * 3;
  for (let round = 0; round < rounds; round += 1) {
    const heat = 1 - round / rounds;
    for (let i = 0; i < n; i += 1) {
      for (let j = i + 1; j < n; j += 1) {
        let dx = list[i].x - list[j].x;
        let dy = list[i].y - list[j].y;
        let d2 = dx * dx + dy * dy;
        if (d2 < 0.01) { dx = (i % 7) - 3 || 1; dy = (j % 5) - 2 || 1; d2 = dx * dx + dy * dy; }
        if (d2 > reach * reach) continue; // a push only reaches a few spacings, or hundreds of spokes shove each other to the wall
        const push = (ideal * ideal) / d2;
        list[i].vx += dx * push; list[i].vy += dy * push;
        list[j].vx -= dx * push; list[j].vy -= dy * push;
      }
    }
    for (const e of g.edges) {
      const a = at.get(e.from);
      const b = at.get(e.to);
      if (!a || !b) continue;
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const d = Math.sqrt(dx * dx + dy * dy) || 1;
      const pull = (d - ideal) / d * 0.08;
      a.vx += dx * pull; a.vy += dy * pull;
      b.vx -= dx * pull; b.vy -= dy * pull;
    }
    for (const p of list) {
      p.vx += (width / 2 - p.x) * 0.08;
      p.vy += (height / 2 - p.y) * 0.08;
      const speed = Math.sqrt(p.vx * p.vx + p.vy * p.vy) || 1;
      const step = Math.min(speed, ideal * 0.3 * heat + 0.5) / speed;
      p.x = p.center ? width / 2 : Math.min(width - margin, Math.max(margin, p.x + p.vx * step));
      p.y = p.center ? height / 2 : Math.min(height - margin, Math.max(margin, p.y + p.vy * step));
      p.vx = 0; p.vy = 0;
    }
  }
  return Object.fromEntries(keys.map((uri, i) => [uri, [list[i].x, list[i].y]]));
}

/**
 * The uri of the node drawn under the point (x, y), the nearest when circles overlap, else null.
 *
 * @param {{ nodes: Pick<import("./types").GNode, "uri" | "radius">[] }} g
 * @param {import("./types").Positions} positions
 * @param {number} x
 * @param {number} y
 * @returns {string | null}
 */
export function pick(g, positions, x, y) {
  let best = null;
  let bestDistance = Infinity;
  for (const node of g.nodes) {
    const p = positions[node.uri];
    if (!p) continue;
    const d = Math.hypot(p[0] - x, p[1] - y);
    if (d <= node.radius + 3 && d < bestDistance) { best = node.uri; bestDistance = d; }
  }
  return best;
}

/**
 * A title cut to what fits beside a node (`max` letters), ending in an ellipsis when cut.
 *
 * @param {string} title
 * @param {number} max
 * @returns {string}
 */
export const shortTitle = (title, max = 22) => (title.length > max ? `${title.slice(0, max - 1).trimEnd()}…` : title);

/** The uris whose names are drawn: the centre first, then the most linked, at most `limit`, and a name is skipped when it
 * would land on one already placed or on another node's circle (a name is about 6 px a letter and 12 px tall, set beside its
 * node; at a zoom of `scale` it takes that much less of the world, so zooming in lets more names show). `reserved` boxes are
 * places no name may cover.
 *
 * @param {{ nodes: Pick<import("./types").GNode, "uri" | "title" | "degree" | "radius" | "center">[] }} g
 * @param {import("./types").Positions} positions
 * @param {number} limit
 * @param {(text: string) => number} widthOf
 * @param {number} scale
 * @param {import("./types").Box[]} reserved
 * @returns {string[]}
 */
export function labelled(g, positions, limit = 6, widthOf = (text) => text.length * 6, scale = 1, reserved = []) {
  const ranked = [...g.nodes].sort((a, b) => Number(b.center) - Number(a.center) || b.degree - a.degree);
  const boxes = [...reserved]; // places already taken, as { x, y, w, h } in the world (a group's name, say)
  /** @type {string[]} */
  const shown = [];
  for (const n of ranked) {
    const p = positions[n.uri];
    if (!p || shown.length >= limit) continue;
    // Names keep their size on screen while the world is zoomed, so in the world a name takes 1/scale of the room.
    const box = { x: p[0] + n.radius + 3 / scale, y: p[1] - 9 / scale, w: (widthOf(shortTitle(n.title)) + 6) / scale, h: 16 / scale };
    const hits = (/** @type {import("./types").Box} */ o) => box.x < o.x + o.w && o.x < box.x + box.w && box.y < o.y + o.h && o.y < box.y + box.h;
    const onNode = g.nodes.some((o) => {
      const q = positions[o.uri];
      return o !== n && q && hits({ x: q[0] - o.radius, y: q[1] - o.radius, w: 2 * o.radius, h: 2 * o.radius });
    });
    if (onNode || boxes.some(hits)) continue;
    boxes.push(box);
    shown.push(n.uri);
  }
  return shown;
}

/** The uris linked to more than a quarter of the graph (and to more than five): a person who decided everything, say. They
 * hold every group together, so a group finder skips them and the canvas draws their edges faint.
 *
 * @param {import("./types").Graph} g
 * @returns {Set<string>}
 */
export function hubsOf(g) {
  const crowd = Math.max(5, g.nodes.length / 4);
  const degree = new Map();
  for (const e of g.edges) for (const end of [e.from, e.to]) degree.set(end, (degree.get(end) || 0) + 1);
  return new Set(g.nodes.filter((n) => (degree.get(n.uri) || 0) > crowd).map((n) => n.uri));
}

/**
 * Groups of nodes that link among themselves, found by label propagation: each node takes the label most of its neighbours
 * hold (ties keep its own label, else the smallest), the least linked first so a bridge node settles last and two clusters
 * it joins stay two, until nothing moves. Deterministic. Groups under `minSize` are
 * dropped, so a loose note belongs to none. `groups` is biggest first, each with its `uris` and `hub` (its most linked
 * member); `of` maps a uri to its group's index.
 *
 * @param {import("./types").Graph} g
 * @param {number} minSize
 * @returns {{ groups: { uris: string[], hub: string }[], of: Record<string, number> }}
 */
export function communities(g, minSize = 3) {
  // A node linked to a quarter of the graph belongs to every group and so to none: letting it vote would fuse the groups.
  const hubs = hubsOf(g);
  const voters = g.nodes.filter((n) => !hubs.has(n.uri));
  /** @type {Map<string, string>} */
  const label = new Map(voters.map((n) => [n.uri, n.uri]));
  /** @type {Map<string, string[]>} */
  const near = new Map(voters.map((n) => [n.uri, []]));
  const labelOf = (/** @type {string} */ uri) => /** @type {string} */ (label.get(uri));
  const nearOf = (/** @type {string} */ uri) => /** @type {string[]} */ (near.get(uri));
  for (const e of g.edges) {
    if (e.from !== e.to && near.has(e.from) && near.has(e.to)) { nearOf(e.from).push(e.to); nearOf(e.to).push(e.from); }
  }
  const order = [...label.keys()].sort((a, b) => nearOf(a).length - nearOf(b).length || (a < b ? -1 : 1));
  for (let round = 0; round < 30; round += 1) {
    let moved = false;
    for (const uri of order) {
      /** @type {Map<string, number>} */
      const votes = new Map();
      for (const other of nearOf(uri)) votes.set(labelOf(other), (votes.get(labelOf(other)) || 0) + 1);
      let best = labelOf(uri);
      let top = 0;
      for (const [name, count] of [...votes].sort((a, b) => (a[0] < b[0] ? -1 : 1))) {
        if (count > top) { best = name; top = count; }
      }
      if ((votes.get(labelOf(uri)) || 0) === top) best = labelOf(uri);
      if (best !== labelOf(uri)) { label.set(uri, best); moved = true; }
    }
    if (!moved) break;
  }
  /** @type {Map<string, import("./types").GNode[]>} */
  const members = new Map();
  for (const n of voters) members.set(labelOf(n.uri), [...(members.get(labelOf(n.uri)) || []), n]);
  const groups = [...members.values()]
    .filter((m) => m.length >= minSize)
    .map((m) => ({ uris: m.map((n) => n.uri), hub: /** @type {import("./types").GNode} */ ([...m].sort((a, b) => b.degree - a.degree || (a.uri < b.uri ? -1 : 1))[0]).uri }))
    .sort((a, b) => b.uris.length - a.uris.length || (a.hub < b.hub ? -1 : 1));
  /** @type {Record<string, number>} */
  const of = {};
  for (const [i, group] of groups.entries()) for (const uri of group.uris) of[uri] = i;
  return { groups, of };
}

/**
 * The convex outline of points [[x, y]], counter-clockwise (Andrew's monotone chain); fewer than three points come back as they are.
 *
 * @param {import("./types").Point[]} points
 * @returns {import("./types").Point[]}
 */
export function hull(points) {
  if (points.length < 3) return points.map((p) => /** @type {import("./types").Point} */ ([...p]));
  const sorted = [...points].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const cross = (/** @type {import("./types").Point} */ o, /** @type {import("./types").Point} */ a, /** @type {import("./types").Point} */ b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const half = (/** @type {import("./types").Point[]} */ list) => {
    /** @type {import("./types").Point[]} */
    const out = [];
    for (const p of list) {
      while (out.length >= 2 && cross(/** @type {import("./types").Point} */ (out[out.length - 2]), /** @type {import("./types").Point} */ (out[out.length - 1]), p) <= 0) out.pop();
      out.push(p);
    }
    out.pop();
    return out;
  };
  return [...half(sorted), ...half([...sorted].reverse())].map((p) => /** @type {import("./types").Point} */ ([...p]));
}

/**
 * A hue (0-359) from an edge type's name: the same type keeps its colour between loads, and no type is named here (ADR 0082).
 *
 * @param {string} type
 * @returns {number}
 */
export function edgeHue(type) {
  let h = 7;
  for (const ch of type) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return Math.round((h * 137.508) % 360) % 360;
}
