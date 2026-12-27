// @vitest-environment node
// The web UI is utilities and shadcn (ADR 0099 item 6; docs/design/web-ui/ui-kit-reassessment-2026-12.md, section 4). These guards
// FAIL on any violation; none is a ratchet. G6 (raw Base UI only in src/shared/ui) is the dependency-cruiser rule
// `base-ui-only-in-shared-ui`, pinned in tests/architecture.test.ts.
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test } from "vitest";

const src = fileURLToPath(new URL("../../../src/", import.meta.url));
const walk = (): string[] => (readdirSync(src, { recursive: true, encoding: "utf8" }) as string[]).sort();
const read = (name: string) => readFileSync(src + name, "utf8");
const strip = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, "").replace(/"[^"\n]*"/g, '""');

/** G1: the stylesheets allowed to exist. */
const ALLOWED_CSS = ["shared/styles/index.css", "shared/styles/theme.css", "shared/styles/base.css"];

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
    if (/^@media \(prefers-reduced-motion: reduce\)$/.test(prelude)) {
      for (const inner of blocks(body)) if (!ELEMENT_ONLY.test(inner.prelude)) bad.push(inner.prelude);
      continue;
    }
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

/** G7: names of the Harbor-era tokens, gone for good: a colour utility or a `var()` that spells one. */
const OLD_TOKENS =
  /var\(--(bg|ink|acc|on-acc|tile|well|line|bad)\)|\b(?:bg|text|border|ring|fill|stroke)-(bg|ink|acc|on-acc|tile|well|line|bad)\b/g;
/** G3: a raw colour in a class: an arbitrary hex or one of Tailwind's own palette names (the theme's tokens are the colours). */
const RAW_COLOUR =
  /\b(?:bg|text|border|ring|fill|stroke|from|to|via)-(?:\[#[0-9a-f]+\]|(?:red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|slate|gray|zinc|neutral|stone)-\d{2,3})\b/g;

const pages = () => walk().filter((f) => /\.tsx?$/.test(f) && !f.startsWith("gen/"));
const where = (files: string[], pattern: RegExp) =>
  files.flatMap((f) => [...read(f).matchAll(pattern)].map((m) => `${f}: ${m[0]}`));

/** The files `shadcn add` wrote: everything under shared/ui, and nothing else lives there. */
const kit = () => walk().filter((f) => f.startsWith("shared/ui/"));
/** The one CLI file that carries no `data-slot`. */
const NO_SLOT = ["shared/ui/spinner.tsx"];
/** What the CLI's files import: React, its own helpers, Base UI, lucide. Never a page, a shared module or a stylesheet. */
const CLI_IMPORTS = /from "(react|cn|class-variance-authority|@base-ui\/react\/[a-z-]+|lucide-react)"/;

test("the scanners see what they guard", () => {
  expect(strayStylesheets(["shared/styles/index.css", "shared/styles/base.css", "app/shell.css"])).toEqual([
    "app/shell.css",
  ]);
  expect(
    selectorOffenders(
      ":root { --a: 1 } .dark { --a: 2 } @theme inline { --c: 1 } @utility k0 { --h: 1 } @media (prefers-reduced-motion: reduce) { *, *::before { x: y } }",
    ),
  ).toEqual([]);
  expect(
    selectorOffenders("@layer base { a { color: red } * { x: y } } .btn { x: y } @layer components { .tile { x: y } }"),
  ).toEqual([".btn", "@layer components"]);
  expect(selectorOffenders("@layer base { .card { @apply p-4 } }")).toEqual([".card", "@apply"]);
  expect(selectorOffenders("@media (prefers-reduced-motion: reduce) { .x { y: z } }")).toEqual([".x"]);
  expect(
    legacyClassUses('<a className="btn pri x" /> <b className={cn("tile", on && "sheet-x")} /> <i data-slot="tile" />'),
  ).toEqual(["btn", "tile"]);
  expect(legacyClassUses('cva("btn", { variants: {} })')).toEqual(["btn"]);
});

test("G1: no stylesheet but the Tailwind entry, the theme and the base", () => {
  expect(strayStylesheets(walk())).toEqual([]);
  expect(walk().filter((f) => f.endsWith(".css"))).toEqual([...ALLOWED_CSS].sort((a, b) => a.localeCompare(b)));
});

test("G2: the three stylesheets hold no selector but theme scopes, theme at-rules, an element reset and reduced motion", () => {
  expect(ALLOWED_CSS.flatMap((f) => selectorOffenders(read(f)))).toEqual([]);
});

test("G5: no legacy class name in a className", () => {
  expect(pages().flatMap((f) => legacyClassUses(read(f)).map((w) => `${f}: ${w}`))).toEqual([]);
});

test("G3: no raw colour in a class", () => {
  expect(where(pages(), RAW_COLOUR)).toEqual([]);
});

test("G7: no Harbor-era token name anywhere, in code or in the theme", () => {
  expect(where([...pages(), ...ALLOWED_CSS], OLD_TOKENS)).toEqual([]);
  expect(read("shared/styles/theme.css")).not.toMatch(/--(bg|ink|acc|on-acc|tile|well|line|bad):/);
});

test("only the entry point imports a stylesheet, and no area or shared module owns one", () => {
  expect(
    where(
      pages().filter((f) => f !== "main.tsx"),
      /import\s+["'][^"']*\.css["']/g,
    ),
  ).toEqual([]);
  expect(walk().filter((f) => /^(areas|app|shared\/components)\/.*\.css$/.test(f))).toEqual([]);
});

test("G8: shared/ui holds only shadcn CLI files: its imports, its helper package, its data-slot", () => {
  const files = kit();
  expect(files.length).toBeGreaterThan(10);
  for (const f of files) {
    const code = read(f);
    expect(f, "a kit file is a .tsx").toMatch(/\.tsx$/);
    for (const line of code.split("\n").filter((l) => /^\s*(import|\} from)\b/.test(l) || /\bfrom "/.test(l))) {
      expect(line, `${f} imports something the CLI does not write`).toMatch(CLI_IMPORTS);
    }
    if (/\bcn\(/.test(code)) expect(code, `${f} takes cn from the package`).toContain('import { cn } from "cn"');
    if (!NO_SLOT.includes(f)) expect(code, `${f} has no data-slot`).toMatch(/data-slot(="|": ")/);
  }
});
