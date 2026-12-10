import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  plugins: [react()],
  test: {
    environment: "happy-dom",
    include: ["tests/**/*.test.{ts,tsx}"],
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      // the kit is shadcn CLI output: its own tests are shadcn's, and most of it is not used yet
      exclude: ["src/main.tsx", "src/gen/**", "src/shared/ui/*.tsx"],
      reporter: ["text"],
      thresholds: { statements: 93, branches: 82, functions: 92, lines: 94 },
    },
  },
});
