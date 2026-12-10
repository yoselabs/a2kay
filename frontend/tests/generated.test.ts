import * as v from "valibot";
import { describe, expect, expectTypeOf, it } from "vitest";
import type { OntologyUiResponse } from "../src/gen/types.gen";
import * as schemas from "../src/gen/valibot.gen";
import { calls, refusals, sample } from "./contract";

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

  it("the generated schema and the generated type say the same shape (checked by tsc)", () => {
    expectTypeOf<v.InferOutput<typeof schemas.vOntologyUiResponse>>().toExtend<OntologyUiResponse>();
  });
});
