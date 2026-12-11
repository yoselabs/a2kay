import { expect, test } from "@playwright/test";
import { body, open, PROJECT, redUntilFixed } from "./probe";

// Defect 1 (browser pass 2026-12-11): a long code-fence line or an unbroken word must scroll or wrap inside the sheet, never widen the page.
for (const width of [1440, 390]) {
  test(`defect 1: the project page does not scroll sideways at ${width} px`, async ({ page }) => {
    if (width === 390) redUntilFixed();
    await page.setViewportSize({ width, height: 900 });
    await open(page, PROJECT);
    await expect(body(page).locator("pre")).toBeVisible();
    const widths = await page.evaluate(() => ({
      page: document.documentElement.scrollWidth,
      window: window.innerWidth,
    }));
    expect(widths.page).toBeLessThanOrEqual(widths.window);
  });
}

test("defect 1: the unbroken word wraps inside the sheet at 390 px", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 900 });
  await open(page, PROJECT);
  const sheet = body(page);
  await expect(sheet.getByText(/Averyveryvery/)).toBeVisible();
  const outside = await sheet.evaluate((el) => {
    const edge = el.getBoundingClientRect().right;
    return [...el.querySelectorAll("p")].filter((p) => p.getBoundingClientRect().right > edge + 1).length;
  });
  expect(outside).toBe(0);
});
