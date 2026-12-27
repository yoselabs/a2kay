import { expect, test } from "@playwright/test";
import { open, PROJECT } from "./probe";

// Defect 17: scrolled content shows through a gap above the sticky bar. The point just under the top edge, over the bar's middle,
// must belong to the bar. (The strategy names point 4,4; the bar is centred and capped, so its middle is the point that is the bar's.)
for (const path of ["/ui/k/source", PROJECT]) {
  test(`defect 17: nothing shows above the sticky bar when scrolled (${path})`, async ({ page }) => {
    await open(page, path);
    // Scroll inside the poll: a page still laying out under load can be too short to scroll on the first try.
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
