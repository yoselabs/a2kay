// Tooltips and canvas interaction, shared by every view (no kind names here, ADR 0082).
//
// One floating tooltip serves the whole page: any element with a `title` or `data-tip` shows it on hover or keyboard focus
// (the native `title` is moved into `data-tip` so the two never show at once), and the canvas views call `tip` themselves.

let box = null;

function tipBox() {
  if (box) return box;
  box = document.createElement("div");
  box.id = "tip";
  box.setAttribute("role", "tooltip");
  box.hidden = true;
  document.body.append(box);
  return box;
}

/** Show the tooltip near a point (client coordinates). `lines` is an array of strings; the first one is the heading. */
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

export function hideTip() {
  if (box) box.hidden = true;
}

/** Page-wide: a `title` or `data-tip` on anything shows the tooltip, with the pointer or with keyboard focus. */
export function installTips() {
  const text = (target) => {
    const holder = target instanceof Element ? target.closest("[title], [data-tip]") : null;
    if (!holder) return null;
    if (holder.hasAttribute("title")) {
      holder.dataset.tip = holder.getAttribute("title");
      holder.removeAttribute("title");
    }
    return holder.dataset.tip ? holder : null;
  };
  document.addEventListener("mouseover", (event) => {
    const holder = text(event.target);
    if (holder) showTip(event.clientX, event.clientY, holder.dataset.tip.split("\n"));
  });
  document.addEventListener("mousemove", (event) => {
    const holder = event.target instanceof Element ? event.target.closest("[data-tip]") : null;
    if (holder && box && !box.hidden) showTip(event.clientX, event.clientY, holder.dataset.tip.split("\n"));
  });
  document.addEventListener("mouseout", (event) => {
    if (event.target instanceof Element && event.target.closest("[data-tip]")) hideTip();
  });
  document.addEventListener("focusin", (event) => {
    const holder = text(event.target);
    if (holder) {
      const at = holder.getBoundingClientRect();
      showTip(at.left, at.bottom - 12, holder.dataset.tip.split("\n"));
    }
  });
  document.addEventListener("focusout", hideTip);
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") hideTip(); });
}

/** A pointer's place on a canvas, in the canvas's own pixels. */
export function canvasPoint(canvas, event) {
  const at = canvas.getBoundingClientRect();
  return [(event.clientX - at.left) * (canvas.width / at.width), (event.clientY - at.top) * (canvas.height / at.height)];
}

/**
 * Hover, tooltip, drag and click on a graph canvas.
 *   find(x, y)          the node uri under a point, or null
 *   describe(uri)       the tooltip lines for a node
 *   hover(uri | null)   the view redraws with that node lit
 *   move(uri, x, y)     the view puts the node at a new place and redraws
 *   open(uri)           a click (a press that did not move)
 */
export function graphPointer(canvas, { find, describe, hover, move, open }) {
  let over = null;
  let held = null;
  let travelled = 0;
  canvas.style.touchAction = "none";
  canvas.addEventListener("pointermove", (event) => {
    const [x, y] = canvasPoint(canvas, event);
    if (held) {
      travelled += Math.abs(event.movementX) + Math.abs(event.movementY);
      move(held, x, y);
      showTip(event.clientX, event.clientY, describe(held));
      return;
    }
    const uri = find(x, y);
    canvas.style.cursor = uri ? "pointer" : "default";
    if (uri !== over) { over = uri; hover(uri); }
    if (uri) showTip(event.clientX, event.clientY, describe(uri)); else hideTip();
  });
  canvas.addEventListener("pointerdown", (event) => {
    const uri = find(...canvasPoint(canvas, event));
    if (!uri) return;
    held = uri;
    travelled = 0;
    canvas.setPointerCapture(event.pointerId);
    canvas.style.cursor = "grabbing";
  });
  const release = (event) => {
    if (!held) return;
    const uri = held;
    held = null;
    canvas.style.cursor = "pointer";
    if (travelled < 4) open(uri);
    if (event.pointerId !== undefined && canvas.hasPointerCapture(event.pointerId)) canvas.releasePointerCapture(event.pointerId);
  };
  canvas.addEventListener("pointerup", release);
  canvas.addEventListener("pointercancel", release);
  canvas.addEventListener("pointerleave", () => { if (!held) { over = null; hover(null); hideTip(); } });
}
