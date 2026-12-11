import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { useAdminHealth, useAdminInstanceInfo, useAdminProblems } from "@/gen/api/admin/admin";
import { useEntityRead } from "@/gen/api/entity/entity";
import {
  getGraphActivityQueryOptions,
  getGraphDoctorQueryOptions,
  useGraphActivity,
  useGraphDoctor,
  useGraphQuery,
  useGraphQuery2,
  useGraphRecent,
} from "@/gen/api/graph/graph";
import { getOntologyUiQueryOptions } from "@/gen/api/ontology/ontology";
import { useSearchSearch } from "@/gen/api/search/search";
import { useFindPages, useFinds } from "@/shared/api/reads";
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
  ["graph_activity", "/v1/graph_activity", () => useGraphActivity()],
  ["admin_health", "/v1/admin_health", () => useAdminHealth()],
  ["admin_instance_info", "/v1/admin_instance_info", () => useAdminInstanceInfo()],
  ["admin_problems", "/v1/admin_problems", () => useAdminProblems()],
  ["graph_doctor", "/v1/graph_doctor", () => useGraphDoctor()],
])("the %s hook is one GET of %s and hands back the parsed sample", async (call, url, hook) => {
  const { fetch, data } = await read(call, hook);
  expect(fetch.mock.calls[0]?.[0]).toBe(url);
  expect(fetch.mock.calls[0]?.[1]).toMatchObject({ method: "GET" });
  expect(data).toBeTruthy();
});

it("an entity is read by ref, with its options in the query", async () => {
  const { fetch } = await read("entity_read", () => useEntityRead({ ref: "a/b", full: true }));
  expect(fetch.mock.calls[0]?.[0]).toBe("/v1/entity_read?ref=a%2Fb&full=true");
});

it.each([
  [
    "graph_recent",
    "/v1/graph_recent",
    () => useGraphRecent({ limit: 5, since: "2026-12-01" }),
    { limit: 5, since: "2026-12-01" },
  ],
  ["graph_query", "/v1/graph_query", () => useGraphQuery({ type: "x", limit: 3 }), { type: "x", limit: 3 }],
  ["search_search", "/v1/search_search", () => useSearchSearch({ query: "foo" }), { query: "foo" }],
])("the %s hook is one POST of its arguments to %s", async (call, url, hook, args) => {
  const { fetch } = await read(call, hook);
  expect(fetch.mock.calls[0]?.[0]).toBe(url);
  expect(fetch.mock.calls[0]?.[1]).toMatchObject({ method: "POST", body: JSON.stringify(args) });
});

it("a batch of finds is one POST of {queries}", async () => {
  const { fetch } = await read("graph_query", () => useGraphQuery2({ queries: [{ type: "x" }] }), { results: [] });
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

it("pages of a find send the cursor in the body, and stop when next_cursor is absent", async () => {
  const page = sample("graph_query") as object;
  const fetch = vi.fn(async (_url: string, init?: RequestInit) => {
    const { cursor } = JSON.parse(String(init?.body)) as { cursor?: string };
    return new Response(JSON.stringify({ ...page, next_cursor: cursor ? null : "c2" }));
  });
  vi.stubGlobal("fetch", fetch);
  const { result } = renderHook(() => useFindPages({ type: "x" }), { wrapper });
  await waitFor(() => expect(result.current.isSuccess).toBe(true));
  expect(result.current.hasNextPage).toBe(true);
  await act(async () => {
    await result.current.fetchNextPage();
  });
  await waitFor(() => expect(result.current.data?.pages).toHaveLength(2));
  expect(fetch.mock.calls.map((call) => call[1]?.body)).toEqual([
    JSON.stringify({ type: "x" }),
    JSON.stringify({ type: "x", cursor: "c2" }),
  ]);
  expect(result.current.hasNextPage).toBe(false);
});

it("a query with enabled false sends nothing: the doctor until asked, an empty search", async () => {
  const fetch = answer({});
  vi.stubGlobal("fetch", fetch);
  renderHook(() => useSearchSearch({ query: "  " }, { query: { enabled: false } }), { wrapper });
  renderHook(() => useGraphDoctor({ query: { enabled: false } }), { wrapper });
  await new Promise((r) => setTimeout(r, 20));
  expect(fetch).not.toHaveBeenCalled();
});

it("a page lives 15 s before it asks again, the doctor and the ontology a minute (from the Orval config)", () => {
  expect(getGraphActivityQueryOptions().staleTime).toBe(15_000);
  expect(getGraphDoctorQueryOptions().staleTime).toBe(60_000);
  expect(getOntologyUiQueryOptions().staleTime).toBe(60_000);
});
