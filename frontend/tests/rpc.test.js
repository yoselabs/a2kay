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

test("a read posts its arguments to its operation and returns the reply as sent", async () => {
  const { fetch, entityRead } = await rpc(200, { ref: "project/acme-rollout", title: "Acme Rollout" });
  const entity = await entityRead({ ref: "project/acme-rollout", outline: true });
  expect(entity.title).toBe("Acme Rollout");
  const request = /** @type {Request} */ (/** @type {any} */ (fetch.mock.calls[0])[0]);
  expect([request.method, request.url]).toEqual(["POST", `${origin}/api/entity_read`]);
  expect(await request.json()).toEqual({ ref: "project/acme-rollout", outline: true });
});

test("a failed call throws the typed error's message, whatever the status", async () => {
  const problem = { code: "not_found", message: "not_found: project/nope", retryable: false, details: {}, envelope_version: "2" };
  const { graphQuery } = await rpc(404, problem, "application/problem+json");
  await expect(graphQuery({ type: "project" })).rejects.toThrow("not_found: project/nope");
});
