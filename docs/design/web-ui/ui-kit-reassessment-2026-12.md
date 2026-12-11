# Web UI styling and UI kit reassessment (2026-12-11)

Status: all of S1 to S10 done 2026-12-11 (uncommitted at the time of writing). S5 to S7: Overview, kind list and Entity on utilities and shadcn parts. S8: `components.css`, `palette.css`, `shared/ui/legacy/` and `shared/ui/surface.tsx` deleted; the old token aliases gone from `theme.css`; `index.css` is the Tailwind entry; `base.css` keeps the page font and colours, the 80 px bottom padding, the selection and reduced motion; the three css files left are `index.css`, `theme.css`, `base.css`; `layer-guards.test.ts` is hard (G1, G2, G3, G5, G7, and G8: `shared/ui` holds only CLI-shaped files; G6 is the depcruise rule). S9: the palette page is `/ui/kit` (`areas/kit`), no `/ui/palette`. S10: ADR 0098 and 0099 amended, AGENTS.md updated. Owner decision, 2026-12-11: "any of the old CSS must get removed; only new". Earlier status, S1 to S4 done 2026-12-11 (uncommitted at the time of writing). S1: `theme.css` replaces `tokens.css`, shadcn names with Harbor values, old names kept as aliases (`--muted` is the one rename: text colour is now `--muted-foreground`, swept through css and tsx). S2: `cd frontend && pnpm dlx shadcn@latest add button input badge card table alert skeleton breadcrumb separator collapsible empty spinner kbd tooltip tabs` (CLI 4.24.1, style new-york, Radix imports confirmed), re-run with `-o` after the Biome overrides, so `src/shared/ui/*.tsx` is byte-exact CLI output; the registry now imports `cn` from the npm package `cn` (shadcn's own), added as `cn@0.5.2`. The six hand-written files the CLI replaced (button, input, table, tabs, skeleton, tooltip) moved unchanged to `src/shared/ui/legacy/` for the pages not yet migrated (they go with S5 to S9). `surface.tsx` and `tag.tsx` stay (no CLI equivalent). Biome overrides turn formatting, import sorting, `useImportType`, `useFocusableInteractive` and `useSemanticElements` off for `src/shared/ui/*.tsx`; knip ignores its unused files and exports. S3: `tests/shared/styles/layer-guards.test.ts` (G1, G2, G5, ceilings that may only fall) and the G6 rule `radix-only-in-shared-ui` in `.dependency-cruiser.cjs` (error, 0 offenders, seen red by a planted import). S4: shell, search, theme toggle on utilities, Button, Input, Kbd and Tooltip; `shell.css` deleted. Earlier: proposal for the owner. Read-only analysis; nothing in `frontend/` was changed. Evidence: repo at commit 29d2b30c plus the
working tree; official docs fetched 2026-12-11 (URLs in the last section). "untested" = not run here.

## Verdict

**Option (a): Tailwind utilities plus shadcn components; Harbor survives only as theme tokens.** Delete the bespoke class layer
(`components.css`, the five other `.css` files). First ticket: S1 (verify the CLI against this repo, then land the token layer).

## 1. Why two systems (measured)

| Fact | Evidence |
|---|---|
| The design was drawn as 3 standalone HTML mockups with one inline `<style>` each | `docs/design/web-ui/core-pages-mockups/*.html`: 3,013 lines, 1 `<style>` in `overview.html` |
| The first React commit pasted that CSS as one file | `307d1865`: `frontend/src/index.css` +879 lines, same commit as 8 `shared/ui` files; milestone review S3 counted it at 1,416 lines |
| The CSS was then moved, not removed | `9031719c` split it into per-area files (ADR 0099 item 6 says "each area's rules are in its own `<area>.css`"): the bespoke layer was made the architecture |
| shadcn was scaffolded, never used as designed | `components.json` is `new-york`, `cssVariables: true`, but no shadcn token exists (`--background`, `--primary`, `--card`...); tokens are `--bg --ink --acc --tile` (`tokens.css`). No `shadcn add` output: 8 `shared/ui` files, 156 lines, hand-written |
| The shadcn wrappers are shells over legacy classes | `button.tsx`: `cva("btn", {pri, ghost, sm, ic})`; `input.tsx`: `cn("in")`; `tabs.tsx`: `seg`, `btn`; `surface.tsx`: `tile`, `sheet`, `cap`; `table.tsx`: carries no style at all; `tooltip.tsx`: `tip` |
| Tailwind sits underneath and fights it | `@import "tailwindcss"` brings preflight. Browser pass defects #4 (headings and lists flattened), #5 (h1/h2 weight 400), #10 (focus ring lost), #11 (field panel stretch) are preflight/order. Mockups relied on UA defaults; Tailwind removes them |
| Numbers today | 1,644 lines CSS in 7 files, 235 rule blocks (components.css 897 lines / 139 blocks). 267 `className=` uses: 74 carry Tailwind utilities, about 193 are legacy names (`.ktile`, `.par`, `.spec`, `.st`...). Top legacy names: `kd` 9, `sec` 8, `nm` 6, `empty` 6, `row` 5 |
| A test reads CSS text to prove layout | `tests/shared/styles/styles.test.ts` (untracked) parses `base.css` and `components.css` with regexes: a symptom of a layer no tool understands |
| Tailwind/shadcn stack is a "trio in 1-2 files" | milestone review T6 |

Cause: ported verbatim from mockups by agents (the fast path), and nothing in the gate said "use utilities". No blame; the gate lacked the rule.

## 2. Options

Scale: 1,644 CSS lines, 235 rule blocks, about 193 legacy `className` sites, 7 `shared/ui` files, 6 `shared/components`, 4 palette files (1,084 tsx lines + 106 css).

| Option | Defects avoided | Agent-friendly, gateable | Harbor fidelity | Effort | Bundle (dist now: css 39.5 KB raw / 9.1 KB gz; js 197 KB gz) | Dark mode | Verdict |
|---|---|---|---|---|---|---|---|
| (a) Utilities + shadcn, Harbor = theme tokens (`:root`/`.dark` + `@theme inline`), stamps and status as small cva components | Preflight is the ONE reset: every element is styled where it is written, so no "mockup relied on UA bold" class. Order/layer defects (#10) vanish: no hand layer exists | Best. "Use the shadcn Table", "use utilities" are checkable by biome (section 4) | Same look if shadows and radii become tokens (`shadow-clay`, `rounded-tile`); measured risk: clay shadows are layered insets, kept as `--shadow-*` tokens | About 8 to 10 tickets; touches about 193 className sites, 15 to 20 tsx files, deletes 7 css files | Smaller or equal: Tailwind emits only used utilities, and `components.css` dies (estimate 15 to 20 KB css, untested) | Native: tokens switch on `.dark`; shadcn's own components follow | **✅ do** |
| (b) Keep bespoke semantic CSS, drop Tailwind from pages | Removes the two-system clash by removing one half. Preflight gone, so the mockup CSS behaves as drawn | Weak: an agent cannot be told "use the Table" because nothing is a kit; `.css` has no checker for "this class is the right one"; every new page invents classes (this is how 1,644 lines grew in 9 commits) | Exact (it is the mockup) | Cheapest now (about 3 tickets: drop preflight, delete 74 utility sites) but ongoing cost per page | Same as now (39.5 KB raw) | Works (`.dark` scope) | ❌ fails the owner's actual complaint: you keep a hand-written design system with no owner but us, and `shadcn`/radix (tabs, tooltip) still need Tailwind utilities, so two systems stay |
| (c) CSS modules / vanilla-extract / Panda | Fixes cascade order, not preflight-vs-semantic duplication | Worse than (a): a third system beside shadcn, whose registry is Tailwind-only (every `shadcn add` file is utilities) | Exact | Highest: rewrite all CSS and every shadcn file | Panda/vanilla-extract add build tooling; untested | Possible | ❌ every shadcn component added later must be re-skinned by hand; contradicts ADR 0098 stack |
| (d) Status quo | None; the 4 defects were each patched with one more rule (`a:focus-visible` unlayered, per `base.css`) | Bad: two vocabularies, `styles.test.ts` reads CSS | Good | None | Same | Works | ❌ owner rejected it |

Why (b) is closest: it is honest but it throws away the kit the owner wants. Tailwind would still be needed in (b) for shadcn/radix parts (tabs, tooltip, `animate-in`) so "drop Tailwind" is not achievable.

## 3. Component map

Shadcn base: `radix-ui` 1.8.4 is already installed (unified package, shadcn changelog Feb 2026). **Untested risk:** shadcn "Base UI as the Default" (Jul 2026); `shadcn add` in a Radix project may emit Base UI imports. The docs say `init -b radix` selects Radix and name no `components.json` field. S1 checks it with `shadcn add table --dry-run`.

| Bespoke piece (today) | Becomes | Via | Notes |
|---|---|---|---|
| Shell bar, nav, skip link (`.hd .bar .brand .skip`, `shell.css` 99 lines) | custom: `<header>` + utilities; nav links as `Button variant="ghost" asChild` around router `Link` | Button (add) | Not shadcn `Sidebar`: Harbor is a top bar. Skip link: utilities `sr-only focus:not-sr-only` |
| Search box `.srch` with `/` hint | `Input` + `Kbd` | Input, Kbd (add) | Dropdown of top 8 (defect #18) later: `Command` (adds `cmdk`), out of this migration |
| Theme toggle | `Button` ghost icon, lucide | Button | already lucide |
| Kind tile `.ktile` and tile grid `.kgrid` | `Card` with link root; grid is `grid grid-cols-4 gap-3.5` | Card (add) | Stamp inside |
| Stamp (`.stamp`, `.lg/.sm/.none`, `.k0..k7`) | custom `Stamp` component: cva `size` variant; hue via inline `style={{"--h": ...}}`; tint via one `@utility kind-tint` in the theme file | none | Genuinely custom (hash buckets, ADR 0082). Utilities and a theme `@utility`, no `.css` of its own |
| Kind pill `.kind` | `Badge` with kind tint | Badge (add) | |
| Status chip `.st .s-ok..` (shape, not colour) | custom `Status`: four inline SVG shapes (dot, half, diamond, ring) + label | Badge as the shell | Custom: shape-not-colour is Harbor's accessibility rule |
| Tag `#chip` | `Badge variant="secondary"`, `#` as text | Badge | |
| Pulse strip (53x7 focusable squares) | custom: CSS grid via utilities `grid-flow-col grid-rows-7`, each square a `<button>` with `Tooltip` | Tooltip (keep) | Custom, utilities only |
| Recent table, entity table, contains table | `Table*` (shadcn) with `TableRow` hover/density classes | Table (add) | **Untested:** shadcn `Table` wraps in an `overflow-x-auto` div; kind list virtualises rows (react-virtual): check that the wrapper does not break the scroll element. Fallback: `<Table containerClassName>` or pass the primitives only |
| Field panel `dl.spec` | custom: `<dl class="grid grid-cols-[auto_1fr] items-start gap-x-4">` (fixes defect #11 by construction) | `Item`? no | Custom; `Field` is for forms, not read-only definition lists: ❌ not used |
| Body sheet `.par`, `.prose`, `.md`, margin glosses | custom: `Sheet` = `div` utilities; `Paragraph` is `grid grid-cols-[minmax(0,1fr)_14rem]`; the markdown renderer (`markdown.tsx`, which already builds React elements) gets a class map per element (`h2`, `ul`, `pre overflow-x-auto`, `code`) | none | Genuinely custom (margin glosses). Fixes #1, #4, #14 in the renderer, no `.prose` CSS. `@tailwindcss/typography` or shadcn `typeset` (Jul 2026): untested, not needed |
| Links groups, linked-from | `Card` + `Separator` + `Collapsible` for long groups | Separator, Collapsible (add) | |
| Block, error tile (`block.tsx`, `api-error.tsx`) | `Alert` (destructive variant) with Retry `Button`; loading uses `Skeleton` | Alert, Skeleton (add) | `Skeleton` today draws `<i>` bars with `.skel` |
| Banner | `Alert` | Alert | |
| Empty states (`.empty`, 6 uses) | `Empty` | Empty (add) | |
| Spinner / "Load more" | `Spinner`, `Button variant="outline"` | Spinner (add) | defect #19: drop Load more where the sentinel works |
| Breadcrumb | `Breadcrumb` | Breadcrumb (add) | |
| Footer line | custom: `<p>` with utilities | none | |
| Kind-list tabs/segmented control (`seg`) | `Tabs` or `ToggleGroup` | Tabs (re-add via CLI), Toggle Group if needed | |
| Palette page | rebuilt as `/ui/kit`: tokens + each component used once. See S9 | | |

CLI adds: `button input badge card table alert skeleton breadcrumb separator collapsible empty spinner kbd tooltip tabs` (14). Not added: Sidebar, Pagination, Field, Item, ScrollArea (native overflow is enough here), Command (later).

## 4. Gate rules for (a) and the CSS-linter answer

Installed Biome 2.6.10 ships Tailwind rules in `nursery` (read from `node_modules/@biomejs/biome/configuration_schema.json`; **not run here**): `useTailwindSortedClasses`, `noTailwindRestrictedClasses`, `noTailwindRestyledComponents`, `noTailwindRawColors`, `noTailwindArbitraryValue`, `noTailwindConflictingClasses`, `noTailwindLegacyUtilities`, `useTailwindStaticClassStrings`, plus `noUndeclaredClasses` / `noUnusedClasses`. A `tailwind` config key sets which attributes and merge functions (`cn`, `cva`) are read. Docs for the older `useSortedClasses` still list it as nursery (WebSearch, Biome docs).

| # | Rule | Enforced by | Catches |
|---|---|---|---|
| G1 | No `.css` file except `shared/styles/index.css` (the Tailwind entry) and `theme.css` | vitest guard in `tests/guards.test.ts` (extends the file-walk it already has) | the legacy layer growing back |
| G2 | `index.css` contains no selector except `@theme`, `:root`, `.dark`, `@layer base` (element reset) and `@utility`; `@apply` banned | same guard (regex) | semantic classes |
| G3 | No raw colour in `className` (`bg-[#...]`, `text-blue-500`) | `noTailwindRawColors` (nursery, **untested**); fallback: guard regex on `-\[#` and palette names | bypassing tokens |
| G4 | Class order | `useTailwindSortedClasses` (nursery, **untested** on Tailwind 4.3; docs say an unsafe fix) | churn; not a correctness rule, adopt only if it runs clean |
| G5 | Restricted names: `noTailwindRestrictedClasses` for `btn tile sheet stamp ktile par spec` as a transition guard | biome | a legacy name returning in `className` |
| G6 | Raw Radix only in `shared/ui` | dependency-cruiser: add `to: {path: "^node_modules/(radix-ui|@radix-ui)"}` forbidden outside `^src/shared/ui/` | areas importing primitives |
| G7 | `shared/ui` imports no `areas`, `app`, `api` | existing `shared-no-areas`, plus a rule for `shared/ui` -> `shared/components` | kit stays domain-free |
| G8 | Delete `tests/shared/styles/styles.test.ts` | removal | CSS-text test: nothing left to read |

**Do you need a CSS linter? No.** Under (a) the only CSS is one Tailwind entry and a token block of about 150 lines. Stylelint would police selector specificity, duplicate selectors, `no-descending-specificity` and shorthand: all properties of a hand-written class layer that G1/G2 forbid. Tailwind's own parser already rejects invalid `@theme`/`@utility`. Biome's CSS rules (already on, `tailwindDirectives: true`; `noImportantStyles` already hit in `base.css`) suffice for syntax and for the token file. Add stylelint only if G1 is ever relaxed.

## 5. Migration (bead-sized, in dependency order)

Check for every UI ticket: `just check` green; before/after screenshots of Overview, Kind list (task), Entity (project and person) in light and dark at 1440x900 with `ab` (browser-lanes), against `docs/design/web-ui/core-pages-mockups/*.html` rendered the same way. Reviewer loop: agent opens both, diffs by eye, lists deltas in the bead; a delta is acceptable only if the mockup is wrong (browser-pass defects #4, #5, #11, #13, #14, #15 are mockup-correct and must stay fixed).

| # | Ticket | Acceptance | Depends |
|---|---|---|---|
| S1 | Verify CLI and land tokens: `shadcn add table --dry-run` (check Radix vs Base UI output; if Base UI, `-b radix` or edit imports); replace `tokens.css` with shadcn names + Harbor values in `:root`/`.dark`, `@theme inline`, `@custom-variant dark`, shadow/radius tokens; keep old names as aliases for one ticket | build green, old pages unchanged byte-for-byte visually; `/ui/kit` unchanged | none |
| S2 | Install shadcn components (14 listed in section 3) with the CLI, no edits except palette of tokens; record the command and diffs | `shared/ui` files are CLI output; G6 on | S1 |
| S3 | Guards G1, G2, G5, G6 in warn mode (list offenders) | guard prints counts: 0 new | S1 |
| S4 | Shell + Search + Theme toggle to utilities and Button/Input/Kbd; delete `shell.css` | no `shell.css`; focus ring correct (#10); screenshots equal | S2 |
| S5 | Overview: tiles (Card, Stamp, Badge), Banner (Alert), recent (Table), problems (Alert, Skeleton, Empty), pulse strip; delete `overview.css` | `overview.css` gone; screenshots equal; pulse squares keyboard-focusable (test kept) | S2, S4 |
| S6 | Kind list: Table (virtual rows), Tabs; delete `kind-list.css` | 37 px rows still; scroll test | S2 |
| S7 | Entity: header, field panel, body, links, contains, Breadcrumb; markdown class map; delete `entity.css` | no horizontal page scroll with a long code line (#1); headings, lists bold (#4, #5); field panel height (#11) | S2, S5 |
| S8 | Delete `components.css`, `base.css` leftovers, `styles.test.ts`; guards G1 to G5 to error; biome Tailwind rules adopted where they run | no `.css` except entry and theme; `rg 'className="(btn|tile|sheet|st|stamp)'` is empty | S4 to S7 |
| S9 | Palette: delete its `.css` and rebuild it as `/ui/kit`: tokens, each shadcn component once, stamp and status shapes. Cuts 1,084 tsx lines to about 300 | page renders; used as screenshot regression page | S8 |
| S10 | Update ADR 0099 item 6 (CSS rule) and AGENTS python/ui rules: "utilities and shadcn; no area css"; `docs/design/web-ui` direction becomes the token table | ADR amended, not a new one | S8 |

Palette fate: **rebuild, do not keep.** It documents the bespoke system; its 4 component files (1,084 lines) are the largest consumer of legacy classes.

## 6. Risks

| Risk | Mitigation |
|---|---|
| shadcn `add` emits Base UI, or overwrites with `--overwrite` | S1 dry-run first; docs say existing files are not overwritten without `-o` |
| Token name clash: Harbor `--muted` is a text colour, shadcn `muted` is a surface | S1 maps explicit: `muted-foreground` = Harbor muted, `muted` = well; rename in one sweep |
| Layered inset shadows (clay) lose fidelity as utilities | keep as `--shadow-clay*` in `@theme`; use `shadow-clay` |
| shadcn `Table` wrapper vs virtual rows | untested; ticket S6 decides, fallback is the unwrapped primitive |
| Biome Tailwind rules are nursery, untested on 4.3 | adopt only after a clean run; guards G1/G2/G6 do not depend on them |
| Screenshot review is manual | keep `/ui/kit` plus 4 fixed URLs as the capture set; not in the gate (like evals) |
| Dark mode regressions | every screenshot in both themes; theme init inline script (defect #16) is S4 |
| Churn while the working tree has uncommitted frontend edits | start S1 after those commit |

## Recommendation and what changes it

Go with (a). Harbor's palette, shadows, radii and fonts become the shadcn theme; kind stamps and status shapes are two small components; every other bespoke class is a shadcn component or utilities. No CSS linter.

Would change my mind: S1 shows `shadcn add` cannot produce Radix files for this repo (then pin Base UI or hand-write the 14 files, option (a) still holds); S6 shows `Table` cannot host virtualisation and the owner wants more kit than primitives; the owner decides the UI will not grow past the three pages (then (b) is cheaper, but I would still delete Tailwind preflight).

## Sources (fetched 2026-12-11)

- shadcn changelog: https://ui.shadcn.com/docs/changelog (Feb 2026 unified Radix package, Jul 2026 Base UI default)
- Theming (`:root`, `.dark`, oklch, `@theme inline`, custom colours): https://ui.shadcn.com/docs/theming
- Components list: https://ui.shadcn.com/docs/components
- Tailwind v4 and React 19 notes: https://ui.shadcn.com/docs/tailwind-v4
- CLI (`add`, `--dry-run`, `-o`, `apply`, `eject`): https://ui.shadcn.com/docs/cli
- Base UI default and `init -b radix`: https://ui.shadcn.com/docs/changelog/2026-07-base-ui-default
- `components.json`: https://ui.shadcn.com/docs/components-json (no base selector documented)
- Tailwind preflight and layer order: https://tailwindcss.com/docs/preflight
- Biome Tailwind rules: schema in `frontend/node_modules/@biomejs/biome/configuration_schema.json` (2.6.10); https://biomejs.dev/linter/rules/use-sorted-classes/ (web search result; page itself returned 404)
