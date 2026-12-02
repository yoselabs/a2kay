// app.js is the page: a module that draws and boots on import, and reads the server only through rpc.js.
// It is imported here over a permissive stand-in for the DOM (every node accepts every call) and a fetch that answers from
// the contract's samples, so the boot path runs end to end with nothing to draw on. What is asserted is what the browser's
// side of the contract does: the request it makes and what it does with the reply.
import { afterAll, beforeAll, expect, test, vi } from "vitest";
import { openapi, sample } from "./contract.js";

const calls = [];

/** A node that accepts every call and every property: the page draws on it and nothing happens. */
function node() {
  const target = () => {};
  const self = new Proxy(target, {
    get: (_t, key) => {
      if (key === Symbol.toPrimitive) return () => "";
      if (key === "then") return undefined;
      if (key === "length") return 0;
      if (key === Symbol.iterator) return function* () {};
      if (key === "style" || key === "classList" || key === "dataset") return node();
      return key in stored ? stored[key] : node();
    },
    set: (_t, key, value) => {
      stored[key] = value;
      return true;
    },
    apply: () => node(),
  });
  const stored = {};
  return self;
}

const replies = { ontology_ui: sample("ontology_ui") };

beforeAll(async () => {
  const dom = node();
  const listeners = [];
  vi.stubGlobal("document", { getElementById: () => dom, querySelectorAll: () => [], querySelector: () => dom, createElement: () => node(), createElementNS: () => node(), addEventListener: (...a) => listeners.push(a), documentElement: dom, body: dom, activeElement: null, title: "" });
  vi.stubGlobal("window", { addEventListener: () => {}, matchMedia: () => ({ matches: false, addEventListener: () => {} }), devicePixelRatio: 1 });
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {} }));
  vi.stubGlobal("navigator", { clipboard: { writeText: async () => {} } });
  vi.stubGlobal("requestAnimationFrame", () => 0);
  vi.stubGlobal("cancelAnimationFrame", () => {});
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("location", { hash: "", origin: "http://a2kay.test" });
  vi.stubGlobal("fetch", async (request) => {
    const verb = new URL(request.url).pathname.replace(/^\/v1\//, "");
    calls.push({ verb, method: request.method });
    return Response.json(replies[verb] ?? { items: [], total: 0 });
  });
  await import("../app.js");
  await new Promise((resolve) => setTimeout(resolve, 50)); // the boot reads the model, then draws the first page
});

afterAll(() => vi.unstubAllGlobals());

test("the page boots over the contract's ontology and reads the server only through the document's operations", () => {
  expect(calls.length).toBeGreaterThan(0);
  expect(calls[0].verb).toBe("ontology_ui");
  const paths = openapi().paths;
  for (const { verb, method } of calls) {
    // A flat read is a GET, every other read a POST: the page asks each operation the way the document says.
    expect(Object.keys(paths[`/v1/${verb}`] ?? {})).toContain(method.toLowerCase());
  }
});
