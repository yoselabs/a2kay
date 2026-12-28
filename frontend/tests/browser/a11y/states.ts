export type Theme = "light" | "dark";

export interface PageState {
  name: string;
  path: string;
}

export const STATES: PageState[] = [
  { name: "overview", path: "/ui/" },
  { name: "kind-source", path: "/ui/k/source" },
  { name: "entity-project", path: "/ui/e/project/anvil-v2" },
  { name: "entity-not-found", path: "/ui/e/project/no-such-project" },
];

export const THEMES: Theme[] = ["light", "dark"];

export const OUT = "test-results/a11y";

export const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];

export type Impact = "critical" | "serious" | "moderate" | "minor";

export interface Finding {
  kind: "violation" | "check";
  impact: Impact | null;
  rule: string;
  help: string;
  selector: string;
  summary: string;
  shot: string | null;
}

export interface StateResult {
  state: string;
  theme: Theme;
  path: string;
  passes: number;
  findings: Finding[];
  axe: { violations: unknown[]; incomplete: unknown[]; passes: string[] };
}
