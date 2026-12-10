// @vitest-environment node
// happy-dom lays nothing out, so the rules that keep the page a page (nothing sideways, the focus ring, the weights of the
// headings) are asserted where they are written: in the stylesheets.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, it } from "vitest";

const read = (path: string) =>
  readFileSync(fileURLToPath(new URL(`../../../src/${path}`, import.meta.url)), "utf8").replace(
    /\/\*[\s\S]*?\*\//g,
    "",
  );
const base = read("shared/styles/base.css");
const components = read("shared/styles/components.css");
const shell = read("app/shell.css");

/** A selector list split at its top-level commas (`:is(a, b)` stays whole). */
const listOf = (selectors: string): string[] =>
  selectors.split(/,(?![^(]*\))/).map((s) => s.trim().replace(/\s+/g, " "));

/** The declarations of the first rule whose selector list holds `selector`; `@layer x {` openers are not rules. */
function rule(css: string, selector: string): Record<string, string> {
  for (const chunk of css.replace(/@(layer|media|keyframes)[^{]*\{/g, "").split("}")) {
    const [selectors = "", body] = chunk.split("{");
    if (body !== undefined && listOf(selectors).includes(selector)) {
      return Object.fromEntries(
        body
          .split(";")
          .map((d) => d.split(/:(.*)/s).map((part) => part.trim()))
          .filter(([name]) => name)
          .map(([name, value]) => [name, value]),
      );
    }
  }
  return {};
}

/** True when the first `needle` of `css` sits outside every `{ }` block. */
function topLevel(css: string, needle: string): boolean {
  const at = css.indexOf(needle);
  const before = css.slice(0, at);
  return at >= 0 && (before.match(/\{/g) ?? []).length === (before.match(/\}/g) ?? []).length;
}

it("a long unbreakable line cannot widen the page: code scrolls in its block and the text column may shrink", () => {
  expect(rule(components, ":is(.md, .prose) pre")).toMatchObject({ "overflow-x": "auto", "max-width": "100%" });
  expect(rule(components, ".prose .par > :not(.gloss)")).toMatchObject({ "min-width": "0", "max-width": "100%" });
});

it("the body's Markdown is styled as the palette's specimen is, headings, lists, code, quotes and tables", () => {
  for (const selector of [
    ":is(.md, .prose) h3",
    ":is(.md, .prose) :where(ul)",
    ":is(.md, .prose) :where(ol)",
    ":is(.md, .prose) blockquote",
    ":is(.md, .prose) table",
    ":is(.md, .prose) code",
  ]) {
    const found = rule(components, selector);
    expect(Object.keys(found).length, selector).toBeGreaterThan(0);
  }
  expect(rule(components, ":is(.md, .prose) :where(ul)")).toMatchObject({ "list-style": "disc" });
  expect(rule(components, ".prose .par > table")).toMatchObject({ display: "block", "overflow-x": "auto" });
});

it("the headings are bold as the mockup draws them", () => {
  for (const selector of ["h1.pg", "h2.sec", ".err :where(h1, h2, h3)"]) {
    expect(rule(components, selector), selector).toMatchObject({ "font-weight": "700" });
  }
});

it("every link has the 2 px accent ring, in a rule no layer can sit under", () => {
  expect(rule(base, "a:focus-visible")).toMatchObject({ outline: "2px solid var(--acc)" });
  expect(topLevel(base, "a:focus-visible")).toBe(true);
});

it("the field panel keeps its own height beside a tall header", () => {
  expect(rule(components, "dl.spec")).toMatchObject({ "align-self": "start", "grid-auto-rows": "auto" });
});

it("the body does not hyphenate, and leaves 80 px under the last block", () => {
  expect(components).not.toContain("hyphens");
  expect(rule(base, "body")).toMatchObject({ padding: "0 28px 80px" });
});

it("the sticky bar covers the gap above it, so scrolled content does not show through", () => {
  expect(rule(shell, ".hd")).toMatchObject({ position: "sticky", top: "0", background: "var(--bg)" });
});
