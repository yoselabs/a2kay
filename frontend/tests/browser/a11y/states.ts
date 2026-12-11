export type Theme = "light" | "dark";

export interface PageState {
  name: string;
  path: string;
}

// The four main routes of the UI vault (backend/tools/contract/ui_vault.py); the ids come from its titles.
export const STATES: PageState[] = [
  { name: "overview", path: "/ui/" },
  { name: "kind-source", path: "/ui/k/source" },
  { name: "entity-project", path: "/ui/e/project/anvil-v2" },
  { name: "entity-not-found", path: "/ui/e/project/no-such-project" },
];

export const THEMES: Theme[] = ["light", "dark"];

// Where a spec leaves what it found and the reporter reads it from (the folder `just a11y` prints).
export const OUT = "test-results/a11y";

// Tag names as axe-core knows them; `wcag22aa` is the 2.2 AA set (axe-core 4.5 and later).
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
  // axe's own answer, whole: violations and incomplete as returned, and the ids of the rules that passed.
  axe: { violations: unknown[]; incomplete: unknown[]; passes: string[] };
}
