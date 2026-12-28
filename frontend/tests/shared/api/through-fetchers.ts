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

function fetcherOf(call: string): (args: unknown) => Promise<unknown> {
  const found = modules.map((m) => m[camel(call)]).find((f) => typeof f === "function");
  if (!found) throw new Error(`no generated fetcher for ${call}`);
  return found as (args: unknown) => Promise<unknown>;
}

export async function readThrough(call: string): Promise<unknown> {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(sample(call)))),
  );
  return fetcherOf(call)({});
}
