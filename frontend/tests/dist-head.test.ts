// @vitest-environment node
// Defect 16 (browser pass 2026-12-11): the theme is applied by the deferred module, so on a slow connection the light page paints first.
// The committed build (`dist/index.html`) must carry a blocking same-origin script in the head (the server CSP allows no inline script), before the module, that sets the theme class.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test } from "vitest";

const html = readFileSync(fileURLToPath(new URL("../dist/index.html", import.meta.url)), "utf8");
const head = html.slice(html.indexOf("<head>"), html.indexOf("</head>"));

test("defect 16: the head has a blocking external theme script before the module", () => {
  const blocking = [...head.matchAll(/<script(?![^>]*\b(?:type="module"|async|defer))[^>]*\bsrc="([^"]+)"[^>]*>/g)];
  expect(blocking).toHaveLength(1);
  expect(head.indexOf(blocking[0]?.[0] ?? "")).toBeLessThan(head.indexOf('type="module"'));
  const script = readFileSync(
    fileURLToPath(new URL(`../dist/${blocking[0]?.[1]?.split("/").pop()}`, import.meta.url)),
    "utf8",
  );
  expect(script).toContain("a2kay-theme");
  expect(script).toContain("dark");
});
