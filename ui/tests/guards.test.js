// The UI's own scripts keep ADR 0078 item 6: a page's text is built as text nodes, never as HTML, and a vendored library says
// how it was built. Ported from the source guards of tests/ui/test_app.py (ADR 0082's kind-name guard stays in Python until the
// kinds contract guard moves here, a2kay-bde0.8).
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test } from "vitest";

const ui = fileURLToPath(new URL("..", import.meta.url));
const VENDORED = new Set(["markdown-it.js", "d3-force.js"]);
const HTML_SINKS = ["innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "DOMParser", "createContextualFragment", "srcdoc"];
const read = (name) => readFileSync(ui + name, "utf8");
const scripts = readdirSync(ui).filter((f) => f.endsWith(".js") && f !== "vitest.config.js" && !VENDORED.has(f)).sort();

test("the guard has scripts to guard", () => {
  expect(scripts).toContain("app.js");
  expect(scripts.length).toBeGreaterThan(10);
});

test.each(scripts)("a script has no way to put markup in the page: %s", (script) => {
  expect(HTML_SINKS.filter((sink) => read(script).includes(sink))).toEqual([]);
});

test("the guard sees a sink when one is there", () => {
  expect(HTML_SINKS.filter((sink) => "el.innerHTML = x".includes(sink))).toEqual(["innerHTML"]);
});

test.each([["markdown-it.js", "markdown-it 14.1.0"], ["d3-force.js", "d3-force 3.0.0"]])("a vendored library says how it was built: %s", (script, pin) => {
  const head = read(script).slice(0, 700);
  expect(head).toContain(pin);
  expect(head).toContain("esbuild");
});
