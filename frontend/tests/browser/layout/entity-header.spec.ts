import { expect, test } from "@playwright/test";
import { open, PROJECT } from "./probe";

// Defect 11: the field panel keeps the height of its rows beside a tall title, and a panel of few fields is not a tall well.
// The panel is the kit's field list (`data-slot="field-list"`, the one definition list of the header tile).
for (const [name, path] of [
  ["project with a long title", PROJECT],
  ["doc with two fields", "/ui/e/doc/anvil-brief"],
] as const) {
  test(`defect 11: the field panel is no taller than 1.5x its rows (${name})`, async ({ page }) => {
    await open(page, path);
    const panel = page.locator('dl[data-slot="field-list"]');
    await expect(panel).toBeVisible();
    const sizes = await panel.evaluate((dl) => {
      const rows = [...dl.children].map((el) => el.getBoundingClientRect());
      const content = Math.max(...rows.map((r) => r.bottom)) - Math.min(...rows.map((r) => r.top));
      return { panel: dl.getBoundingClientRect().height, content };
    });
    expect(sizes.content).toBeGreaterThan(0);
    expect(sizes.panel).toBeLessThanOrEqual(sizes.content * 1.5);
  });
}
