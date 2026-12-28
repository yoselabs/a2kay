// @vitest-environment node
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
  .filter((f) => /\.tsx?$/.test(f) && !f.startsWith("gen/"))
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
  const kindSet = new Set(kinds().filter((k) => k !== "stage"));
  const named = Object.fromEntries(
    files.map((f) => [f, [...names(read(f), kindSet)].sort()] as const).filter(([, found]) => found.length > 0),
  );
  expect(named).toEqual({});
});
