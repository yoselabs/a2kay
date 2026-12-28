import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig, type InputTransformerFn } from "orval";

const out = process.env.GEN_OUT ?? "src/gen";
const mutator = join(out, "..", "shared", "api", "mutator.ts");

const FRESH = 15_000;

const transformer: InputTransformerFn = (spec) => {
  const renamed: typeof spec = JSON.parse(JSON.stringify(spec).replace(/Page\[(\w+)\]/g, "Page$1"));
  for (const item of Object.values(renamed.paths ?? {})) if (item.get) delete item.post;
  return renamed;
};
const input = { target: "../contract/openapi.json", override: { transformer } };

export default defineConfig({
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
        fetch: { runtimeValidation: true, includeHttpResponseReturnType: false },
        query: { useQuery: true, options: { staleTime: FRESH } },
        operations: {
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
