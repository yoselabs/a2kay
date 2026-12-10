import * as v from "valibot";
import { describe, expect, expectTypeOf, it } from "vitest";
import type { OntologyUiResponse } from "@/gen/types.gen";
import * as schemas from "@/gen/valibot.gen";
import { calls, refusals, sample } from "../../contract";

const pascal = (call: string): string => call.replace(/(^|_)(\w)/g, (_, __, c: string) => c.toUpperCase());
const schemaOf = (call: string): v.GenericSchema => {
  const found = (schemas as Record<string, unknown>)[`v${pascal(call)}Response`];
  if (!found) throw new Error(`no generated schema for ${call}`);
  return found as v.GenericSchema;
};

describe("the generated valibot schemas", () => {
  it.each(refusals())("a real %s refusal parses as the error envelope", (call) => {
    const result = v.safeParse(schemas.vErrorEnvelope, sample(call));
    expect(result.issues).toBeUndefined();
  });

  it.each(calls())("a real %s reply parses", (call) => {
    const result = v.safeParse(schemaOf(call), sample(call));
    expect(result.issues).toBeUndefined();
  });

  it("a find row keeps the keys of its fields, a string or a list each", () => {
    const page = sample("graph_query") as { items: Record<string, unknown>[] };
    const row = { ...page.items[0], fields: { a: "x", b: ["y", "z"] } };
    const result = v.safeParse(schemas.vFindPage, { ...page, items: [row] });
    expect(result.issues).toBeUndefined();
    expect((result.output as { items: { fields: unknown }[] }).items[0]?.fields).toEqual({ a: "x", b: ["y", "z"] });
  });

  it("a discovery call keeps the keys of its args", () => {
    const result = v.safeParse(schemas.vDiscoveryCall, { tool: "intro", args: { kind: "project", view: ["a", "b"] } });
    expect(result.output).toEqual({ tool: "intro", args: { kind: "project", view: ["a", "b"] } });
  });

  it("the generated schema and the generated type say the same shape (checked by tsc)", () => {
    expectTypeOf<v.InferOutput<typeof schemas.vOntologyUiResponse>>().toExtend<OntologyUiResponse>();
  });
});
