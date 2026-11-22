// Tooltips and canvas interaction, shared by every view (no kind names here, ADR 0082).
//
// One floating tooltip serves the whole page: any element with a `title` or `data-tip` shows it on hover or keyboard focus
// (the native `title` is moved into `data-tip` so the two never show at once), and the canvas views call `tip` themselves.

/** @type {HTMLDivElement | null} */
let box = null;

/** @returns {HTMLDivElement} */
function tipBox() {
  if (box) return box;
  box = document.createElement("div");
  box.id = "tip";
  box.setAttribute("role", "tooltip");
  box.hidden = true;
  document.body.append(box);
  return box;
}

/**
 * Show the tooltip near a point (client coordinates). `lines` is an array of strings; the first one is the heading.
 *
 * @param {number} x
 * @param {number} y
 * @param {string[]} lines
 */
export function showTip(x, y, lines) {
  const tip = tipBox();
  tip.replaceChildren(...lines.map((text, i) => Object.assign(document.createElement(i === 0 ? "strong" : "span"), { textContent: text })));
  tip.hidden = false;
  const { width, height } = tip.getBoundingClientRect();
  const left = Math.min(Math.max(8, x + 14), window.innerWidth - width - 8);
  const top = y + 18 + height > window.innerHeight ? Math.max(8, y - height - 12) : y + 18;
  tip.style.left = `${left}px`;
  tip.style.top = `${top}px`;
}

/**
 * @returns {void}
 */
export function hideTip() {
  if (box) box.hidden = true;
}

/** Page-wide: a `title` or `data-tip` on anything shows the tooltip, with the pointer or with keyboard focus. */
export function installTips() {
  const tipLines = (/** @type {HTMLElement} */ holder) => /** @type {string} */ (holder.dataset.tip).split("\n");
  const text = (/** @type {EventTarget | null} */ target) => {
    const holder = target instanceof Element ? /** @type {HTMLElement | null} */ (target.closest("[title], [data-tip]")) : null;
    if (!holder) return null;
    if (holder.hasAttribute("title")) {
      holder.dataset.tip = /** @type {string} */ (holder.getAttribute("title"));
      holder.removeAttribute("title");
    }
    return holder.dataset.tip ? holder : null;
  };
  document.addEventListener("mouseover", (event) => {
    const holder = text(event.target);
    if (holder) showTip(event.clientX, event.clientY, tipLines(holder));
  });
  document.addEventListener("mousemove", (event) => {
    const holder = event.target instanceof Element ? /** @type {HTMLElement | null} */ (event.target.closest("[data-tip]")) : null;
    if (holder && box && !box.hidden) showTip(event.clientX, event.clientY, tipLines(holder));
  });
  document.addEventListener("mouseout", (event) => {
    if (event.target instanceof Element && event.target.closest("[data-tip]")) hideTip();
  });
  document.addEventListener("focusin", (event) => {
    const holder = text(event.target);
    if (holder) {
      const at = holder.getBoundingClientRect();
      showTip(at.left, at.bottom - 12, tipLines(holder));
    }
  });
  document.addEventListener("focusout", hideTip);
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") hideTip(); });
}

/**
 * A pointer's place on a canvas, in the canvas's own pixels.
 *
 * @param {HTMLCanvasElement} canvas
 * @param {{ clientX: number, clientY: number }} event
 * @returns {import("./types").Point}
 */
export function canvasPoint(canvas, event) {
  const at = canvas.getBoundingClientRect();
  return [(event.clientX - at.left) * (canvas.width / at.width), (event.clientY - at.top) * (canvas.height / at.height)];
}

/**
 * Hover, tooltip, drag, pan, zoom and click on a graph canvas. Points reach the callbacks in the world's own coordinates:
 * `camera` ({ k, x, y }, changed in place) says how the world is shown.
 *   find(x, y)          the node uri under a point, or null
 *   describe(uri)       the tooltip lines for a node
 *   hover(uri | null)   the view redraws with that node lit
 *   move(uri, x, y)     a node is dragged to a place
 *   release(uri)        a drag ended
 *   open(uri)           a click (a press that did not move)
 *   changed()           the camera moved (a pan or a zoom by the owner)
 *   reset()             a double click on the background: frame everything again
 * The wheel zooms about the pointer; a drag on the background pans.
 *
 * @param {HTMLCanvasElement} canvas
 * @param {{ camera: import("./types").Camera, find: (x: number, y: number) => string | null, describe: (uri: string) => string[], hover: (uri: string | null) => void, move: (uri: string, x: number, y: number) => void, release: (uri: string) => void, open: (uri: string) => void, changed: () => void, reset: () => void }} handlers
 */
export function graphPointer(canvas, { camera, find, describe, hover, move, release, open, changed, reset }) {
  /** @type {string | null} */
  let over = null;
  /** @type {string | null} */
  let held = null;
  let panning = false;
  let travelled = 0;
  const world = (/** @type {{ clientX: number, clientY: number }} */ event) => toWorld(camera, cssPoint(canvas, event));
  canvas.style.touchAction = "none";
  canvas.addEventListener("pointermove", (event) => {
    if (held) {
      travelled += Math.abs(event.movementX) + Math.abs(event.movementY);
      const [x, y] = world(event);
      move(held, x, y);
      showTip(event.clientX, event.clientY, describe(held));
      return;
    }
    if (panning) {
      camera.x += event.movementX;
      camera.y += event.movementY;
      changed();
      return;
    }
    const uri = find(...world(event));
    canvas.style.cursor = uri ? "pointer" : "grab";
    if (uri !== over) { over = uri; hover(uri); }
    if (uri) showTip(event.clientX, event.clientY, describe(uri)); else hideTip();
  });
  canvas.addEventListener("pointerdown", (event) => {
    const uri = find(...world(event));
    travelled = 0;
    canvas.setPointerCapture(event.pointerId);
    if (uri) held = uri; else panning = true;
    canvas.style.cursor = "grabbing";
  });
  const end = (/** @type {PointerEvent} */ event) => {
    const uri = held;
    held = null;
    panning = false;
    canvas.style.cursor = "grab";
    if (uri) {
      release(uri);
      if (travelled < 4) open(uri);
    }
    if (event.pointerId !== undefined && canvas.hasPointerCapture(event.pointerId)) canvas.releasePointerCapture(event.pointerId);
  };
  canvas.addEventListener("pointerup", end);
  canvas.addEventListener("pointercancel", end);
  canvas.addEventListener("pointerleave", () => { if (!held && !panning) { over = null; hover(null); hideTip(); } });
  canvas.addEventListener("wheel", (event) => {
    event.preventDefault();
    Object.assign(camera, zoomAt(camera, cssPoint(canvas, event), wheelZoom(event)));
    changed();
  }, { passive: false });
  canvas.addEventListener("dblclick", (event) => { if (!find(...world(event))) reset(); });
}

// A camera is { k, x, y }: the world drawn at scale k and shifted by (x, y) screen pixels.
const ZOOM = { min: 0.1, max: 8 };

/**
 * The world point under a screen point.
 *
 * @param {import("./types").Camera} cam
 * @param {import("./types").Point} point
 * @returns {import("./types").Point}
 */
export const toWorld = (cam, [x, y]) => [(x - cam.x) / cam.k, (y - cam.y) / cam.k];

/**
 * The screen point of a world point.
 *
 * @param {import("./types").Camera} cam
 * @param {import("./types").Point} point
 * @returns {import("./types").Point}
 */
export const toScreen = (cam, [x, y]) => [x * cam.k + cam.x, y * cam.k + cam.y];

/**
 * The camera after zooming by `factor` about a screen point: that point stays where it is. Held to the zoom limits.
 *
 * @param {import("./types").Camera} cam
 * @param {import("./types").Point} at
 * @param {number} factor
 * @returns {import("./types").Camera}
 */
export function zoomAt(cam, at, factor) {
  const k = Math.min(ZOOM.max, Math.max(ZOOM.min, cam.k * factor));
  const [wx, wy] = toWorld(cam, at);
  return { k, x: at[0] - wx * k, y: at[1] - wy * k };
}

/**
 * How much one wheel event zooms. A trackpad pinch arrives as a wheel event with `ctrlKey` set and tiny steps (a few units
 * each), so it needs about eight times the gain of a mouse wheel's notches to feel the same; a line-mode wheel (Firefox)
 * counts lines, not pixels.
 *
 * @param {{ ctrlKey: boolean, deltaMode: number, deltaY: number }} event
 * @returns {number}
 */
export function wheelZoom(event) {
  const gain = event.ctrlKey ? 0.015 : event.deltaMode === 1 ? 0.06 : 0.0022;
  return Math.exp(-event.deltaY * gain);
}

/**
 * A pointer's place on a canvas in CSS pixels (the layout's own), whatever the backing store's density.
 *
 * @param {HTMLCanvasElement} canvas
 * @param {{ clientX: number, clientY: number }} event
 * @returns {import("./types").Point}
 */
export function cssPoint(canvas, event) {
  const at = canvas.getBoundingClientRect();
  return [event.clientX - at.left, event.clientY - at.top];
}
