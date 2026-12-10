import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import * as v from "valibot";
import { afterEach, expect, it, vi } from "vitest";
import { vOntologyUiResponse } from "@/gen/valibot.gen";
import { ApiError, apiGet } from "@/shared/api/client";
import { useOntologyUi } from "@/shared/api/ontology";
import { sample } from "../../contract";

const answer = (body: unknown, status = 200) =>
  vi.fn(async (_url: string) => new Response(JSON.stringify(body), { status }));
afterEach(() => vi.unstubAllGlobals());

it("a read is one GET to /v1/<verb> with the query encoded and an absent value left out", async () => {
  const fetch = answer(sample("ontology_ui"));
  vi.stubGlobal("fetch", fetch);
  await apiGet("ontology_ui", vOntologyUiResponse, { a: 1, b: undefined, c: "x y" });
  expect(fetch.mock.calls[0]?.[0]).toBe("/v1/ontology_ui?a=1&c=x+y");
});

it("a refusal becomes an ApiError with the envelope's code and hint, and a body that is no envelope still does", async () => {
  vi.stubGlobal(
    "fetch",
    answer({ code: "not_found", message: "no such thing", hint: "try find", retryable: false }, 404),
  );
  await expect(apiGet("entity_read", vOntologyUiResponse)).rejects.toMatchObject({
    status: 404,
    code: "not_found",
    hint: "try find",
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string) => new Response("<html>bad gateway</html>", { status: 502 })),
  );
  const error = await apiGet("entity_read", vOntologyUiResponse).catch((e: unknown) => e);
  expect(error).toBeInstanceOf(ApiError);
  expect(error).toMatchObject({ status: 502, code: "http_error" });
});

it("a reply that does not fit the contract is refused, not drawn", async () => {
  vi.stubGlobal("fetch", answer({ kinds: [{ name: 7 }] }));
  await expect(apiGet("ontology_ui", vOntologyUiResponse)).rejects.toBeInstanceOf(v.ValiError);
});

it("the ontology hook reads ontology_ui and hands back the parsed reply", async () => {
  vi.stubGlobal("fetch", answer(sample("ontology_ui")));
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      {children}
    </QueryClientProvider>
  );
  const { result } = renderHook(() => useOntologyUi(), { wrapper });
  await waitFor(() => expect(result.current.isSuccess).toBe(true));
  expect(result.current.data?.kinds?.length).toBeGreaterThan(0);
});
