---
name: a2kay owner web UI
description: A quiet, standard working tool for browsing and reviewing a typed knowledge vault: rail, page, relations panel, one cobalt accent.
colors:
  accent: "#2f5bd8"
  accent-deep: "#2447ad"
  accent-soft: "#eef3fd"
  accent-tint: "#dde7fb"
  accent-light: "#8fadf0"
  accent-night: "#14234f"
  ground: "#f6f7f9"
  surface: "#ffffff"
  inset: "#eceef1"
  hairline: "#e3e6ea"
  hairline-strong: "#c9ced5"
  ink: "#1a1f25"
  ink-muted: "#515a65"
  ink-quiet: "#6b7480"
  ground-dark: "#12151a"
  surface-dark: "#1a1f25"
  inset-dark: "#262c34"
  hairline-dark: "#3b434d"
  ink-dark: "#eceef1"
  ink-muted-dark: "#9aa2ad"
  late: "#e7000b"
typography:
  display:
    fontFamily: "system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif"
    fontSize: "1.875rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif"
    fontSize: "1.125rem"
    fontWeight: 600
    lineHeight: 1.55
  body:
    fontFamily: "system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.625
  label:
    fontFamily: "system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif"
    fontSize: "0.8rem"
    fontWeight: 500
    lineHeight: 1.5
rounded:
  sm: "6px"
  md: "8px"
  lg: "12px"
  full: "9999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "20px"
  xl: "32px"
components:
  nav-link:
    textColor: "{colors.ink-muted}"
    rounded: "{rounded.sm}"
    padding: "4px 8px"
  nav-link-here:
    backgroundColor: "{colors.accent-soft}"
    textColor: "{colors.accent-deep}"
  chip:
    backgroundColor: "{colors.accent-soft}"
    textColor: "{colors.accent-deep}"
    rounded: "{rounded.full}"
    padding: "0 8px"
  chip-kind:
    backgroundColor: "{colors.inset}"
    textColor: "{colors.ink-muted}"
    rounded: "{rounded.full}"
  button:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink-muted}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    padding: "6px 12px"
  panel:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.lg}"
  search-input:
    backgroundColor: "{colors.ground}"
    rounded: "{rounded.md}"
    padding: "6px 12px"
---

# Design System: a2kay owner web UI

## Overview

**Creative North Star: "The Working Ledger"**

A standard category look read cool: a top bar, a left rail (views, then kinds), a centre page, and on entity pages a right-hand column of relations panels. It is built to be forgotten. Slate neutrals do the structure, hairlines do the separation, and one cobalt accent marks links, the current place, and what needs review. Light is near-white grounds; dark is deep slate. Dark mode follows the system.

Density is moderate and small: 15px root, 0.8rem for secondary text, tabular figures for counts. Nothing is decorative. The grounded cool-neutral direction was chosen by the owner against Hydrographic Chart, Japanese High-Density and two other standard tones.

**Key Characteristics:**
- One accent (cobalt, #2f5bd8), used for links, the current nav row, chips, today, and focus.
- Cool slate neutrals, white-on-near-white in light, slate-900 on slate-950 in dark.
- Depth from hairline rings and tonal fills, not shadows.
- System sans only; hierarchy by size and weight.
- Muted text stays at AA contrast (slate-600 on light, slate-400 on dark for labels).

## Colors

Cool and restrained: one blue over a tinted slate ladder. The accent ramp is the `accent-*` theme token set in `tailwind.css`.

### Primary
- **Cobalt** (#2f5bd8): links (dark mode uses #8fadf0), checkbox accent, today marker, heatmap and growth line.
- **Deep Cobalt** (#2447ad): text on accent-soft fills (current nav row, chips).
- **Cobalt Wash** (#eef3fd) and **Cobalt Tint** (#dde7fb): fills for current row, chip and heat step 1; dark mode uses Cobalt Night (#14234f).

### Neutral
- **Cool Paper** (#f6f7f9): page ground in light. **White** (#ffffff): top bar, buttons, panels (panels at 70% over ground).
- **Inset Slate** (#eceef1): count pills, code, table heads, board columns.
- **Hairline** (#e3e6ea) and **Hairline Strong** (#c9ced5): row dividers, input borders, panel rings (ring at 70%).
- **Ink** (#1a1f25): body text. **Ink Muted** (#515a65) and **Ink Quiet** (#6b7480): labels, metadata.
- Dark: ground #12151a, surface #1a1f25, inset #262c34, line #3b434d, text #eceef1, muted #9aa2ad.
- **Late Red** (Tailwind red-600/400): overdue only.

### Named Rules
**The One Voice Rule.** Cobalt is the only chromatic accent in the chrome. Status other than late is neutral slate.
**The Quiet Kind Rule.** Kind chips are neutral slate; a kind is named by its label, not a hue.

## Typography

**Display, Body, Label Font:** the system sans stack (system-ui, Segoe UI, Roboto, Helvetica Neue). No face is chosen; this is an accepted gap.

**Character:** plain operating-system voice; hierarchy through weight and size, tracking only on the page title.

### Hierarchy
- **Display** (700, 1.875rem, tight -0.025em): the entity or page title (`main h1`).
- **Headline** (600, 1.125rem): section heads (`main h2`); body Markdown h1-h3 step 1.5/1.25/1.125rem.
- **Body** (400, 15px, relaxed 1.625): entity body, capped at 48rem (max-w-3xl).
- **Label** (500, 0.8rem): chips, counts, facts, metadata; counts use tabular figures.

### Named Rules
**The System Voice Rule.** Until a face is chosen, do not fake one with weight tricks or display faces.

## Layout

Page container max 1500px. At 1024px and up: a 250px sticky rail beside a fluid page, 24px gap, 20px side padding. Entity pages split into a fluid column and a 320px sticky relations column, 32px gap. Board columns auto-fit at 190px minimum; tiles go 2-up, 4-up from 640px; home is two columns from 1024px.

Spacing rhythm is Tailwind's 4px steps: 4/8/12 inside rows and panels, 20px page gutter, 32px between major blocks. Lists are one line per row, hairlines between.

Below 1024px the views become one horizontally scrolling strip with an end-fade mask and the kinds tree is hidden; Browse reaches every kind (accepted gap).

## Elevation & Depth

Flat. Depth is tonal layering plus 1px hairline rings (`ring-slate-200/70`, dark `ring-slate-800`) on panels, cards, tiles. The only shadow is the soft `shadow-sm` on buttons. Focus is a 2px cobalt outline with 2px offset. Hard offset shadows are not used.

### Named Rules
**The Hairline Depth Rule.** Separate with a ring or a 1px rule, never a drop shadow, except the button's `shadow-sm`.

## Shapes

Modest rounding: 6px nav rows, 8px buttons and inputs, 12px panels, tiles, columns and calendar cells, full pill for chips, counts and avatars. Rules are 1px; the kinds tree carries a 1px left guide line per nesting level.

## Components

### Navigation
- Rail rows: 6px radius, 4px 8px padding, Ink Muted text. Hover fills white (slate-900 dark). Current row: Cobalt Wash fill, Deep Cobalt text, semibold.
- Section titles ("Kinds") and the tree are small uppercase-tracked slate-600 labels (see not-canonized).
- Top bar: white, 1px bottom hairline, wordmark bold tracked, search max 28rem, review link in cobalt at right.
- Mobile: views as a scrolling strip, 40px min height.

### Chips and counts
- Chip: pill, Cobalt Wash fill, Deep Cobalt text, 0.8rem semibold. Kind chips override to neutral slate (`tone-slate`). Late is red-50/red-700; done, dropped, reviewed are muted slate.
- Count: pill on Inset Slate, tabular figures; inside panels it drops the fill.

### Buttons
- White, 1px slate border, 8px radius, 6px 12px padding, medium weight, `shadow-sm`; hover slate-50. Small variant 2px 8px, 0.75rem, no shadow. No filled primary button is built.

### Panels and rows
- Panel: 12px radius, 70% white over ground with hairline ring, 14px inner padding, 13px semibold muted heading, rows divided by hairlines.
- Row: title link, optional chip right, facts under (0.75rem muted, gap 12px). Late fact is red medium weight.

### Inputs
- Search: full width, 8px radius, 1px slate border on Cool Paper, 2px cobalt ring on focus (dark: slate-800 fill).

### Signature: relations rail
- Right column of stacked panels on entity pages, sticky at top 16px on wide screens; this is where the page shows what an entity connects to.

## Do's and Don'ts

### Do:
- **Do** keep cobalt (#2f5bd8) as the single accent, on links, the current row, chips and focus.
- **Do** separate with hairlines and 1px rings; keep panels flat.
- **Do** keep muted text at AA (slate-600 on light, slate-400 on dark); small text stays at or above 0.75rem.
- **Do** use tabular figures for counts and dates.
- **Do** derive kind look from the kind name in `look.js`, never name kinds in markup or CSS.

### Don't:
- **Don't** add a second chromatic accent or a purple/dark-slate gradient look; the direction refuses the AI default.
- **Don't** colour kind chips by hue; kinds are neutral slate in chrome.
- **Don't** add drop shadows or hard offset shadows to panels, cards or tiles.
- **Don't** introduce a display face or tracked large type; only the page title is tight.
- **Don't** add a build step; Tailwind compiles `tailwind.css` into the committed `style.css`.

## Known gaps and not-canonized

Accepted gaps (true of the build, not rules): system font stack, no face chosen; graph and map canvases still draw kinds from a six-hue categorical palette in `app.js` (`TONE_FILL`, `CLUSTER_FILL`, sky/violet/emerald/amber/rose/slate) while avatars and chips are neutral slate; phone hides the kinds tree; a drawn icon set is not built; the rail/page hairline exists from 1024px up.

Defects carried, not design-system rules for new surfaces: letter glyph icons (the kind's first letter in `look.js`, the sidebar and the Browse tiles); uppercase tracked micro-labels (`.nav-title`, `.sect`, `.day`, column heads). The kinds-tree chevrons are drawn with CSS borders, not glyphs.
