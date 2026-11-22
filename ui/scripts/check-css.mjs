// The committed stylesheet is what Tailwind builds from its source (ADR 0078 item 6): `npm run ui-css` rewrites it.
// Builds into a temp directory, compares, and exits 1 on a difference.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const ui = fileURLToPath(new URL("..", import.meta.url));
const dir = mkdtempSync(join(tmpdir(), "a2kay-css-"));
try {
  const built = join(dir, "style.css");
  execFileSync(join(ui, "node_modules", ".bin", "tailwindcss"), ["-i", join(ui, "tailwind.css"), "-o", built, "--minify"], {
    stdio: ["ignore", "ignore", "inherit"],
  });
  if (readFileSync(built, "utf8") !== readFileSync(join(ui, "style.css"), "utf8")) {
    console.error("style.css is stale: run `npm run ui-css`");
    process.exit(1);
  }
} finally {
  rmSync(dir, { recursive: true, force: true });
}
