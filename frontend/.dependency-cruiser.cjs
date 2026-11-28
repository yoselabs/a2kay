// The UI's layering (ADR 0078, a2kay-bde0): plain ES modules, served as they are. `just ui-arch` runs `depcruise` over them.
// One layer is the DOM: the page (app), pointer and tooltip handling (interact), the live canvas (livegraph) and the markdown
// renderer (markdown) touch the browser. Every other module is a plain function over plain data, so vitest runs it headless and
// no DOM module may be pulled into it. A new module is pure until it is named as a DOM module here.
const DOM = "app|interact|livegraph|markdown";
const VENDORED = "markdown-it|d3-force";

module.exports = {
  forbidden: [
    {
      name: "no-circular",
      severity: "error",
      comment: "A cycle between modules makes neither one loadable or testable alone.",
      from: {},
      to: { circular: true },
    },
    {
      name: "no-orphans",
      severity: "error",
      comment: "A module nothing imports is dead code. The page's entry (app.js, loaded by index.html) and the tools' config are the exceptions.",
      from: { orphan: true, pathNot: [`^(app|vitest\\.config)\\.js$`, "\\.d\\.ts$"] },
      to: {},
    },
    {
      name: "pure-not-to-dom",
      severity: "error",
      comment: "A pure module (graph, simulate, evolve, humanize, model, kindmap, dashboard, calendar, triage, panels, look, route, problems) never imports a DOM module.",
      from: { path: "^[^/]+\\.js$", pathNot: [`^(${DOM}|${VENDORED})\\.js$`] },
      to: { path: `^(${DOM})\\.js$` },
    },
    {
      name: "nothing-imports-the-entry",
      severity: "error",
      comment: "app.js is the page's entry; a module that imports it makes the entry a dependency.",
      from: {},
      to: { path: "^app\\.js$" },
    },
    {
      name: "vendored-only-through-wrappers",
      severity: "error",
      comment: "The vendored bundles are reached through one wrapper each (simulate.js for d3-force, markdown.js for markdown-it).",
      from: { pathNot: ["^simulate\\.js$", "^markdown\\.js$"] },
      to: { path: `^(${VENDORED})\\.js$` },
    },
  ],
  options: {
    doNotFollow: { path: "node_modules" },
    exclude: { path: "^(tests|scripts|node_modules)/" },
    tsPreCompilationDeps: false,
  },
};
