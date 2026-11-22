// The canvas helpers in interact.js that need no DOM: a pointer's place on a canvas drawn at a different size than it is
// shown. Ported from the former tests/ui/test_interact.py.
import { expect, test } from "vitest";
import * as m from "../interact.js";

const point = (c) => m.canvasPoint({ width: c.width, getBoundingClientRect: () => c.box, height: c.height }, { clientX: c.at[0], clientY: c.at[1] });

test("a pointer maps to canvas pixels whatever size the canvas is shown at", () => {
  const shownHalf = { width: 800, height: 400, box: { left: 100, top: 50, width: 400, height: 200 }, at: [300, 150] };
  const sameSize = { width: 400, height: 200, box: { left: 0, top: 0, width: 400, height: 200 }, at: [10, 20] };
  expect([shownHalf, sameSize].map(point)).toEqual([[400, 200], [10, 20]]);
});

test("a screen point maps into the world and back whatever the zoom", () => {
  const cam = { k: 2, x: 100, y: 40 };
  const at = [300, 140];
  expect(m.toWorld(cam, at)).toEqual([100, 50]);
  expect(m.toScreen(cam, m.toWorld(cam, at))).toEqual([300, 140]);
});

test("zooming keeps the point under the pointer still and stays within limits", () => {
  const cam = { k: 1, x: 0, y: 0 };
  const at = [200, 100];
  const n = m.zoomAt(cam, at, 2);
  expect(n.k).toBe(2);
  expect(m.toWorld(n, at)).toEqual([200, 100]);
  expect(m.zoomAt(cam, at, 1e9).k).toBeLessThanOrEqual(8);
  expect(m.zoomAt(cam, at, 1e-9).k).toBeGreaterThanOrEqual(0.1);
});

test("a trackpad pinch zooms faster per unit than a wheel and both zoom in when scrolled up", () => {
  const pinchOut = m.wheelZoom({ deltaY: -4, ctrlKey: true, deltaMode: 0 }); // a pinch out: small steps
  const wheelOut = m.wheelZoom({ deltaY: -4, ctrlKey: false, deltaMode: 0 }); // the same step from a wheel
  const pinchIn = m.wheelZoom({ deltaY: 4, ctrlKey: true, deltaMode: 0 });
  const lines = m.wheelZoom({ deltaY: -3, ctrlKey: false, deltaMode: 1 }); // a wheel counting lines
  expect(pinchOut).toBeGreaterThan(wheelOut);
  expect(wheelOut).toBeGreaterThan(1); // scrolling up (negative) zooms in
  expect(pinchIn).toBeLessThan(1);
  expect(pinchOut).toBeGreaterThan(1.05); // a few pinch events make a visible step
  expect(lines).toBeGreaterThan(1);
});
