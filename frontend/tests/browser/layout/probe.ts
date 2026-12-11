import { expect, type Locator, type Page, test } from "@playwright/test";

// Shared by the layout probes (`just ui-browser`, strategy 2026-12-11 section 2): computed style and geometry read from the real page.
// A probe that is red today carries `test.fail(...)` with the bead of the fix ticket (`FIX`); that ticket removes the line.

/** The ticket whose fix turns a probe green; the annotation on every `test.fail` names it. */
const FIX = "a2kay-lsdg.30";

/**
 * Mark the running probe as a known defect: Playwright reports it as an expected failure and turns it into an error once the page is
 * fixed, so the fix ticket cannot forget to delete the call. Call it first in the test body.
 */
export function redUntilFixed(): void {
  test.fail(true, `known defect, red until ${FIX}: remove this call when the page is fixed`);
}

/** The project entity: a long code fence, an unbroken word, a list, h2-level sections and 8 children (backend/tools/contract/ui_vault.py). */
export const PROJECT = "/ui/e/project/anvil-v2";

/** Open a page and wait until it is drawn and its reads have settled, so geometry is measured on the final layout. */
export async function open(page: Page, path: string): Promise<void> {
  await page.goto(path);
  await expect(page.locator("main")).toBeVisible();
  await page.waitForLoadState("networkidle");
}

/** The body sheet of an entity page. */
export function body(page: Page): Locator {
  return page.getByRole("article", { name: "Body" });
}

/** One computed property of the first element a locator matches. */
export async function style(target: Locator, property: string): Promise<string> {
  return await target.evaluate((el, name) => getComputedStyle(el).getPropertyValue(name), property);
}

/** The colour a CSS custom property resolves to, in the form `getComputedStyle` writes a colour (so two can be compared as strings). */
export async function token(page: Page, name: string): Promise<string> {
  return await page.evaluate((variable) => {
    const probe = document.createElement("span");
    probe.style.color = `var(${variable})`;
    document.body.append(probe);
    const colour = getComputedStyle(probe).color;
    probe.remove();
    return colour;
  }, name);
}
