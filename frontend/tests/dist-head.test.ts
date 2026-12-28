// @vitest-environment node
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
