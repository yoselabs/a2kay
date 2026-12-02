import { afterEach, expect, test, vi } from "vitest";

// The typed calls over the vendored client: the request a verb's arguments make, the reply it returns, the typed error it throws.
const origin = "http://a2kay.test";

/** @param {number} status @param {unknown} body @param {string} type */
async function rpc(status, body, type = "application/json") {
  const fetch = vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "content-type": type } }));
  vi.stubGlobal("fetch", fetch);
  vi.stubGlobal("location", { origin });
  vi.resetModules();
  return { fetch, ...(await import("../rpc.js")) };
}

afterEach(() => vi.unstubAllGlobals());

test("a flat read is a GET of its arguments and returns the reply as sent", async () => {
  const { fetch, get } = await rpc(200, { ref: "project/acme-rollout", title: "Acme Rollout" });
  const entity = await get("entity_read", { ref: "project/acme-rollout", outline: true });
  expect(entity.title).toBe("Acme Rollout");
  const request = /** @type {Request} */ (/** @type {any} */ (fetch.mock.calls[0])[0]);
  expect([request.method, request.url]).toEqual(["GET", `${origin}/v1/entity_read?ref=project%2Facme-rollout&outline=true`]);
});

test("any other read is a POST of its arguments as JSON", async () => {
  const { fetch, post } = await rpc(200, { items: [], total: 0 });
  expect(await post("graph_query", { type: "task", limit: 5 })).toEqual({ items: [], total: 0 });
  const request = /** @type {Request} */ (/** @type {any} */ (fetch.mock.calls[0])[0]);
  expect([request.method, request.url]).toEqual(["POST", `${origin}/v1/graph_query`]);
  expect(await request.json()).toEqual({ type: "task", limit: 5 });
});

test("a failed call throws the typed error's message, whatever the status", async () => {
  const problem = { code: "not_found", message: "not_found: project/nope", retryable: false, details: {}, envelope_version: "2" };
  const { post } = await rpc(404, problem, "application/problem+json");
  await expect(post("graph_query", { type: "project" })).rejects.toThrow("not_found: project/nope");
});
