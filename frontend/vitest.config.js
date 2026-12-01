import { defineConfig } from "vitest/config";

// Headless, no DOM: the UI's logic is plain functions over plain data. The coverage floor is the measured value minus two
// points (a2kay-bde0.4); a floor only rises.
export default defineConfig({
  test: {
    include: ["tests/**/*.test.js"],
    environment: "node",
    coverage: {
      provider: "v8",
      include: ["*.js"],
      exclude: ["vitest.config.js", "markdown-it.js", "d3-force.js", "openapi-fetch.js"],
      reporter: ["text"],
      thresholds: { lines: 60.9, branches: 52.9 },
    },
  },
});
