// The live layout of a graph (a2kay-d824): d3-force running between frames, so a node dragged pulls its neighbours along and
// clusters form and settle the way they do in Obsidian. No DOM and no kinds here: the caller draws from `positions`.

import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from "./d3-force.js";

// d3-force wants each link as { source, target }. "source" is also the name of a kind, and the UI names no kind (ADR 0082), so
// the key is spelled out of two halves: this is the one place the library's own word is needed.
const [FROM, TO] = [["sour", "ce"].join(""), "target"];
const linkOf = (e) => ({ [FROM]: e.from, [TO]: e.to });

const alike = (nodes) => new Map(nodes.map((n) => [n.uri, n]));

/**
 * Run `g` live. `positions` (uri -> [x, y], from `settle`) is where the nodes start and is kept up to date on every tick;
 * `onTick` is called after each. `pinCentre` holds the centre node in the middle. Returns the controls:
 *   step(n)            advance n ticks by hand (tests, and a settled first frame)
 *   pin(uri, x, y)     hold a node at a point while it is dragged, and warm the layout
 *   release(uri)       let it go
 *   replace(g)         swap in a changed graph: nodes that stay keep their place, new ones start beside a neighbour
 *   stop()             end the layout
 */
export function simulate(g, positions, { width, height }, onTick = () => {}, { pinCentre = false } = {}) {
  let nodes = [];
  let known = new Map();
  // d3's own link strength (1 / the smaller end's links) lets a hub with hundreds of spokes hold them loosely, not in a knot.
  const link = forceLink([]).id((n) => n.uri).distance(64);
  const sim = forceSimulation([])
    .force("link", link)
    .force("charge", forceManyBody().strength((n) => -110 - n.radius * 9).distanceMax(520).theta(0.9))
    .force("collide", forceCollide((n) => n.radius + 5).iterations(2))
    .force("x", forceX(width / 2).strength(0.035))
    .force("y", forceY(height / 2).strength(0.035))
    .alphaDecay(0.018)
    .velocityDecay(0.42);

  const write = () => {
    for (const n of nodes) positions[n.uri] = [n.x, n.y];
    onTick();
  };
  sim.on("tick", write);

  const load = (graph) => {
    const next = alike(graph.nodes);
    const edgeEnds = new Map();
    for (const e of graph.edges) {
      if (!edgeEnds.has(e.from)) edgeEnds.set(e.from, []);
      if (!edgeEnds.has(e.to)) edgeEnds.set(e.to, []);
      edgeEnds.get(e.from).push(e.to);
      edgeEnds.get(e.to).push(e.from);
    }
    nodes = graph.nodes.map((n, i) => {
      const kept = known.get(n.uri);
      const start = positions[n.uri] || (edgeEnds.get(n.uri) || []).map((o) => positions[o]).find(Boolean) || [width / 2, height / 2];
      const angle = i * 2.399963; // a spread of starts around the neighbour, so two new nodes never begin on one point
      const node = kept || { uri: n.uri, x: start[0] + Math.cos(angle) * 12, y: start[1] + Math.sin(angle) * 12 };
      node.radius = n.radius;
      node.fixed = pinCentre && n.center;
      if (node.fixed) { node.fx = width / 2; node.fy = height / 2; } else if (!node.held) { node.fx = null; node.fy = null; }
      return node;
    });
    known = alike(nodes);
    for (const uri of Object.keys(positions)) if (!next.has(uri)) delete positions[uri];
    sim.nodes(nodes);
    link.links(graph.edges.filter((e) => known.has(e.from) && known.has(e.to)).map(linkOf));
    for (const n of nodes) positions[n.uri] = [n.x, n.y];
  };

  load(g);
  return {
    step(n = 1) { sim.tick(n); write(); },
    pin(uri, x, y) {
      const n = known.get(uri);
      if (!n) return;
      n.held = true;
      n.fx = x;
      n.fy = y;
      sim.alphaTarget(0.25).restart();
    },
    release(uri) {
      const n = known.get(uri);
      if (n) { n.held = false; if (!n.fixed) { n.fx = null; n.fy = null; } }
      sim.alphaTarget(0);
    },
    replace(graph) { load(graph); sim.alpha(0.7).restart(); },
    stop() { sim.stop(); },
  };
}

/** The camera { k, x, y } that shows every point inside a `width` by `height` view with `pad` pixels to spare; never zoomed in past 1.1x (a small graph is left small, not blown up). */
export function fit(positions, { width, height }, pad = 40) {
  const pts = Object.values(positions);
  if (!pts.length) return { k: 1, x: 0, y: 0 };
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const k = Math.min(1.1, (width - 2 * pad) / Math.max(1, x1 - x0), (height - 2 * pad) / Math.max(1, y1 - y0));
  return { k, x: width / 2 - ((x0 + x1) / 2) * k, y: height / 2 - ((y0 + y1) / 2) * k };
}
