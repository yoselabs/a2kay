// The local graph (a2kay-d824.4): one entity's neighbourhood from `graph_walk`, as plain data. Kinds are read from each
// uri and never named (ADR 0082), so a kind the UI has never seen is drawn like any other. No DOM here: app.js draws.

const refOf = (uri) => uri.replace(/^kay:\/\/entity\//, "");
const RADIUS = { min: 5, max: 16 };

/** A walk as nodes (title, kind, degree, radius, which is the centre), edges, and the kinds and edge types to filter by. */
export function graph(walk, centerRef) {
  const edges = (walk.edges || []).map((e) => ({ from: e.source_uri, to: e.target_uri, type: e.edge_type }));
  const degree = new Map();
  for (const e of edges) for (const end of [e.from, e.to]) degree.set(end, (degree.get(end) || 0) + 1);
  const top = Math.max(1, ...degree.values());
  const nodes = (walk.nodes || []).map((uri) => {
    const ref = refOf(uri);
    const d = degree.get(uri) || 0;
    return {
      uri,
      ref,
      kind: ref.split("/")[0],
      title: (walk.titles || {})[uri] || ref.split("/").slice(1).join("/"),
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

/** The graph with `hidden.kinds` and `hidden.edges` taken out: the centre stays, and so does only what an edge still reaches. */
export function visible(g, hidden) {
  const noKind = new Set(hidden.kinds || []);
  const noEdge = new Set(hidden.edges || []);
  const kept = new Set(g.nodes.filter((n) => n.center || !noKind.has(n.kind)).map((n) => n.uri));
  const edges = g.edges.filter((e) => !noEdge.has(e.type) && kept.has(e.from) && kept.has(e.to));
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

/** A force layout run to rest: nodes repel, edges pull, the centre is held in the middle. Deterministic: a ring to start from. */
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

/** The uri of the node drawn under the point (x, y), the nearest when circles overlap, else null. */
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

/** A title cut to what fits beside a node, ending in an ellipsis when cut. */
export const shortTitle = (title) => (title.length > 22 ? `${title.slice(0, 21).trimEnd()}…` : title);

/** The uris whose names are drawn: the centre first, then the most linked, at most `limit`, and a name is skipped when it
 * would land on one already placed or on another node's circle (a name is about 6 px a letter and 12 px tall, set beside its node). */
export function labelled(g, positions, limit = 6, widthOf = (text) => text.length * 6) {
  const ranked = [...g.nodes].sort((a, b) => Number(b.center) - Number(a.center) || b.degree - a.degree);
  const boxes = [];
  const shown = [];
  for (const n of ranked) {
    const p = positions[n.uri];
    if (!p || shown.length >= limit) continue;
    const box = { x: p[0] + n.radius + 3, y: p[1] - 9, w: widthOf(shortTitle(n.title)) + 6, h: 16 };
    const hits = (o) => box.x < o.x + o.w && o.x < box.x + box.w && box.y < o.y + o.h && o.y < box.y + box.h;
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
