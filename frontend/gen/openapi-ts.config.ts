import { defineConfig } from "@hey-api/openapi-ts";

// Run from the repo root: GEN_OUT=<folder> openapi-ts -f frontend/gen/openapi-ts.config.ts
//
// Why the `object` resolver: the valibot plugin (0.99.0) reads an object's `additionalProperties` only when that
// schema carries a plain `type`. A `$ref` or a union (`dict[str, str | list[str]]`) carries none, so the plugin
// falls through to `v.object({})`, which strips every key at runtime. This node keeps the plugin's own record
// output and drops that guard. Drop the override once the plugin handles it (a2kay-lsdg.20).
export default defineConfig({
  input: "./contract/openapi.json",
  output: { path: process.env.GEN_OUT ?? "frontend/src/gen", module: { extension: ".ts" }, clean: true, entryFile: false },
  plugins: [
    "@hey-api/typescript",
    {
      name: "valibot",
      "~resolvers": {
        object(ctx: any) {
          ctx.nodes.additionalProperties = (c: any) => {
            const extra = c.schema.additionalProperties;
            if (!extra) return undefined;
            if (extra.type === "never") return null;
            const result = c.walk(extra, { path: c.path, plugin: c.plugin });
            c._childResults.push(result);
            return c.pipes.toNode(result.pipes, c.plugin);
          };
          return ctx.nodes.base(ctx);
        },
      },
    },
  ],
});
