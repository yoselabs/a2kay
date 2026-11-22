// The UI's own scripts keep ADR 0078 item 6: a page's text is built as text nodes, never as HTML, and a vendored library says
// how it was built; and ADR 0082: no script names a kind the backend ships (the list is the contract's, contract/kinds.json).
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test } from "vitest";
import { kinds } from "./contract.js";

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

// ADR 0082: what the UI knows about a kind comes from the ontology the server sends, never from a name in a script.
const COMMENTS = /\/\*[\s\S]*?\*\/|\/\/[^\n]*/g;
const STRINGS = /"((?:[^"\\\n]|\\.)*)"|'((?:[^'\\\n]|\\.)*)'|`((?:[^`\\]|\\.)*)`/g;
const MEMBERS = /(?:\?\.|\.)\s*([A-Za-z_]\w*)|([A-Za-z_]\w*)\s*:(?!:)/g;

/** The kinds a script names: a string that is a kind, or a property or key spelled as one (`fields?.task`, `{ task: 1 }`).
 * A local variable that happens to be an English word (`list`) is not naming a kind. */
function names(code, kindSet) {
  const bare = code.replace(COMMENTS, "");
  const strings = [...bare.matchAll(STRINGS)].map((m) => m[1] ?? m[2] ?? m[3]);
  const members = [...bare.replace(STRINGS, '""').matchAll(MEMBERS)].map((m) => m[1] ?? m[2]);
  return new Set([...strings, ...members].filter((word) => kindSet.has(word)));
}

test("the guard catches a script that names a kind", () => {
  const kindSet = new Set(["task", "person", "conversation", "list"]);
  const naming = 'const t = await api("graph_query", { type: "task" }); const who = x.person; const c = fields?.conversation;';
  expect(names(naming, kindSet)).toEqual(new Set(["task", "person", "conversation"]));
  expect(names("const list = []; // a task, a person\n/* conversation */", kindSet)).toEqual(new Set());
});

test("the contract's kind list is the shipped one", () => {
  expect(kinds()).toEqual(expect.arrayContaining(["task", "person", "conversation", "action_item"]));
});

test("no script names a kind the backend ships", () => {
  // `stage` is also a readiness field of /healthz (which startup stage the server waits for), not the kind (ADR 0083).
  const kindSet = new Set(kinds().filter((k) => k !== "stage"));
  const named = Object.fromEntries(scripts.map((s) => [s, [...names(read(s), kindSet)].sort()]).filter(([, found]) => found.length));
  expect(named).toEqual({});
});
