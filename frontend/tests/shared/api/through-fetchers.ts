// A recorded reply read the way the app reads it: through the generated fetcher of its verb, the mutator, and the reply schema
// the generated code hands the mutator. What a schema keeps or drops is what the fetcher returns.
import { vi } from "vitest";
import * as admin from "@/gen/api/admin/admin";
import * as entity from "@/gen/api/entity/entity";
import * as graph from "@/gen/api/graph/graph";
import * as meta from "@/gen/api/meta/meta";
import * as ontology from "@/gen/api/ontology/ontology";
import * as search from "@/gen/api/search/search";
import { sample } from "../../contract";

const modules: Record<string, unknown>[] = [admin, entity, graph, meta, ontology, search];
const camel = (call: string): string => call.replace(/_(\w)/g, (_, c: string) => c.toUpperCase());

/** `graph_query` is the generated `graphQuery`. */
function fetcherOf(call: string): (args: unknown) => Promise<unknown> {
  const found = modules.map((m) => m[camel(call)]).find((f) => typeof f === "function");
  if (!found) throw new Error(`no generated fetcher for ${call}`);
  return found as (args: unknown) => Promise<unknown>;
}

/** The recorded reply of `call`, answered by a stubbed `fetch`, parsed by the generated fetcher. The caller unstubs `fetch`. */
export async function readThrough(call: string): Promise<unknown> {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(sample(call)))),
  );
  return fetcherOf(call)({});
}
