import { expect, test } from "@playwright/test";
import { open, PROJECT } from "./probe";

for (const path of ["/ui/k/source", PROJECT]) {
  test(`defect 17: nothing shows above the sticky bar when scrolled (${path})`, async ({ page }) => {
    await open(page, path);
    await expect
      .poll(() =>
        page.evaluate(() => {
          window.scrollTo(0, 400);
          return window.scrollY;
        }),
      )
      .toBeGreaterThan(0);
    const owner = await page.evaluate(() => {
      const bar = document.querySelector("header");
      if (!bar) return "no header";
      const middle = bar.getBoundingClientRect();
      const hit = document.elementFromPoint(middle.left + middle.width / 2, 4);
      return hit?.closest("header") === bar ? "bar" : (hit?.tagName ?? "nothing");
    });
    expect(owner).toBe("bar");
  });
}
