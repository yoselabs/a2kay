// app.js is the page: a module that draws and boots on import, and exports one thing, `api`, the only way it reads the server.
// It is imported here over a permissive stand-in for the DOM (every node accepts every call) and a fetch that answers from
// the contract's samples, so the boot path runs end to end with nothing to draw on. What is asserted is what the browser's
// side of the contract does: the request it makes and what it does with the reply.
import { afterAll, beforeAll, expect, test, vi } from "vitest";
import { sample } from "./contract.js";

const calls = [];
let app;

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
  vi.stubGlobal("location", { hash: "" });
  vi.stubGlobal("navigator", { clipboard: { writeText: async () => {} } });
  vi.stubGlobal("requestAnimationFrame", () => 0);
  vi.stubGlobal("cancelAnimationFrame", () => {});
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("fetch", async (url, init) => {
    const verb = String(url).replace(/^\/api\//, "");
    calls.push({ verb, init });
    if (verb === "fail_plain") return { ok: false, status: 500, json: async () => ({ message: "plain failure" }) };
    if (verb === "fail_wire") return { ok: false, status: 400, json: async () => ({ error: { message: "not_found: person/x" } }) };
    if (verb === "fail_bare") return { ok: false, status: 502, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => replies[verb] ?? { items: [], total: 0 } };
  });
  app = await import("../app.js");
  await new Promise((resolve) => setTimeout(resolve, 50)); // the boot reads the model, then draws the first page
});

afterAll(() => vi.unstubAllGlobals());

test("the page boots over the contract's ontology and reads the server only through /api/<verb>", () => {
  expect(calls.length).toBeGreaterThan(0);
  const verbs = calls.filter((c) => !c.verb.startsWith("/"));
  expect(verbs[0].verb).toBe("ontology_ui");
  for (const { verb, init } of verbs) {
    expect(verb).toMatch(/^[a-z]+(_[a-z]+)*$/);
    expect(init.method).toBe("POST");
    expect(init.headers).toEqual({ "content-type": "application/json" });
  }
});

test("api posts the arguments as JSON and answers the reply", async () => {
  const before = calls.length;
  expect(await app.api("graph_query", { type: "task", limit: 5 })).toEqual({ items: [], total: 0 });
  expect(calls[before].init.body).toBe(JSON.stringify({ type: "task", limit: 5 }));
  await app.api("admin_health");
  expect(calls.at(-1).init.body).toBe("{}");
});

test("api raises the server's own words, from either error shape, or says which verb failed", async () => {
  await expect(app.api("fail_plain")).rejects.toThrow("plain failure");
  await expect(app.api("fail_wire")).rejects.toThrow("not_found: person/x");
  await expect(app.api("fail_bare")).rejects.toThrow("fail_bare failed (502)");
});
