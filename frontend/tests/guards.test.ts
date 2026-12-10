// @vitest-environment node
// ADR 0078 item 6: no markup is built from a string; ADR 0082: no source file names a kind the backend ships (the list is the
// contract's, contract/kinds.json).
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test } from "vitest";
import { kinds } from "./contract";

const src = fileURLToPath(new URL("../src/", import.meta.url));
const HTML_SINKS = [
  "innerHTML",
  "outerHTML",
  "insertAdjacentHTML",
  "dangerouslySetInnerHTML",
  "document.write",
  "DOMParser",
  "createContextualFragment",
  "srcdoc",
];
const files = (readdirSync(src, { recursive: true, encoding: "utf8" }) as string[])
  .filter((f) => /\.tsx?$/.test(f) && !f.endsWith(".gen.ts"))
  .sort();
const read = (name: string) => readFileSync(src + name, "utf8");

test("the guard has files to guard", () => {
  expect(files).toContain("app/app.tsx");
});

test.each(files)("a file has no way to put markup in the page: %s", (file) => {
  expect(HTML_SINKS.filter((sink) => read(file).includes(sink))).toEqual([]);
});

const COMMENTS = /\/\*[\s\S]*?\*\/|\/\/[^\n]*/g;
const STRINGS = /"((?:[^"\\\n]|\\.)*)"|'((?:[^'\\\n]|\\.)*)'|`((?:[^`\\]|\\.)*)`/g;
const MEMBERS = /(?:\?\.|\.)\s*([A-Za-z_]\w*)|([A-Za-z_]\w*)\s*:(?!:)/g;

/** The kinds a file names: a string that is a kind, or a property or key spelled as one (`fields?.task`, `{ task: 1 }`). */
function names(code: string, kindSet: Set<string>): Set<string> {
  const bare = code.replace(COMMENTS, "");
  const strings = [...bare.matchAll(STRINGS)].map((m) => m[1] ?? m[2] ?? m[3] ?? "");
  const members = [...bare.replace(STRINGS, '""').matchAll(MEMBERS)].map((m) => m[1] ?? m[2] ?? "");
  return new Set([...strings, ...members].filter((word) => kindSet.has(word)));
}

test("the guard catches a file that names a kind", () => {
  const kindSet = new Set(["task", "person", "conversation", "list"]);
  const naming =
    'const t = await api("graph_query", { type: "task" }); const who = x.person; const c = fields?.conversation;';
  expect(names(naming, kindSet)).toEqual(new Set(["task", "person", "conversation"]));
  expect(names("const list = []; // a task, a person\n/* conversation */", kindSet)).toEqual(new Set());
});

test("no file names a kind the backend ships", () => {
  // `stage` is also a readiness field of /healthz (which startup stage the server waits for), not the kind (ADR 0083).
  const kindSet = new Set(kinds().filter((k) => k !== "stage"));
  const named = Object.fromEntries(
    files.map((f) => [f, [...names(read(f), kindSet)].sort()] as const).filter(([, found]) => found.length > 0),
  );
  expect(named).toEqual({});
});
