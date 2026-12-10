// @vitest-environment node
// ADR 0099: the web UI is divided into areas; areas import shared, never each other. The rules live in
// .dependency-cruiser.cjs (the `arch` gate step runs them); this test fails if one is deleted or loosened.
import { createRequire } from "node:module";
import { expect, test } from "vitest";

type Rule = {
  name: string;
  severity: string;
  from: { path?: string; pathNot?: string };
  to: { path?: string; pathNot?: string };
};
const config = createRequire(import.meta.url)("../.dependency-cruiser.cjs") as { forbidden: Rule[] };
const rule = (name: string): Rule => {
  const found = config.forbidden.find((r) => r.name === name);
  if (!found) throw new Error(`.dependency-cruiser.cjs lost the rule ${name}`);
  return found;
};

test("an area never imports another area", () => {
  const r = rule("area-no-area");
  expect(r.severity).toBe("error");
  expect(r.from.path).toBe("^src/areas/([^/]+)/");
  expect(r.to).toEqual({ path: "^src/areas/", pathNot: "^src/areas/$1/" });
});

test("shared never imports an area or the app", () => {
  const r = rule("shared-no-areas");
  expect(r.severity).toBe("error");
  expect(r.from.path).toBe("^src/shared/");
  expect(r.to.path).toBe("^src/(areas|app)/");
});

test("an area never imports the app", () => {
  const r = rule("areas-no-app");
  expect(r.severity).toBe("error");
  expect(r.from.path).toBe("^src/areas/");
  expect(r.to.path).toBe("^src/app/");
});

test("raw Radix is imported only by the kit", () => {
  const r = rule("radix-only-in-shared-ui");
  expect(r.severity).toBe("error");
  expect(r.from).toEqual({ pathNot: "^src/shared/ui/" });
  expect(r.to.path).toBe("node_modules/(radix-ui|@radix-ui)/");
});

test("the generic rules stay", () => {
  expect(rule("no-circular").to).toEqual({ circular: true });
  expect(rule("no-orphans").severity).toBe("error");
});
