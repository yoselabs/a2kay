import { expect, type Locator, type Page } from "@playwright/test";

export const PROJECT = "/ui/e/project/anvil-v2";

export async function open(page: Page, path: string): Promise<void> {
  await page.goto(path);
  await expect(page.locator("main")).toBeVisible();
  await page.waitForLoadState("networkidle");
}

export function body(page: Page): Locator {
  return page.getByRole("article", { name: "Body" });
}

export async function style(target: Locator, property: string): Promise<string> {
  return await target.evaluate((el, name) => getComputedStyle(el).getPropertyValue(name), property);
}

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
