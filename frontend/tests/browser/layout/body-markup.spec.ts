import { expect, test } from "@playwright/test";
import { body, open, PROJECT, redUntilFixed, style } from "./probe";

// Defect 4: the Markdown body keeps its markup (headings, list markers, a code block that scrolls inside the sheet) and the block
// that scrolls can be reached from the keyboard (a11y report P2, axe `scrollable-region-focusable`).

test("defect 4: a body heading differs from body text in weight or size", async ({ page }) => {
  await open(page, PROJECT);
  const sheet = body(page);
  const heading = sheet.getByRole("heading", { name: "What" });
  const text = sheet.locator("p").first();
  const [hw, hs, tw, ts] = await Promise.all([
    style(heading, "font-weight"),
    style(heading, "font-size"),
    style(text, "font-weight"),
    style(text, "font-size"),
  ]);
  expect(`${hw} ${hs}`).not.toBe(`${tw} ${ts}`);
  expect(Number(hw)).toBeGreaterThan(Number(tw));
});

test("defect 4: a body list shows its markers", async ({ page }) => {
  await open(page, PROJECT);
  const list = body(page).getByRole("list").filter({ hasText: "list item one" });
  await expect(list).toBeVisible();
  expect(await style(list, "list-style-type")).not.toBe("none");
  expect(await style(list.getByRole("listitem").first(), "display")).toBe("list-item");
  expect(parseFloat(await style(list, "padding-left"))).toBeGreaterThan(0);
});

test("defect 4: a code block scrolls inside the sheet", async ({ page }) => {
  await open(page, PROJECT);
  const pre = body(page).locator("pre");
  await expect(pre).toBeVisible();
  expect(["auto", "scroll"]).toContain(await style(pre, "overflow-x"));
  const box = await pre.evaluate((el) => ({ scroll: el.scrollWidth, client: el.clientWidth }));
  expect(box.scroll).toBeGreaterThan(box.client);
});

test("a11y P2 scrollable-region-focusable: a code block that scrolls can take keyboard focus", async ({ page }) => {
  redUntilFixed();
  await open(page, PROJECT);
  const pre = body(page).locator("pre");
  await expect(pre).toBeVisible();
  await expect(pre).toHaveAttribute("tabindex", "0");
});

test("defect 14: body text does not hyphenate by itself", async ({ page }) => {
  await open(page, PROJECT);
  const text = body(page).locator("p").first();
  await expect(text).toBeVisible();
  expect(await style(text, "hyphens")).toBe("manual");
});
