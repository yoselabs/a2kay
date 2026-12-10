// @vitest-environment node
// The CSS layer is being replaced by utilities and shadcn (docs/design/web-ui/ui-kit-reassessment-2026-12.md, section 4).
// Until the last page moves, these guards run in warn mode: each prints what is left of the old layer and fails only when the
// count GROWS past the ceiling written next to it. A ticket that removes offenders lowers its ceiling in the same change.
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test } from "vitest";

const src = fileURLToPath(new URL("../../../src/", import.meta.url));
const walk = (): string[] => (readdirSync(src, { recursive: true, encoding: "utf8" }) as string[]).sort();
const read = (name: string) => readFileSync(src + name, "utf8");
const strip = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, "").replace(/"[^"\n]*"/g, '""');

/** G1: the stylesheets allowed to exist. */
const ALLOWED_CSS = ["shared/styles/index.css", "shared/styles/theme.css"];

function strayStylesheets(files: string[]): string[] {
  return files.filter((f) => f.endsWith(".css") && !ALLOWED_CSS.includes(f));
}

/** The top-level blocks of a stylesheet: prelude and body, bodies not parsed. */
function blocks(css: string): { prelude: string; body: string }[] {
  const out: { prelude: string; body: string }[] = [];
  let depth = 0;
  let start = 0;
  let prelude = "";
  for (let i = 0; i < css.length; i++) {
    const c = css[i];
    if (c === "{") {
      if (depth === 0) {
        prelude = css.slice(start, i).trim();
        start = i + 1;
      }
      depth++;
    } else if (c === "}") {
      depth--;
      if (depth === 0) {
        out.push({ prelude, body: css.slice(start, i) });
        start = i + 1;
      }
    } else if (c === ";" && depth === 0) {
      start = i + 1;
    }
  }
  return out;
}

const SCOPES = [":root", ".light", ".dark"];
const THEME_AT_RULES = /^@(theme|utility|custom-variant)\b/;
const ELEMENT_ONLY = /^[a-z0-9*:,\s()-]+$/i; // `a`, `body`, `*`, `::selection`: no class, id or attribute

/** G2: what the Tailwind entry and the token file hold besides theme at-rules, theme scopes and an element reset. */
function selectorOffenders(css: string): string[] {
  const bad: string[] = [];
  for (const { prelude, body } of blocks(strip(css))) {
    if (THEME_AT_RULES.test(prelude)) continue;
    if (/^@layer base$/.test(prelude)) {
      for (const inner of blocks(body)) if (!ELEMENT_ONLY.test(inner.prelude)) bad.push(inner.prelude);
      continue;
    }
    const selectors = prelude.split(",").map((s) => s.trim());
    if (selectors.every((s) => SCOPES.includes(s))) continue;
    bad.push(prelude);
  }
  if (/@apply\b/.test(strip(css))) bad.push("@apply");
  return bad;
}

/** G5: the legacy class names a `className` may no longer carry. */
const LEGACY_CLASSES = ["btn", "tile", "sheet", "stamp", "ktile", "par", "spec"];

function legacyClassUses(code: string): string[] {
  const quoted = (expression: string) =>
    [...expression.matchAll(/"([^"]*)"|'([^']*)'|`([^`]*)`/g)].map((s) => s[1] ?? s[2] ?? s[3] ?? "");
  const strings = [
    ...code.matchAll(/className=(?:"([^"]*)"|\{([^}]*)\})|\bcn\(([^)]*)\)|\bcva\(\s*"([^"]*)"/g),
  ].flatMap((m) => ((m[1] ?? m[4] !== undefined) ? [m[1] ?? m[4] ?? ""] : quoted(m[2] ?? m[3] ?? "")));
  return strings.flatMap((s) => s.split(/\s+/)).filter((w) => LEGACY_CLASSES.includes(w));
}

/** G6 lives in .dependency-cruiser.cjs (an error today, no offender); the rule is pinned in tests/architecture.test.ts. */

const CEILING = { strayStylesheets: 3, selectorOffenders: 0, legacyClassUses: 5 };

function report(name: string, found: string[], ceiling: number) {
  console.warn(
    `${name}: ${found.length} (ceiling ${ceiling})${found.length ? `\n  ${[...new Set(found)].join("\n  ")}` : ""}`,
  );
  expect(found.length, `${name} grew past ${ceiling}`).toBeLessThanOrEqual(ceiling);
}

test("the scanners see what they guard", () => {
  expect(strayStylesheets(["shared/styles/index.css", "shared/styles/theme.css", "app/shell.css"])).toEqual([
    "app/shell.css",
  ]);
  expect(
    selectorOffenders(":root { --a: 1 } .dark { --a: 2 } @theme inline { --c: 1 } @utility k0 { --h: 1 }"),
  ).toEqual([]);
  expect(
    selectorOffenders("@layer base { a { color: red } * { x: y } } .btn { x: y } @layer components { .tile { x: y } }"),
  ).toEqual([".btn", "@layer components"]);
  expect(selectorOffenders("@layer base { .card { @apply p-4 } }")).toEqual([".card", "@apply"]);
  expect(
    legacyClassUses('<a className="btn pri x" /> <b className={cn("tile", on && "sheet-x")} /> <i data-slot="tile" />'),
  ).toEqual(["btn", "tile"]);
  expect(legacyClassUses('cva("btn", { variants: {} })')).toEqual(["btn"]);
});

test("G1: no stylesheet but the Tailwind entry and the theme", () => {
  report("G1 stray stylesheets", strayStylesheets(walk()), CEILING.strayStylesheets);
});

test("G2: the entry and the theme hold no selector but theme scopes, theme at-rules and an element reset", () => {
  const found = ALLOWED_CSS.flatMap((f) => selectorOffenders(read(f)));
  report("G2 selectors in the entry and the theme", found, CEILING.selectorOffenders);
});

test("G5: no legacy class name in a className", () => {
  const found = walk()
    .filter((f) => /\.tsx$/.test(f) && !f.startsWith("gen/") && !f.startsWith("shared/ui/legacy/"))
    .flatMap((f) => legacyClassUses(read(f)).map((w) => `${f}: ${w}`));
  report("G5 legacy class names", found, CEILING.legacyClassUses);
});

test("the migrated areas and the shell have no stylesheet and import nothing of the legacy kit", () => {
  const migrated = walk().filter((f) => /^(areas\/(overview|kind-list|entity)\/|app\/|shared\/components\/)/.test(f));
  expect(migrated.filter((f) => f.endsWith(".css"))).toEqual([]);
  const legacy = migrated.filter((f) => /\.tsx?$/.test(f) && /shared\/ui\/(legacy|surface)|\.css["']/.test(read(f)));
  expect(legacy).toEqual([]);
});
