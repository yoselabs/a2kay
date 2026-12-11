import { createServer } from "node:net";
import { defineConfig } from "@playwright/test";

// The real-browser lanes (epic a2kay-lsdg, strategy: docs/design/web-ui/ui-testing-strategy-2026-12.md). Two projects: `a11y`
// (`just a11y`, on demand, never in `just check` or `check-all`) and `browser` (`just ui-browser`: layout probes, in `check-all`). The server is the UI vault: a real a2kay over a seeded throwaway vault with fake
// models and the committed frontend/dist. The port is picked once, by the first process to load this file, and handed to the workers by env.
async function freePort(): Promise<number> {
  return await new Promise((resolve, reject) => {
    const probe = createServer();
    probe.once("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const address = probe.address();
      const port = typeof address === "object" && address !== null ? address.port : 0;
      probe.close(() => resolve(port));
    });
  });
}

process.env.A2KAY_UI_PORT ??= String(await freePort());
const port = process.env.A2KAY_UI_PORT;
const origin = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: "tests/browser",
  outputDir: "test-results/run",
  fullyParallel: true,
  workers: 4,
  forbidOnly: true,
  retries: 0,
  reporter: [["list"], ["./tests/browser/a11y/reporter.ts"]],
  use: { baseURL: origin, viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" },
  webServer: {
    command: `uv run --project ../backend python ../backend/tools/contract/ui_vault.py --serve --port ${port}`,
    url: `${origin}/healthz`,
    timeout: 120_000,
    reuseExistingServer: false,
    stdout: "ignore",
    // SIGTERM lets the seeder remove its throwaway vault folder; the default kill would leave one in the temp dir per run.
    gracefulShutdown: { signal: "SIGTERM", timeout: 5000 },
  },
  projects: [
    { name: "a11y", testMatch: "a11y/*.spec.ts" },
    { name: "browser", testMatch: "layout/*.spec.ts" },
  ],
});
