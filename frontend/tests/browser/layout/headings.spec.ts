import { expect, test } from "@playwright/test";
import { open, style } from "./probe";

// Defect 5 (and 13): Tailwind's reset takes the weight off every heading; the design wants them bold.
const BOLD = 700;

test("defect 5: the page title and the section heads are bold", async ({ page }) => {
  await open(page, "/ui/");
  const title = page.getByRole("heading", { level: 1, name: "Overview" });
  await expect(title).toBeVisible();
  expect(Number(await style(title, "font-weight"))).toBeGreaterThanOrEqual(BOLD);
  const sections = page.getByRole("main").getByRole("heading", { level: 2 });
  await expect(sections.first()).toBeVisible();
  const weights = await sections.evaluateAll((all) => all.map((el) => Number(getComputedStyle(el).fontWeight)));
  expect(weights.length).toBeGreaterThan(2);
  for (const weight of weights) expect(weight).toBeGreaterThanOrEqual(BOLD);
});

test("defect 5: the heading of an error tile is bold", async ({ page }) => {
  await page.route("**/v1/graph_recent*", (route) => route.abort());
  await open(page, "/ui/");
  const tile = page
    .getByRole("alert")
    .filter({ hasText: /could not load/i })
    .first();
  await expect(tile).toBeVisible();
  const heading = tile.getByRole("heading");
  expect(Number(await style(heading, "font-weight"))).toBeGreaterThanOrEqual(BOLD);
});

test("defect 5: the entity page title is bold", async ({ page }) => {
  await open(page, "/ui/e/project/anvil-v2");
  const title = page.getByRole("heading", { level: 1 });
  expect(Number(await style(title, "font-weight"))).toBeGreaterThanOrEqual(BOLD);
});
