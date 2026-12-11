import { mkdirSync, writeFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { type Finding, type Impact, OUT, STATES, type StateResult, TAGS, THEMES } from "./states";

type Results = Awaited<ReturnType<AxeBuilder["analyze"]>>;
type Rule = Results["violations"][number];

const SHOTS_PER_RUN = 25;

function selectorOf(target: unknown): string {
  return Array.isArray(target) ? target.map(String).join(" >> ") : String(target);
}

async function shoot(page: Page, selector: string, file: string): Promise<string | null> {
  try {
    await page
      .locator(selector)
      .first()
      .screenshot({ path: `${OUT}/${file}`, timeout: 3000 });
    return file;
  } catch {
    return null; // a node off screen or detached has no picture; the selector still names it
  }
}

async function findings(page: Page, rules: Rule[], kind: Finding["kind"], stem: string): Promise<Finding[]> {
  const out: Finding[] = [];
  let shots = 0;
  for (const rule of rules) {
    for (const node of rule.nodes) {
      const selector = selectorOf(node.target[0]);
      const shot = shots < SHOTS_PER_RUN ? await shoot(page, selector, `${stem}-${rule.id}-${shots}.png`) : null;
      if (shot) shots += 1;
      out.push({
        kind,
        impact: (node.impact ?? rule.impact ?? null) as Impact | null,
        rule: rule.id,
        help: rule.help,
        selector,
        summary: (node.failureSummary ?? "").replace(/\s+/g, " ").trim(),
        shot,
      });
    }
  }
  return out;
}

for (const state of STATES) {
  for (const theme of THEMES) {
    test(`${state.name} ${theme}`, async ({ page }) => {
      await page.addInitScript((value) => localStorage.setItem("a2kay-theme", value), theme);
      await page.emulateMedia({ reducedMotion: "reduce", colorScheme: theme });
      await page.goto(state.path);
      await page.locator("main").first().waitFor();
      await page.waitForLoadState("networkidle");
      // The theme must have applied before axe reads colours: a run that is not dark would repeat the light one.
      await expect(page.locator("html")).toHaveClass(theme === "dark" ? /\bdark\b/ : /^(?!.*\bdark\b).*$/);
      mkdirSync(OUT, { recursive: true });
      const stem = `${state.name}-${theme}`;
      const results = await new AxeBuilder({ page }).withTags(TAGS).analyze();
      const all = [
        ...(await findings(page, results.violations, "violation", stem)),
        ...(await findings(page, results.incomplete, "check", `${stem}-check`)),
      ];
      const result: StateResult = {
        state: state.name,
        theme,
        path: state.path,
        passes: results.passes.length,
        findings: all,
        axe: {
          violations: results.violations,
          incomplete: results.incomplete,
          passes: results.passes.map((rule) => rule.id),
        },
      };
      writeFileSync(`${OUT}/${stem}.raw.json`, JSON.stringify(result, null, 2));
    });
  }
}
