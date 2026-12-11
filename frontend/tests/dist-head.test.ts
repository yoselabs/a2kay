// @vitest-environment node
// Defect 16 (browser pass 2026-12-11): the theme is applied by the deferred module, so on a slow connection the light page paints first.
// The committed build (`dist/index.html`) must carry a blocking inline script in the head, before the module, that sets the theme class.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test } from "vitest";

const html = readFileSync(fileURLToPath(new URL("../dist/index.html", import.meta.url)), "utf8");
const head = html.slice(html.indexOf("<head>"), html.indexOf("</head>"));

// `test.fails` is the red probe: it passes while the head has no script and turns into an error once the fix lands.
// The fix ticket (a2kay-lsdg.30) changes `test.fails` to `test`.
test.fails("defect 16: the head has a blocking theme script before the module", () => {
  const inline = [...head.matchAll(/<script(?![^>]*\b(?:type="module"|src=))[^>]*>([\s\S]*?)<\/script>/g)];
  expect(inline).toHaveLength(1);
  expect(inline[0]?.[1]).toContain("a2kay-theme");
  expect(inline[0]?.[1]).toContain("dark");
  expect(head.indexOf("<script>")).toBeLessThan(head.indexOf('type="module"'));
});
