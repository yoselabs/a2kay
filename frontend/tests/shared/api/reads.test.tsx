import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import {
  useActivity,
  useDoctor,
  useEntity,
  useFind,
  useFindBatch,
  useFinds,
  useHealth,
  useInstanceInfo,
  useProblems,
  useRecent,
  useSearch,
} from "@/shared/api/reads";
import { sample } from "../../contract";

const answer = (body: unknown) =>
  vi.fn(async (_url: string, _init?: RequestInit) => new Response(JSON.stringify(body)));
afterEach(() => vi.unstubAllGlobals());
const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    {children}
  </QueryClientProvider>
);
const read = async (call: string, hook: () => { isSuccess: boolean; data?: unknown }, body: unknown = sample(call)) => {
  const fetch = answer(body);
  vi.stubGlobal("fetch", fetch);
  const { result } = renderHook(hook, { wrapper });
  await waitFor(() => expect(result.current.isSuccess).toBe(true));
  return { fetch, data: result.current.data };
};

it.each([
  ["graph_activity", "/v1/graph_activity", () => useActivity()],
  ["admin_health", "/v1/admin_health", () => useHealth()],
  ["admin_instance_info", "/v1/admin_instance_info", () => useInstanceInfo()],
  ["admin_problems", "/v1/admin_problems", () => useProblems()],
  ["graph_doctor", "/v1/graph_doctor", () => useDoctor()],
])("the %s hook is one GET of %s and hands back the parsed sample", async (call, url, hook) => {
  const { fetch, data } = await read(call, hook);
  expect(fetch.mock.calls[0]?.[0]).toBe(url);
  expect(data).toBeTruthy();
});

it("an entity is read by ref, with its options in the query", async () => {
  const { fetch } = await read("entity_read", () => useEntity("a/b", { full: true }));
  expect(fetch.mock.calls[0]?.[0]).toBe("/v1/entity_read?ref=a%2Fb&full=true");
});

it.each([
  [
    "graph_recent",
    "/v1/graph_recent",
    () => useRecent({ limit: 5, since: "2026-12-01" }),
    { limit: 5, since: "2026-12-01" },
  ],
  ["graph_query", "/v1/graph_query", () => useFind({ type: "x", limit: 3 }), { type: "x", limit: 3 }],
  ["search_search", "/v1/search_search", () => useSearch({ query: "foo" }), { query: "foo" }],
])("the %s hook is one POST of its arguments to %s", async (call, url, hook, args) => {
  const { fetch } = await read(call, hook);
  expect(fetch.mock.calls[0]?.[0]).toBe(url);
  expect(fetch.mock.calls[0]?.[1]).toMatchObject({ method: "POST", body: JSON.stringify(args) });
});

it("a batch of finds is one POST of {queries}", async () => {
  const { fetch } = await read("graph_query", () => useFindBatch([{ type: "x" }]), { results: [] });
  expect(fetch.mock.calls[0]?.[1]).toMatchObject({
    method: "POST",
    body: JSON.stringify({ queries: [{ type: "x" }] }),
  });
});

it("several finds are one POST each, answered one by one", async () => {
  const fetch = answer(sample("graph_query"));
  vi.stubGlobal("fetch", fetch);
  const { result } = renderHook(() => useFinds([{ type: "x" }, { type: "y", limit: 5 }]), { wrapper });
  await waitFor(() => expect(result.current.every((q) => q.isSuccess)).toBe(true));
  const bodies = fetch.mock.calls.map((call) => call[1]?.body);
  expect(bodies).toEqual([JSON.stringify({ type: "x" }), JSON.stringify({ type: "y", limit: 5 })]);
});

it("an empty search is not sent, and the doctor waits until asked", async () => {
  const fetch = answer({});
  vi.stubGlobal("fetch", fetch);
  renderHook(() => useSearch({ query: "  " }), { wrapper });
  renderHook(() => useDoctor(false), { wrapper });
  await new Promise((r) => setTimeout(r, 20));
  expect(fetch).not.toHaveBeenCalled();
});
