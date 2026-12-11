import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import * as v from "valibot";
import { afterEach, expect, it, vi } from "vitest";
import { entityRead, useEntityRead } from "@/gen/api/entity/entity";
import { useOntologyUi } from "@/gen/api/ontology/ontology";
import { ApiError } from "@/shared/api/mutator";
import { refusals, sample } from "../../contract";

const answer = (body: unknown, status = 200) =>
  vi.fn(async (_url: string, _init?: RequestInit) => new Response(JSON.stringify(body), { status }));
afterEach(() => vi.unstubAllGlobals());
const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    {children}
  </QueryClientProvider>
);
/** The error a hook settles on: the hook is rendered and waited on until its query fails. */
const failure = async (hook: () => { isError: boolean; error: unknown }): Promise<unknown> => {
  const { result } = renderHook(hook, { wrapper });
  await waitFor(() => expect(result.current.isError).toBe(true));
  return result.current.error;
};

it("a read is one GET to /v1/<verb> with the query encoded and an absent value left out", async () => {
  const fetch = answer(sample("entity_read"));
  vi.stubGlobal("fetch", fetch);
  await entityRead({ ref: "a b", section: undefined, full: true });
  expect(fetch.mock.calls[0]?.[0]).toBe("/v1/entity_read?ref=a+b&full=true");
});

it("a refusal becomes an ApiError with the status, the envelope's code and hint", async () => {
  vi.stubGlobal(
    "fetch",
    answer({ code: "not_found", message: "no such thing", hint: "try find", retryable: false }, 404),
  );
  const error = await failure(() => useEntityRead({ ref: "a/b" }));
  expect(error).toBeInstanceOf(ApiError);
  expect(error).toMatchObject({ status: 404, code: "not_found", hint: "try find" });
});

it.each(refusals())("a real %s refusal is an ApiError with its typed code and status 403", async (call) => {
  vi.stubGlobal("fetch", answer(sample(call), 403));
  const error = await failure(() => useEntityRead({ ref: "a/b" }));
  expect(error).toBeInstanceOf(ApiError);
  expect(error).toMatchObject({ status: 403, code: "private_withheld" });
});

it("a body that is no envelope is still an ApiError, with the code http_error", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("<html>bad gateway</html>", { status: 502 })),
  );
  const error = await failure(() => useEntityRead({ ref: "a/b" }));
  expect(error).toBeInstanceOf(ApiError);
  expect(error).toMatchObject({ status: 502, code: "http_error" });
});

it("a reply that does not fit the contract is a ValiError, not data to draw", async () => {
  vi.stubGlobal("fetch", answer({ kinds: [{ name: 7 }] }));
  expect(await failure(() => useOntologyUi())).toBeInstanceOf(v.ValiError);
});

it("the ontology hook reads ontology_ui and hands back the parsed reply", async () => {
  vi.stubGlobal("fetch", answer(sample("ontology_ui")));
  const { result } = renderHook(() => useOntologyUi(), { wrapper });
  await waitFor(() => expect(result.current.isSuccess).toBe(true));
  expect(result.current.data?.kinds?.length).toBeGreaterThan(0);
});
