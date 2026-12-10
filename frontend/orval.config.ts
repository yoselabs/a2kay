import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig, type InputTransformerFn } from "orval";

// Run from frontend/: `pnpm run gen` (the gate runs it with GEN_OUT=<temp>/frontend/src/gen, after copying the mutator to
// <temp>/frontend/src/shared/api/ so the generated import of it is the same relative path as here).
// Generated: the types, the valibot schemas, and one TanStack Query hook per read verb (ADR 0100). Every request goes through the
// one hand-written mutator, `src/shared/api/mutator.ts`, which validates the reply by the schema each operation hands it.
const out = process.env.GEN_OUT ?? "src/gen";
const mutator = join(out, "..", "shared", "api", "mutator.ts");

/** What a page may live with before it asks again: the vault changes by the minute, not by the second. */
const FRESH = 15_000;

const transformer: InputTransformerFn = (spec) => {
  // Orval accepts only [a-zA-Z0-9.-_] in a component key, and pydantic names a generic `Page[EdgeRow]`. Renamed in memory to
  // `PageEdgeRow`; the contract and the backend keep the pydantic name.
  const renamed: typeof spec = JSON.parse(JSON.stringify(spec).replace(/Page\[(\w+)\]/g, "Page$1"));
  // A verb with a GET also has a POST twin of the same reply (`<verb>_post`); the UI reads by GET, so the twin is not generated.
  // The verbs that are POST only (`find`, `recent`, `search`: arguments too rich for a query string) keep it.
  for (const item of Object.values(renamed.paths ?? {})) if (item.get) delete item.post;
  return renamed;
};
const input = { target: "../contract/openapi.json", override: { transformer } };

export default defineConfig({
  // The hooks, with the valibot schemas they validate by. `strict` makes a request body, path and query object refuse an unknown
  // key; a reply stays lenient. `generateReusableSchemas` emits one schema per component, so a `$ref` is a name, not a copy.
  // `tags-split`: one file per tag (`api/graph/graph.ts`), the schemas shared in one file; an area imports the tag it reads.
  hooks: {
    input,
    output: {
      client: "react-query",
      httpClient: "fetch",
      mode: "tags-split",
      target: `${out}/api`,
      schemas: { path: `${out}/valibot`, type: "valibot" },
      clean: true,
      override: {
        mutator: { path: mutator, name: "apiFetch" },
        includeSchemaInArguments: true,
        // `runtimeValidation` makes the fetcher carry its reply schema (`includeSchemaInArguments`); the mutator parses by it.
        // The reply is the bare payload, not Orval's `{data, status, headers}` envelope.
        fetch: { runtimeValidation: true, includeHttpResponseReturnType: false },
        // `useQuery: true` makes the POST reads queries too. `options` is emitted into every `queryOptions`: the global staleTime,
        // and a longer one for the verbs that change rarely or cost O(vault).
        query: { useQuery: true, options: { staleTime: FRESH } },
        operations: {
          // `find` read page after page: the cursor goes in the POST body. `getNextPageParam` is not configured here: Orval
          // writes it as a string, so the call site passes it (`useFindPages`).
          graph_query: {
            query: {
              useInfinite: true,
              useInfiniteQueryParam: "cursor",
              useInfiniteQueryParamLocation: "body",
              options: { staleTime: FRESH },
            },
          },
          graph_doctor: { query: { options: { staleTime: 60_000 } } },
          ontology_ui: { query: { options: { staleTime: 60_000 } } },
        },
        valibot: {
          generateReusableSchemas: true,
          unsupported: "warn",
          strict: { body: true, param: true, query: true, response: false },
        },
      },
    },
  },
  // The types. Orval has no client-less mode, so this project writes an operations file too; it goes to the temp folder and is
  // never read.
  types: {
    input,
    output: {
      client: "fetch",
      mode: "single",
      target: join(tmpdir(), "a2kay-orval-operations", "operations.ts"),
      schemas: { path: `${out}/types.ts`, mode: "single", type: "typescript" },
    },
  },
});
