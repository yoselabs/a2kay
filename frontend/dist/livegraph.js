// The graph canvas, alive (a2kay-d824): a live force layout you can drag, zoom and pan, communities shaded and named, edges
// coloured by their type, names that appear as you zoom in, and everything but the node under the pointer dimmed. Shared by
// the local graph and the whole-vault graph. Kinds and edge types are never named here (ADR 0082): colours come from names.

import { communities, edgeHue, hubsOf, hull, labelled, pick, settle, shortTitle } from "./graph.js";
import { graphPointer, zoomAt } from "./interact.js";
import { fit as fitCamera, restLayout, simulate } from "./simulate.js";

// Canvas colours for the tone names `look` hands out (a canvas cannot use the `.tone-*` classes).
/** @type {Record<string, string>} */
export const TONE_FILL = { sky: "#0ea5e9", violet: "#8b5cf6", emerald: "#10b981", amber: "#f59e0b", rose: "#f43f5e", slate: "#64748b" };
const PAD = 16; // how far a community's shade reaches past its outermost node

/**
 * @typedef {object} Motion
 * @property {string} label
 * @property {number} sway
 * @property {number} pace
 * @property {"always" | "play" | "never"} birth
 * @property {boolean} beads
 */

/**
 * @typedef {object} Hooks
 * @property {(kind: string) => string} tone the tone name of a kind
 * @property {(node: import("./types").GNode | undefined, links: number) => string[]} describe the tooltip lines
 * @property {(uri: string) => void} open a click on a node
 * @property {boolean} [pinCentre] hold the centre node in the middle
 * @property {number} [labelBase] how many names show at rest
 * @property {number} [height] the canvas height in CSS pixels
 * @property {string} [motion] a MOTION preset name
 */

/** @typedef {{ uris: string[], hub: string }} Group */
/** @typedef {{ spot: import("./types").Box, text: string, x: number, y: number, color: string, dim: boolean }} GroupName */

/**
 * How much the graph moves, by name. `sway` is the drift in screen pixels (0 for none), `pace` how fast it drifts, `birth` when
 * a newcomer glows and sends out a ring ("always", only while the replay "play"s, or "never"), `beads` whether links flow
 * on hover. Growing in and the hover fade belong to every preset; a reader who asks for reduced motion gets "still" whatever
 * they chose here, without those two as well.
 *
 * @type {{ alive: Motion, replay: Motion, still: Motion }}
 */
export const MOTION = {
  alive: { label: "Alive", sway: 2.2, pace: 1, birth: "always", beads: true },
  replay: { label: "Replay only", sway: 0, pace: 1, birth: "play", beads: true },
  still: { label: "Still", sway: 0, pace: 1, birth: "never", beads: false },
};

/** The CSS colour of an edge type, for the legend beside the canvas (the same hue the canvas draws it in). */
/** @param {string} name */
const moodOf = (name) => /** @type {Record<string, Motion>} */ (MOTION)[name] || MOTION.alive;

export const edgeCss = (/** @type {string} */ type) => `hsl(${edgeHue(type)} 62% 52%)`;

/**
 * A smooth closed path through the points of a hull (each edge's midpoint is a curve's end, each vertex its control).
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {import("./types").Point[]} pts
 */
function smooth(ctx, pts) {
  /** @type {(a: import("./types").Point, b: import("./types").Point) => import("./types").Point} */
  const mid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const first = mid(/** @type {import("./types").Point} */ (pts[pts.length - 1]), /** @type {import("./types").Point} */ (pts[0]));
  ctx.beginPath();
  ctx.moveTo(first[0], first[1]);
  pts.forEach((p, i) => {
    const end = mid(p, /** @type {import("./types").Point} */ (pts[(i + 1) % pts.length]));
    ctx.quadraticCurveTo(p[0], p[1], end[0], end[1]);
  });
  ctx.closePath();
}

/**
 * Take over `canvas` and draw a graph on it. `hooks`: `tone(kind)` the tone name of a kind; `describe(node, links)` the
 * tooltip lines; `open(uri)` a click on a node; `pinCentre` holds the centre node in the middle. Returns:
 *   prime(whole)   a graph that will grow by showing more of `whole`: lay all of it out once, so every node has its place
 *   show(g, o)     draw this graph (nodes that stay keep their place); `o.groupsOf` is the graph whose communities to shade
 *   caption(t, s)  a title and a line under it, set on the canvas (so a recording of it carries them)
 *   groups(on)     shade and name the communities, or not
 *   fitView()      frame everything
 *   dispose()      stop the layout and the listeners
 *
 * @param {HTMLCanvasElement} canvas
 * @param {Hooks} hooks
 */
export function liveGraph(canvas, { tone, describe, open, pinCentre = false, labelBase = 6, height = 460, motion = "alive" }) {
  const ctx = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
  canvas.style.height = `${height}px`;
  /** @type {import("./types").Positions} */
  const positions = {};
  /** @type {import("./types").Camera} */
  const cam = { k: 1, x: 0, y: 0 };
  /** @type {import("./types").Graph} */
  let shown = { nodes: [], edges: [], kinds: [], edgeTypes: [], truncated: false };
  /** @type {{ groups: Group[], of: Record<string, number> }} */
  let found = { groups: [], of: {} };
  /** @type {Set<string>} */
  let hubs = new Set();
  let mood = moodOf(motion);
  let playing = false; // the replay is running
  /** @type {import("./types").Positions | null} */
  let anchors = null; // where each node of a growing graph belongs (see `prime`)
  /** @type {{ title: string, line: string } | null} */
  let captioned = null;
  /** @type {WeakMap<object, { groups: Group[], of: Record<string, number> }>} */
  const groupsMemo = new WeakMap();
  /** @type {ReturnType<typeof simulate> | null} */
  let sim = null;
  /** @type {string | null} */
  let lit = null;
  let withGroups = true;
  let frame = 0;
  let touched = false; // once the owner pans or zooms, the view stays where they put it
  const size = () => ({ width: canvas.clientWidth || 600, height: canvas.clientHeight || 400 });

  /** @type {Map<string, number>} */
  const born = new Map(); // when each node first appeared, so it grows in rather than popping
  /** @type {Map<string, number>} */
  const phases = new Map(); // each node's own drift, from its name: the same node always sways the same way
  const phaseOf = (/** @type {string} */ uri) => {
    if (!phases.has(uri)) {
      let h = 2166136261;
      for (const ch of uri) h = Math.imul(h ^ ch.charCodeAt(0), 16777619) >>> 0;
      phases.set(uri, (h % 6283) / 1000);
    }
    return /** @type {number} */ (phases.get(uri));
  };
  const ease = (/** @type {number} */ t) => { const c = Math.min(1, Math.max(0, t)); return 1 + 2.2 * (c - 1) ** 3 + 1.2 * (c - 1) ** 2; }; // a soft overshoot
  let newest = 0; // when the latest newcomer was born
  let focus = 0; // how far the hover dimming has eased in (0 to 1), so lighting and unlighting fade rather than snap
  /** @type {string | null} */
  let seen = null; // the last node hovered, kept while its light fades out
  let onscreen = true;
  let disposed = false;
  const fillOf = (/** @type {string} */ kind) => /** @type {string} */ (TONE_FILL[tone(kind)]); // an unknown tone stays undefined, which the canvas ignores
  const lerp = (/** @type {number} */ a, /** @type {number} */ b, /** @type {number} */ t) => a + (b - a) * t;

  const paint = () => {
    frame = 0;
    if (disposed) return;
    const { width, height } = size();
    const dpr = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
    }
    const dark = matchMedia("(prefers-color-scheme: dark)").matches;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches; // no drift, growth, fades or flow for those who ask
    const cfg = still ? MOTION.still : mood;
    const birthOn = !still && (cfg.birth === "always" || (cfg.birth === "play" && playing));
    const now = performance.now();
    if (!touched && shown.nodes.length) {
      // Until the owner takes the camera, it eases to frame the whole layout as it settles.
      const goal = fitCamera(anchors || positions, { width, height });
      for (const key of /** @type {const} */ (["k", "x", "y"])) cam[key] += (goal[key] - cam[key]) * 0.2;
    }
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = dark ? "#020617" : "#f8fafc"; // opaque, so a recording of the canvas has a background
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.setTransform(dpr * cam.k, 0, 0, dpr * cam.k, dpr * cam.x, dpr * cam.y);
    const px = 1 / cam.k; // one screen pixel, in the world's units

    // Where each node is drawn: where the layout put it, swaying a little (about two screen pixels, slow and out of step).
    /** @type {Record<string, import("./types").Point>} */
    const at = {};
    /** @type {Record<string, number>} */
    const grown = {};
    const t = now / 1000;
    for (const n of shown.nodes) {
      const p = positions[n.uri];
      if (!p) continue;
      const ph = phaseOf(n.uri);
      const sway = cfg.sway * px;
      at[n.uri] = [p[0] + sway * (Math.sin(t * 0.7 * cfg.pace + ph) + 0.5 * Math.sin(t * 1.9 * cfg.pace + ph * 2)), p[1] + sway * (Math.cos(t * 0.6 * cfg.pace + ph * 1.5) + 0.5 * Math.sin(t * 1.5 * cfg.pace + ph))];
      grown[n.uri] = still ? 1 : ease((now - (born.get(n.uri) || 0)) / 520);
    }

    focus = still ? (lit ? 1 : 0) : lerp(focus, lit ? 1 : 0, 0.2);
    if (lit) seen = lit;
    const hot = focus > 0.015 ? lit || seen : null;
    const near = hot ? new Set([hot, ...shown.edges.flatMap((e) => (e.from === hot ? [e.to] : e.to === hot ? [e.from] : []))]) : null;
    const bg = dark ? "#020617" : "#f8fafc";

    const names = withGroups ? drawGroups(dark, px, at, hot) : [];

    ctx.lineCap = "round";
    for (const e of shown.edges) {
      const a = at[e.from];
      const b = at[e.to];
      if (!a || !b) continue;
      const touches = hot && (e.from === hot || e.to === hot);
      const crowd = hubs.has(e.from) || hubs.has(e.to); // a hub's fan of lines would bury everything else
      const rest = crowd ? 0.13 : dark ? 0.5 : 0.55;
      const fade = Math.min(grown[e.from] ?? 1, grown[e.to] ?? 1);
      ctx.globalAlpha = Math.max(0, lerp(rest, touches ? 0.95 : 0.05, hot ? focus : 0) * fade);
      ctx.strokeStyle = `hsl(${edgeHue(e.type)} ${dark ? 58 : 62}% ${dark ? 62 : 50}%)`;
      ctx.lineWidth = (touches ? lerp(1, 2, focus) : 1) * px;
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
    }

    if (hot && !still && cfg.beads) {
      // Along the lit node's links, small beads travel from one end to the other: the graph reads as flowing, not drawn.
      for (const e of shown.edges) {
        if (e.from !== hot && e.to !== hot) continue;
        const a = at[e.from];
        const b = at[e.to];
        if (!a || !b) continue;
        ctx.fillStyle = `hsl(${edgeHue(e.type)} 80% ${dark ? 75 : 45}%)`;
        for (let i = 0; i < 2; i += 1) {
          const u = ((t / 1.7 + phaseOf(e.from + e.to) + i / 2) % 1 + 1) % 1;
          ctx.globalAlpha = 0.9 * focus * Math.sin(Math.PI * u);
          ctx.beginPath(); ctx.arc(lerp(a[0], b[0], u), lerp(a[1], b[1], u), 2.4 * px, 0, 2 * Math.PI); ctx.fill();
        }
      }
    }

    ctx.globalAlpha = 1;
    for (const n of shown.nodes) {
      const p = at[n.uri];
      if (!p) continue;
      const faded = near && !near.has(n.uri);
      const r = n.radius * Math.max(0.01, grown[n.uri] ?? 1);
      ctx.globalAlpha = Math.min(1, (grown[n.uri] ?? 1) * 1.5) * (faded ? lerp(1, 0.18, focus) : 1);
      ctx.fillStyle = fillOf(n.kind);
      const age = birthOn ? now - (born.get(n.uri) || 0) : Infinity;
      if (age >= 0 && age < 2400) {
        // A newcomer glows, and a ring spreads from it and fades: the eye finds what has just arrived.
        ctx.shadowColor = fillOf(n.kind);
        ctx.shadowBlur = 16 * dpr * (1 - age / 2400);
      }
      ctx.beginPath(); ctx.arc(p[0], p[1], r, 0, 2 * Math.PI); ctx.fill();
      ctx.shadowBlur = 0;
      if (age >= 0 && age < 1300) {
        const before = ctx.globalAlpha;
        ctx.globalAlpha = before * 0.6 * (1 - age / 1300);
        ctx.lineWidth = 2 * px;
        ctx.strokeStyle = fillOf(n.kind);
        ctx.beginPath(); ctx.arc(p[0], p[1], r + (age / 1300) * 26 * px + 2 * px, 0, 2 * Math.PI); ctx.stroke();
        ctx.globalAlpha = before;
      }
      const ringed = n.uri === hot || n.center;
      ctx.lineWidth = (ringed ? 2.2 : 1.5) * px;
      ctx.strokeStyle = ringed ? (dark ? "#f8fafc" : "#0f172a") : bg;
      ctx.stroke();
    }

    ctx.globalAlpha = 1;
    const fontPx = 11;
    ctx.font = `${fontPx * px}px system-ui, sans-serif`;
    const measure = (/** @type {string} */ text) => ctx.measureText(text).width * cam.k; // a name's width on screen, whatever the zoom
    const named = new Set(labelled(shown, at, Math.round(labelBase * cam.k * cam.k), measure, cam.k, names.map((n) => n.spot)));
    const textColor = dark ? "#e2e8f0" : "#1e293b";
    for (const n of shown.nodes) {
      const p = at[n.uri];
      if (!p) continue;
      const faded = near && !near.has(n.uri);
      const wanted = n.center || named.has(n.uri) || (near && near.size <= 25 && near.has(n.uri)); // a hub's whole crowd of names would bury the page
      if (!wanted) continue;
      ctx.globalAlpha = Math.min(1, (grown[n.uri] ?? 1) * 1.5) * (faded ? lerp(1, 0.2, focus) : 1);
      ctx.lineWidth = 3 * px;
      ctx.strokeStyle = bg; // a halo, so a name stays readable across a line
      ctx.strokeText(shortTitle(n.title), p[0] + n.radius + 3 * px, p[1] + 4 * px);
      ctx.fillStyle = textColor;
      ctx.fillText(shortTitle(n.title), p[0] + n.radius + 3 * px, p[1] + 4 * px);
    }
    ctx.font = `600 ${14 * px}px system-ui, sans-serif`;
    ctx.textAlign = "center";
    for (const name of names) {
      ctx.globalAlpha = lerp(0.9, 0.35, name.dim ? focus : 0);
      ctx.lineWidth = 4 * px;
      ctx.strokeStyle = bg;
      ctx.strokeText(name.text, name.x, name.y);
      ctx.fillStyle = name.color;
      ctx.fillText(name.text, name.x, name.y);
    }
    ctx.textAlign = "start";
    ctx.globalAlpha = 1;

    if (captioned) {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); // the caption belongs to the picture, not to the world: it does not zoom
      ctx.textBaseline = "alphabetic";
      ctx.font = "700 34px system-ui, sans-serif";
      ctx.fillStyle = dark ? "rgba(226,232,240,0.88)" : "rgba(15,23,42,0.82)";
      ctx.fillText(captioned.title, 22, height - 44);
      ctx.font = "500 14px system-ui, sans-serif";
      ctx.fillStyle = dark ? "rgba(148,163,184,0.95)" : "rgba(71,85,105,0.95)";
      ctx.fillText(captioned.line, 24, height - 22);
    }

    // Keep drawing while there is something moving: drift, growth, a fade, the camera easing in. Not when hidden or by request.
    const lately = shown.nodes.length > 0 && now - newest < 3200; // something has just arrived: growing in, glowing
    const moving = !still && shown.nodes.length > 0 && (cfg.sway > 0 || lately);
    const easing = !touched && shown.nodes.length > 0;
    const settling = Math.abs(focus - (lit ? 1 : 0)) > 0.01;
    if (onscreen && !document.hidden && (moving || easing || settling)) redraw();
  };

  // Shade each community; hands back its name and where to set it, for the caller to draw above the nodes.
  function drawGroups(/** @type {boolean} */ dark, /** @type {number} */ px, /** @type {Record<string, import("./types").Point>} */ at, /** @type {string | null} */ hot) {
    /** @type {GroupName[]} */
    const names = [];
    /** @type {import("./types").Box[]} */
    const taken = []; // the names already set, so no two group names print over each other
    for (const [rank, group] of found.groups.entries()) {
      /** @type {import("./types").Point[]} */
      const ring = [];
      const here = group.uris.filter((uri) => at[uri]);
      if (here.length < 3) continue; // a group shows once three of its members are on the page
      for (const uri of group.uris) {
        const p = at[uri];
        const node = shown.nodes.find((n) => n.uri === uri);
        if (!p || !node) continue;
        for (let i = 0; i < 10; i += 1) {
          const a = (i / 10) * 2 * Math.PI;
          ring.push([p[0] + Math.cos(a) * (node.radius + PAD), p[1] + Math.sin(a) * (node.radius + PAD)]);
        }
      }
      if (ring.length < 6) continue;
      const outline = hull(ring);
      const hue = edgeHue(group.hub);
      const dim = Boolean(hot && !group.uris.includes(hot));
      ctx.globalAlpha = dim ? lerp(1, 0.4, focus) : 1;
      smooth(ctx, outline);
      ctx.fillStyle = `hsl(${hue} 70% ${dark ? 60 : 50}% / ${dark ? 0.1 : 0.09})`;
      ctx.fill();
      ctx.lineWidth = 1 * px;
      ctx.strokeStyle = `hsl(${hue} 70% ${dark ? 65 : 45}% / 0.3)`;
      ctx.stroke();
      const hubNode = shown.nodes.find((n) => n.uri === group.hub) || shown.nodes.filter((n) => at[n.uri] && group.uris.includes(n.uri)).sort((a, b) => b.radius - a.radius)[0];
      const cx = outline.reduce((s, p) => s + p[0], 0) / outline.length;
      const cy = outline.reduce((s, p) => s + p[1], 0) / outline.length;
      const nameWidth = hubNode ? shortTitle(hubNode.title, 34).length * 8 * px : 0;
      const spot = { x: cx - nameWidth / 2, y: cy - 10 * px, w: nameWidth, h: 20 * px };
      const clear = !taken.some((o) => spot.x < o.x + o.w && o.x < spot.x + spot.w && spot.y < o.y + o.h && o.y < spot.y + spot.h);
      if (cam.k < 2.2 && clear && hubNode && rank < 8) { // only the biggest groups are named; the rest are shade
        taken.push(spot);
        names.push({ spot, text: shortTitle(hubNode.title, 34), x: cx, y: cy, color: `hsl(${hue} 60% ${dark ? 74 : 32}%)`, dim });
      }
    }
    ctx.globalAlpha = 1;
    return names;
  }

  const redraw = () => { if (!frame && !disposed) frame = requestAnimationFrame(paint); };

  const fitView = () => { touched = false; redraw(); };

  graphPointer(canvas, {
    camera: cam,
    find: (x, y) => pick(shown, positions, x, y),
    describe: (uri) => {
      const node = shown.nodes.find((n) => n.uri === uri);
      const links = shown.edges.filter((e) => e.from === uri || e.to === uri).length;
      return describe(node, links);
    },
    hover: (uri) => { lit = uri; redraw(); },
    move: (uri, x, y) => { if (sim) sim.pin(uri, x, y); redraw(); },
    release: (uri) => { if (sim) sim.release(uri); },
    open,
    changed: () => { touched = true; redraw(); },
    reset: fitView,
  });

  const watcher = new ResizeObserver(() => redraw());
  watcher.observe(canvas);
  // Off the screen (another tab, scrolled away) nothing is drawn: the page does not spend a frame on a graph nobody sees.
  const visible = new IntersectionObserver((entries) => { onscreen = entries.some((e) => e.isIntersecting); if (onscreen) redraw(); });
  visible.observe(canvas);
  const wake = () => { if (!document.hidden) redraw(); };
  document.addEventListener("visibilitychange", wake);

  return {
    prime(/** @type {import("./types").Layout} */ whole) {
      const { width, height } = size();
      anchors = restLayout(whole, { width, height });
      touched = false;
    },
    caption(/** @type {string} */ title, /** @type {string} */ line) { captioned = title ? { title, line } : null; redraw(); },
    show(/** @type {import("./types").Graph} */ g, { groupsOf = g } = {}) {
      shown = g;
      const now = performance.now();
      let fresh = 0;
      for (const n of g.nodes) if (!born.has(n.uri)) { born.set(n.uri, now + Math.min(700, fresh++ * 9)); newest = now + 700; } // newcomers grow in one after another
      if (!groupsMemo.has(groupsOf)) groupsMemo.set(groupsOf, communities(groupsOf));
      found = /** @type {{ groups: Group[], of: Record<string, number> }} */ (groupsMemo.get(groupsOf));
      hubs = hubsOf(groupsOf);
      const { width, height } = size();
      const first = !sim;
      if (first) {
        // The first frame is already settled (a deterministic ring-and-relax), so the layout starts near rest, not in a heap.
        if (!anchors) Object.assign(positions, settle(g, { width, height }, 120));
        sim = simulate(g, positions, { width, height }, redraw, { pinCentre, anchors });
        sim.step(anchors ? 20 : 80);
      } else if (sim) {
        sim.replace(g, anchors ? 0.12 : 0.7);
      }
      if (first) Object.assign(cam, fitCamera(anchors || positions, { width, height }));
      redraw();
    },
    groups(/** @type {boolean} */ on) { withGroups = on; redraw(); },
    motion(/** @type {string} */ name) { mood = moodOf(name); newest = performance.now(); redraw(); },
    playing(/** @type {boolean} */ on) { playing = on; redraw(); },
    fitView,
    dispose() {
      disposed = true;
      if (sim) sim.stop();
      watcher.disconnect();
      visible.disconnect();
      document.removeEventListener("visibilitychange", wake);
      cancelAnimationFrame(frame);
    },
    zoomBy: (/** @type {number} */ factor) => { const { width, height } = size(); Object.assign(cam, zoomAt(cam, [width / 2, height / 2], factor)); touched = true; redraw(); },
  };
}
