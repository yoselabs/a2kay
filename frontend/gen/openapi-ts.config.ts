import { defineConfig } from "@hey-api/openapi-ts";

// Run from the repo root: GEN_OUT=<folder> openapi-ts -f frontend/gen/openapi-ts.config.ts
export default defineConfig({
  input: "./contract/openapi.json",
  output: { path: process.env.GEN_OUT ?? "frontend/src/gen", module: { extension: ".ts" }, clean: true, entryFile: false },
  plugins: ["@hey-api/typescript", "valibot"],
});
