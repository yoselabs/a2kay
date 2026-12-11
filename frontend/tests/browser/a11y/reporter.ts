import { existsSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import type { FullConfig, FullResult, Reporter, Suite } from "@playwright/test/reporter";
import { type Finding, OUT, STATES, type StateResult } from "./states";

// Reads what the spec left in test-results/a11y, writes report.md and report.json beside it, and fails the run on a critical or serious
// finding (the exit code is the agent's signal; nothing else reads it). axe `impact` maps to the browser-pass scale: critical P1,
// serious P2, moderate and minor P3; `incomplete` (axe cannot decide) is `check`, for the manual list, never counted as a pass.
const SEVERITY: Record<string, string> = { critical: "P1", serious: "P2", moderate: "P3", minor: "P3" };
const LEVELS = ["P1", "P2", "P3", "check"] as const;

function level(f: Finding): string {
  return f.kind === "check" ? "check" : (SEVERITY[f.impact ?? ""] ?? "P3");
}

function cell(text: string, limit = 160): string {
  const flat = text.replace(/\|/g, "\\|").replace(/\s+/g, " ");
  return flat.length > limit ? `${flat.slice(0, limit - 1)}…` : flat;
}

function counts(results: StateResult[]): Record<string, number> {
  const total: Record<string, number> = { P1: 0, P2: 0, P3: 0, check: 0 };
  for (const r of results) for (const f of r.findings) total[level(f)] = (total[level(f)] ?? 0) + 1;
  return total;
}

function markdown(results: StateResult[]): string {
  const lines = [
    "# a11y report",
    "",
    "axe-core over the UI vault, 1440x900, reduced motion. P1 critical, P2 serious, P3 moderate and minor, check = axe cannot decide.",
    "",
  ];
  const total = counts(results);
  lines.push(
    "## Summary",
    "",
    "| page state | theme | P1 | P2 | P3 | check | passes |",
    "|---|---|---|---|---|---|---|",
  );
  for (const r of results) {
    const n = counts([r]);
    lines.push(`| ${r.state} | ${r.theme} | ${n.P1} | ${n.P2} | ${n.P3} | ${n.check} | ${r.passes} |`);
  }
  lines.push(`| **all** | | ${total.P1} | ${total.P2} | ${total.P3} | ${total.check} | |`, "");
  for (const state of STATES) {
    const mine = results.filter((r) => r.state === state.name);
    if (mine.length === 0) continue;
    lines.push(
      `## ${state.name} (${state.path})`,
      "",
      "| sev | theme | rule | selector | what | shot |",
      "|---|---|---|---|---|---|",
    );
    const rows = mine.flatMap((r) => r.findings.map((f) => ({ r, f })));
    rows.sort(
      (a, b) =>
        LEVELS.indexOf(level(a.f) as (typeof LEVELS)[number]) - LEVELS.indexOf(level(b.f) as (typeof LEVELS)[number]),
    );
    for (const { r, f } of rows) {
      lines.push(
        `| ${level(f)} | ${r.theme} | ${f.rule} | \`${cell(f.selector, 80)}\` | ${cell(f.summary || f.help)} | ${f.shot ?? ""} |`,
      );
    }
    if (rows.length === 0) lines.push("| | | | none | | |");
    lines.push("");
  }
  return lines.join("\n");
}

export default class A11yReporter implements Reporter {
  // Another lane (`just ui-browser`) runs through the same config: it neither erases nor writes the a11y report.
  private active = false;

  onBegin(_config: FullConfig, suite: Suite): void {
    this.active = suite.allTests().some((test) => test.parent.project()?.name === "a11y");
    if (this.active) rmSync(OUT, { recursive: true, force: true });
  }

  async onEnd(result: FullResult): Promise<{ status: FullResult["status"] } | undefined> {
    if (!this.active || !existsSync(OUT)) return undefined;
    const raw = readdirSync(OUT).filter((name) => name.endsWith(".raw.json"));
    const results: StateResult[] = raw.map((name) => JSON.parse(readFileSync(`${OUT}/${name}`, "utf8")));
    const order = STATES.map((s) => s.name);
    results.sort((a, b) => order.indexOf(a.state) - order.indexOf(b.state) || a.theme.localeCompare(b.theme));
    for (const name of raw) rmSync(`${OUT}/${name}`);
    writeFileSync(`${OUT}/report.md`, markdown(results));
    writeFileSync(`${OUT}/report.json`, JSON.stringify(results, null, 2));
    const total = counts(results);
    console.log(
      `a11y: ${results.length} page states, P1 ${total.P1}, P2 ${total.P2}, P3 ${total.P3}, check ${total.check}; report: frontend/${OUT}/report.md`,
    );
    const failed = (total.P1 ?? 0) + (total.P2 ?? 0) > 0;
    return failed && result.status === "passed" ? { status: "failed" } : undefined;
  }
}
