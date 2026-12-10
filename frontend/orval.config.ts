import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig } from "orval";

// Run from frontend/: `pnpm run gen` (GEN_OUT=<folder> pnpm exec orval --config orval.config.ts for the gate's temp folder).
// Types and valibot schemas only (ADR 0100): the client and the hooks are hand-written in src/shared/api/.
const out = process.env.GEN_OUT ?? "src/gen";
const input = {
  target: "../contract/openapi.json",
  // Orval accepts only [a-zA-Z0-9.-_] in a component key, and pydantic names a generic `Page[EdgeRow]`. Renamed in memory to
  // `PageEdgeRow`; the contract and the backend keep the pydantic name.
  override: {
    transformer: (spec: unknown) => JSON.parse(JSON.stringify(spec).replace(/Page\[(\w+)\]/g, "Page$1")),
  },
};

export default defineConfig({
  // The valibot schemas. `strict` makes a request body, path and query object refuse an unknown key; a reply stays lenient.
  // `generateReusableSchemas` emits one schema per component, so a `$ref` is a name, not a copy.
  schemas: {
    input,
    output: {
      client: "valibot",
      mode: "single",
      target: `${out}/valibot.ts`,
      override: {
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
