// Key-intact round trip (a2kay-lsdg.20): every recorded reply in contract/samples must come out of its generated valibot schema
// with every key it went in with. A schema that strips or empties a key (the `v.object({})` bug) fails here, not in production.
import { readdirSync } from "node:fs";
import { resolve } from "node:path";
import * as v from "valibot";
import { describe, expect, it } from "vitest";
import * as schemas from "@/gen/valibot";
import { calls, refusals, sample } from "../../contract";

const pascal = (call: string): string => call.replace(/(^|_)(\w)/g, (_, __, c: string) => c.toUpperCase());
// Generated-schema naming lives in this one line: Orval writes the component name (`FindPage`) and `<Call>Response` for a reply.
const schema = (type: string): v.GenericSchema => {
  const found = (schemas as Record<string, unknown>)[type];
  if (!found) throw new Error(`no generated schema for ${type}`);
  return found as v.GenericSchema;
};

const samplesDir = resolve(import.meta.dirname, "../../../../contract/samples");

/** Every key and value present in `input` must be present, equal and as non-empty in `output`. Extra output keys (defaults) are fine. */
function lostKeys(input: unknown, output: unknown, path = "$"): string[] {
  if (Array.isArray(input)) {
    if (!Array.isArray(output)) return [`${path}: array became ${typeof output}`];
    if (output.length !== input.length) return [`${path}: array length ${input.length} -> ${output.length}`];
    return input.flatMap((item, i) => lostKeys(item, output[i], `${path}[${i}]`));
  }
  if (input !== null && typeof input === "object") {
    if (output === null || typeof output !== "object" || Array.isArray(output))
      return [`${path}: object became ${output === null ? "null" : typeof output}`];
    return Object.entries(input).flatMap(([key, value]) =>
      key in output
        ? lostKeys(value, (output as Record<string, unknown>)[key], `${path}.${key}`)
        : [`${path}.${key}: key dropped`],
    );
  }
  return Object.is(input, output) ? [] : [`${path}: ${JSON.stringify(input)} -> ${JSON.stringify(output)}`];
}

describe("generated schemas keep every key of the recorded replies", () => {
  it("the refusals are samples, and every other sample is a call", () => {
    expect([...calls(), ...refusals()].sort()).toEqual(
      readdirSync(samplesDir)
        .map((f) => f.replace(/\.json$/, ""))
        .sort(),
    );
  });

  it.each(refusals())("refusal %s parses as ErrorEnvelope with every key", (call) => {
    const result = v.safeParse(schema("ErrorEnvelope"), sample(call));
    expect(result.issues).toBeUndefined();
    expect(lostKeys(sample(call), result.output)).toEqual([]);
  });

  it.each(calls())("reply %s parses and keeps every key", (call) => {
    const result = v.safeParse(schema(`${pascal(call)}Response`), sample(call));
    expect(result.issues).toBeUndefined();
    expect(lostKeys(sample(call), result.output)).toEqual([]);
  });

  it("a find row keeps the keys of its fields, a string or a list each", () => {
    const page = sample("graph_query") as { items: Record<string, unknown>[] };
    const row = { ...page.items[0], fields: { a: "x", b: ["y", "z"] } };
    const input = { ...page, items: [row] };
    const result = v.safeParse(schema("FindPage"), input);
    expect(result.issues).toBeUndefined();
    expect((result.output as { items: { fields: unknown }[] }).items[0]?.fields).toEqual({ a: "x", b: ["y", "z"] });
    expect(lostKeys(input, result.output)).toEqual([]);
  });

  it("a discovery call keeps the keys of its args (values are a string or a list, per the contract)", () => {
    const input = { tool: "intro", args: { k: "1", l: ["a"] } };
    const result = v.safeParse(schema("DiscoveryCall"), input);
    expect(result.issues).toBeUndefined();
    expect(lostKeys(input, result.output)).toEqual([]);
  });

  it("a discovery call refuses a number arg, as the contract says (args: {k: 1})", () => {
    const result = v.safeParse(schema("DiscoveryCall"), { tool: "intro", args: { k: 1 } });
    expect(result.issues).toBeDefined();
  });

  it("the checker itself fails on a stripped key and on an emptied list", () => {
    expect(lostKeys({ a: 1, b: { c: 2 } }, { a: 1, b: {} })).toEqual(["$.b.c: key dropped"]);
    expect(lostKeys({ a: [1] }, { a: [] })).toEqual(["$.a: array length 1 -> 0"]);
    expect(lostKeys({ a: "x" }, { a: null })).toEqual(['$.a: "x" -> null']);
  });
});
