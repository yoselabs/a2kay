import { expect, test } from "@playwright/test";
import { open, token } from "./probe";

interface Look {
  what: string;
  outlineWidth: number;
  outlineStyle: string;
  outlineColor: string;
  shadow: string;
}

const MAX_STOPS = 450;

test("defect 10: every Tab stop of the Overview has a 2 px ring in the accent colour", async ({ page }) => {
  await open(page, "/ui/");
  await expect(page.getByRole("heading", { level: 1, name: "Overview" })).toBeVisible();
  const accent = await token(page, "--ring");
  const read = (): Promise<Look | null> =>
    page.evaluate(() => {
      const el = document.activeElement;
      if (!el || el === document.body) return null;
      const css = getComputedStyle(el);
      const name = el.getAttribute("aria-label") ?? (el.textContent ?? "").trim().slice(0, 30);
      return {
        what: `${el.tagName.toLowerCase()} "${name}"`,
        outlineWidth: Number.parseFloat(css.outlineWidth),
        outlineStyle: css.outlineStyle,
        outlineColor: css.outlineColor,
        shadow: css.boxShadow,
      };
    });
  const ringed = (look: Look): boolean => {
    const outline = look.outlineStyle !== "none" && look.outlineWidth >= 2 && look.outlineColor === accent;
    const shadow = look.shadow.split(/,(?![^(]*\))/).some((layer) => {
      const spread = Number(layer.match(/(-?[\d.]+)px\s*(?:inset)?\s*$/)?.[1] ?? 0);
      return layer.includes(accent) && spread >= 2;
    });
    return outline || shadow;
  };
  const bad: string[] = [];
  let stops = 0;
  for (; stops < MAX_STOPS; stops += 1) {
    await page.keyboard.press("Tab");
    let look = await read();
    for (const end = Date.now() + 1000; look !== null && !ringed(look) && Date.now() < end; ) look = await read();
    if (look === null) break;
    if (!ringed(look))
      bad.push(`${look.what}: outline ${look.outlineWidth}px ${look.outlineStyle} ${look.outlineColor}`);
  }
  expect(stops, "Tab never left the page").toBeLessThan(MAX_STOPS);
  expect(stops).toBeGreaterThan(5);
  expect(bad).toEqual([]);
});
