import { expect, test } from "@playwright/test";
import { open, token } from "./probe";

// Defect 10: every Tab stop of the Overview shows the 2 px accent ring, never the browser's default 1 px outline. The ring is an
// outline or a box-shadow spread (the kit draws it as `ring-2`); either counts, in the colour of `--ring`.
interface Look {
  what: string;
  outlineWidth: number;
  outlineStyle: string;
  outlineColor: string;
  shadow: string;
}

const MAX_STOPS = 450; // the pulse strip is 371 squares; a loop that never leaves the page is a defect, not a hang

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
        outlineWidth: parseFloat(css.outlineWidth),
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
    // The ring arrives through a transition (0.01 ms under reduced motion), and a loaded machine can be frames late: read the
    // focused element until it has its ring, up to a second. A ring that is really missing never appears.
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
