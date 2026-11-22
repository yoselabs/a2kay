// The live graph canvas (livegraph.js, a2kay-d824): drawn here on a recording stand-in for a canvas, with the animation clock
// stepped by hand. What is asserted is what the page puts on the canvas and what its controls do: a dot per node, a name for
// the centre, the shade and names of communities, the caption, the three motion presets, and a click that opens a node.
// No kind or edge type is named: colours come from the names (ADR 0082).
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { edgeHue, graph } from "../graph.js";
import { MOTION, TONE_FILL, edgeCss, liveGraph } from "../livegraph.js";
import { twoClusters } from "./fixtures.js";

let frames;
let motionQuery;

/** A 2d context that records what is drawn: every call as [name, ...args], and fills as they are set. */
function context() {
  const log = [];
  const target = {};
  return new Proxy(target, {
    get: (_t, key) => {
      if (key === "log") return log;
      if (key === "measureText") return (text) => ({ width: String(text).length * 6 });
      if (key in target) return target[key];
      return (...args) => log.push([key, ...args]);
    },
    set: (_t, key, value) => {
      target[key] = value;
      log.push([`set ${key}`, value]);
      return true;
    },
  });
}

function canvasStub() {
  const listeners = {};
  const ctx = context();
  return {
    ctx,
    listeners,
    width: 0,
    height: 0,
    clientWidth: 600,
    clientHeight: 400,
    style: {},
    getContext: () => ctx,
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 600, height: 400 }),
    addEventListener: (name, fn) => (listeners[name] = fn),
    setPointerCapture() {},
    hasPointerCapture: () => false,
    releasePointerCapture() {},
  };
}

/** Run the queued animation frames, each at the next 16 ms of the clock. */
function flush(count = 1) {
  for (let i = 0; i < count; i += 1) {
    const due = frames.splice(0);
    vi.advanceTimersByTime(16);
    for (const fn of due) fn();
  }
}

const options = (over = {}) => ({ tone: () => "sky", describe: (node, links) => [node?.title ?? "", `${links}`], open: vi.fn(), ...over });
const calls = (canvas, name) => canvas.ctx.log.filter((c) => c[0] === name);

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date", "performance"] });
  frames = [];
  motionQuery = { "(prefers-reduced-motion: reduce)": false, "(prefers-color-scheme: dark)": false };
  vi.stubGlobal("window", { devicePixelRatio: 1, innerWidth: 1000, innerHeight: 800 });
  vi.stubGlobal("matchMedia", (query) => ({ matches: Boolean(motionQuery[query]) }));
  vi.stubGlobal("requestAnimationFrame", (fn) => frames.push(fn));
  vi.stubGlobal("cancelAnimationFrame", () => frames.splice(0));
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("IntersectionObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("document", { hidden: false, addEventListener() {}, removeEventListener() {}, createElement: () => ({ setAttribute() {}, replaceChildren() {}, getBoundingClientRect: () => ({ width: 10, height: 10 }), style: {} }), body: { append() {} } });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("the constants: a colour per tone, three motion presets, and an edge colour that is the hue the canvas draws", () => {
  expect(Object.keys(TONE_FILL).sort()).toEqual(["amber", "emerald", "rose", "sky", "slate", "violet"]);
  expect(Object.values(TONE_FILL).every((c) => /^#[0-9a-f]{6}$/.test(c))).toBe(true);
  expect(Object.keys(MOTION)).toEqual(["alive", "replay", "still"]);
  expect(MOTION.still.sway).toBe(0);
  expect(MOTION.still.beads).toBe(false);
  expect(MOTION.replay.birth).toBe("play");
  expect(MOTION).toEqual({
    alive: { label: "Alive", sway: 2.2, pace: 1, birth: "always", beads: true },
    replay: { label: "Replay only", sway: 0, pace: 1, birth: "play", beads: true },
    still: { label: "Still", sway: 0, pace: 1, birth: "never", beads: false },
  });
  expect(edgeCss("mention")).toBe(`hsl(${edgeHue("mention")} 62% 52%)`);
  expect(edgeCss("mention")).toBe(edgeCss("mention"));
  expect(edgeCss("mention")).not.toBe(edgeCss("parent"));
});

test("showing a graph draws a dot for every node and the centre's name", () => {
  const canvas = canvasStub();
  const live = liveGraph(canvas, options());
  const g = graph(twoClusters(), "note/a1");
  live.show(g);
  flush(3);
  expect(canvas.style.height).toBe("460px");
  expect(calls(canvas, "arc").length).toBeGreaterThanOrEqual(g.nodes.length);
  expect(calls(canvas, "fillText").length).toBeGreaterThanOrEqual(1); // at least the centre's name
  expect(canvas.ctx.log.some((c) => c[0] === "set fillStyle" && c[1] === TONE_FILL.sky)).toBe(true);
  live.dispose();
});

test("a canvas is backed at the screen's density", () => {
  vi.stubGlobal("window", { devicePixelRatio: 2 });
  const canvas = canvasStub();
  const live = liveGraph(canvas, options());
  live.show(graph(twoClusters(), null));
  flush();
  expect([canvas.width, canvas.height]).toEqual([1200, 800]);
  live.dispose();
});

test("the shade of communities is drawn only while groups are on", () => {
  const canvas = canvasStub();
  const live = liveGraph(canvas, options());
  live.show(graph(twoClusters(), null));
  flush(2);
  expect(calls(canvas, "quadraticCurveTo").length).toBeGreaterThan(0); // a smooth outline per community
  canvas.ctx.log.length = 0;
  live.groups(false);
  flush(2);
  expect(calls(canvas, "quadraticCurveTo")).toEqual([]);
  live.dispose();
});

test("a caption is set on the canvas itself, so a recording of it carries the words", () => {
  const canvas = canvasStub();
  const live = liveGraph(canvas, options());
  live.show(graph(twoClusters(), null));
  live.caption("July 2026", "7 notes");
  flush(2);
  const said = calls(canvas, "fillText").map((c) => c[1]);
  expect(said).toContain("July 2026");
  expect(said).toContain("7 notes");
  canvas.ctx.log.length = 0;
  live.caption(null);
  flush(2);
  expect(calls(canvas, "fillText").map((c) => c[1])).not.toContain("July 2026");
  live.dispose();
});

test("a reader who asks for reduced motion gets a still graph that stops drawing once it is drawn", () => {
  motionQuery["(prefers-reduced-motion: reduce)"] = true;
  const canvas = canvasStub();
  const live = liveGraph(canvas, options({ motion: "alive" }));
  live.show(graph(twoClusters(), null));
  live.zoomBy(1); // the owner has taken the camera, so it no longer eases to frame the layout
  flush(40);
  expect(frames).toEqual([]); // nothing moves, so nothing asks for another frame
  live.dispose();
});

test("the alive preset keeps drawing for its drift, the still one does not once the camera has settled", () => {
  const alive = canvasStub();
  const a = liveGraph(alive, options({ motion: "alive" }));
  a.show(graph(twoClusters(), null));
  flush(200);
  expect(frames.length).toBeGreaterThan(0);
  a.dispose();
  const still = canvasStub();
  const s = liveGraph(still, options({ motion: "still" }));
  s.show(graph(twoClusters(), null));
  s.zoomBy(1); // the owner has taken the camera
  flush(400);
  expect(frames).toEqual([]);
  s.dispose();
});

test("a click on a node opens it and a drag that moved does not", () => {
  const canvas = canvasStub();
  const hooks = options();
  const live = liveGraph(canvas, hooks);
  const g = graph(twoClusters(), null);
  live.show(g);
  flush(3);
  // Find a node on screen by asking the canvas where its dots were drawn: the first arc is a node of the graph.
  const [, x, y] = calls(canvas, "arc")[0];
  const world = canvas.ctx.log.filter((c) => c[0] === "setTransform").at(-1);
  const [, scale, , , , tx, ty] = world.length === 7 ? world : [0, 1, 0, 0, 1, 0, 0];
  const at = { clientX: x * scale + tx, clientY: y * scale + ty, pointerId: 1, movementX: 0, movementY: 0 };
  canvas.listeners.pointerdown(at);
  canvas.listeners.pointerup(at);
  expect(hooks.open).toHaveBeenCalledTimes(1);
  expect(g.nodes.map((n) => n.uri)).toContain(hooks.open.mock.calls[0][0]);
  hooks.open.mockClear();
  canvas.listeners.pointerdown(at);
  canvas.listeners.pointermove({ ...at, movementX: 30, movementY: 30 });
  canvas.listeners.pointerup(at);
  expect(hooks.open).not.toHaveBeenCalled();
  live.dispose();
});

test("zooming by a factor keeps the camera within limits and fitting frames everything again", () => {
  const canvas = canvasStub();
  const live = liveGraph(canvas, options());
  live.show(graph(twoClusters(), null));
  live.zoomBy(1e9);
  flush(2);
  const scales = canvas.ctx.log.filter((c) => c[0] === "setTransform" && c[1] > 1).map((c) => c[1]);
  expect(Math.max(...scales)).toBeLessThanOrEqual(8);
  live.fitView();
  flush(2);
  live.dispose();
});

test("a graph that grows keeps the places of the nodes that stay, and priming lays out the whole first", () => {
  const canvas = canvasStub();
  const live = liveGraph(canvas, options());
  const whole = graph(twoClusters(), null);
  live.prime(whole);
  const head = whole.nodes.slice(0, 4);
  const has = (u) => head.some((n) => n.uri === u);
  live.show({ ...whole, nodes: head, edges: whole.edges.filter((e) => has(e.from) && has(e.to)) });
  flush(2);
  live.show(whole, { groupsOf: whole });
  live.playing(true);
  live.motion("replay");
  flush(3);
  expect(calls(canvas, "arc").length).toBeGreaterThan(head.length);
  live.dispose();
});

test("after dispose nothing is drawn again", () => {
  const canvas = canvasStub();
  const live = liveGraph(canvas, options());
  live.show(graph(twoClusters(), null));
  live.dispose();
  canvas.ctx.log.length = 0;
  flush(5);
  expect(canvas.ctx.log).toEqual([]);
});

test("the tooltip lines come from the hook with the node and its link count", () => {
  const canvas = canvasStub();
  const describe = vi.fn(() => ["Title", "kind"]);
  const live = liveGraph(canvas, options({ describe }));
  live.show(graph(twoClusters(), null));
  flush(3);
  const [, x, y] = calls(canvas, "arc")[0];
  const world = canvas.ctx.log.filter((c) => c[0] === "setTransform").at(-1);
  canvas.listeners.pointermove({ clientX: x * world[1] + world[5], clientY: y * world[1] + world[6], movementX: 0, movementY: 0 });
  expect(describe).toHaveBeenCalled();
  const [node, links] = describe.mock.calls[0];
  expect(node.uri.startsWith("kay://entity/note/")).toBe(true);
  expect(links).toBeGreaterThanOrEqual(0);
  live.dispose();
});

/** Hover the first node drawn and count the bead fills (the only fills lit at 80% lightness) painted while it is lit. */
function beadsOnHover(canvas, live) {
  live.show(graph(twoClusters(), null));
  flush(3);
  const [, x, y] = calls(canvas, "arc")[0];
  const world = canvas.ctx.log.filter((c) => c[0] === "setTransform").at(-1);
  const [, scale, , , , tx, ty] = world;
  canvas.ctx.log.length = 0;
  canvas.listeners.pointermove({ clientX: x * scale + tx, clientY: y * scale + ty, movementX: 0, movementY: 0 });
  flush(10);
  return calls(canvas, "set fillStyle").filter((c) => String(c[1]).includes(" 80% ")).length;
}

test("links flow with beads while a node is lit, in the presets that ask for it and never for a reader who wants no motion", () => {
  const flowing = (motion, reduce = false) => {
    motionQuery["(prefers-reduced-motion: reduce)"] = reduce;
    const canvas = canvasStub();
    const live = liveGraph(canvas, options({ motion }));
    const beads = beadsOnHover(canvas, live);
    live.dispose();
    return beads;
  };
  expect(flowing("alive")).toBeGreaterThan(0);
  expect(flowing("replay")).toBeGreaterThan(0);
  expect(flowing("still")).toBe(0);
  expect(flowing("alive", true)).toBe(0);
});

test("switching the motion by name takes effect, and an unknown name falls back to alive", () => {
  const canvas = canvasStub();
  const live = liveGraph(canvas, options({ motion: "still" }));
  live.motion("nonsense");
  expect(beadsOnHover(canvas, live)).toBeGreaterThan(0);
  live.motion("still");
  canvas.ctx.log.length = 0;
  flush(10);
  expect(calls(canvas, "set fillStyle").filter((c) => String(c[1]).includes(" 80% "))).toEqual([]);
  live.dispose();
});
