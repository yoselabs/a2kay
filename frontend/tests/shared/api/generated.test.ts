import * as v from "valibot";
import { afterEach, describe, expect, expectTypeOf, it, vi } from "vitest";
import type { UiModel } from "@/gen/types";
import * as schemas from "@/gen/valibot/index.valibot";
import { calls, refusals, sample } from "../../contract";
import { readThrough } from "./through-fetchers";

afterEach(() => vi.unstubAllGlobals());

describe("the generated valibot schemas", () => {
  it.each(refusals())("a real %s refusal parses as the error envelope", (call) => {
    const result = v.safeParse(schemas.ErrorEnvelope, sample(call));
    expect(result.issues).toBeUndefined();
  });

  it.each(calls())("a real %s reply parses, read through its generated fetcher", async (call) => {
    expect(await readThrough(call)).toBeTruthy();
  });

  it("a find row keeps the keys of its fields, a string or a list each", () => {
    const page = sample("graph_query") as { items: Record<string, unknown>[] };
    const row = { ...page.items[0], fields: { a: "x", b: ["y", "z"] } };
    const result = v.safeParse(schemas.FindPage, { ...page, items: [row] });
    expect(result.issues).toBeUndefined();
    expect((result.output as { items: { fields: unknown }[] }).items[0]?.fields).toEqual({ a: "x", b: ["y", "z"] });
  });

  it("a discovery call keeps the keys of its args", () => {
    const result = v.safeParse(schemas.DiscoveryCall, { tool: "intro", args: { kind: "project", view: ["a", "b"] } });
    expect(result.output).toEqual({ tool: "intro", args: { kind: "project", view: ["a", "b"] } });
  });

  it("the generated schema and the generated type say the same shape (checked by tsc)", () => {
    expectTypeOf<v.InferOutput<typeof schemas.UiModel>>().toExtend<UiModel>();
  });
});
