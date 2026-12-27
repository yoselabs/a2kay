---
id: 0099
title: The web UI is divided into areas: areas import shared, never each other
statement: The web UI source is divided into areas (`overview`, `entity`, `kind-list`, `kit`), each owning its page, components, lib code and tests (the CSS is utilities and shadcn: no area css); what two areas need lives in `shared/`; an area never imports another area, `shared/` never imports an area or the app, and the gate's `arch` step (dependency-cruiser) enforces it.
concerns: [ui]
status: accepted
decided_by: owner
updated: 2026-12-10
---

# 0099 — The web UI is divided into areas: areas import shared, never each other

## Context

ADR 0098 fixed the stack and left the source tree to grow by file type (`components/`, `lib/`, `pages/`, one `index.css`
for every page). Entity code sat in all three folders beside Overview code, and nothing stopped one page importing
another's parts. The owner decided on 2026-12-10: "We need to use slicing"; the name is "areas".

## Decision

1. **Layout** (`frontend/src/`):
   - `areas/<area>/`: `page.tsx`, `components/` and `lib/`. The areas are `overview`,
     `entity`, `kind-list` and `kit`.
   - `shared/`: `ui/` (the shadcn parts), `api/` (client, ontology, the per-verb read hooks), `lib/`, `components/` and
     `styles/` (`index.css` the Tailwind entry, `theme.css` the tokens, `base.css`: nothing else).
   - `app/`: the router, providers and the shell (header, theme toggle).
   - `gen/` (generated, ADR 0098 item 5) and `main.tsx` (the entry) stay at the root of `src/`.
2. **A file used by exactly one area lives in that area; a file used by two or more lives in `shared/`.** Decided by
   who imports it, not by its name. The `kit` area (`/ui/kit`) is the showcase of the theme, the shadcn parts and the shared pieces, and imports `shared/` only.
3. **The rules**, in `frontend/.dependency-cruiser.cjs`, run by the `arch` gate step:
   - `area-no-area`: an area never imports another area.
   - `shared-no-areas`: `shared/` never imports an area or `app/`.
   - `areas-no-app`: an area never imports `app/`.
   - `no-circular` and `no-orphans` stay.
   `frontend/tests/architecture.test.ts` asserts the three rules are present, so one cannot be deleted quietly.
4. **Imports**: another folder is reached through the `@/` alias (`@/shared/ui/button`); a relative path is for files in the
   same area (or the same `shared/` folder). The generated `gen/` is not behind a rule: types are imported from it by
   areas and shared pieces alike.
5. **Tests mirror the tree**: `frontend/tests/areas/<area>/`, `tests/app/`, `tests/shared/`. Shared steps stay in
   `tests/steps/`.
6. **CSS**: utilities and shadcn, no area css, no css beyond the entry, theme and base (`shared/styles/index.css`, `theme.css`, `base.css`). Colours, radii and shadows are theme tokens; a page is drawn with utilities and the `shared/ui` parts. Guards in `frontend/tests/shared/styles/layer-guards.test.ts` fail on any other stylesheet, selector or legacy class name. The build stays flat (`dist/index.html`, `app.js`, `index.css`).
7. **To add an area**: make `src/areas/<name>/page.tsx` , route it in
   `app/router.tsx`, put its tests in `tests/areas/<name>/`. If it needs something another area has, move that to
   `shared/` first (the gate fails the import until then). No rule changes.

## Why

- A change to one page touches one folder, and the gate refuses the coupling that would spread it.
- A shared piece is shared on evidence (two importers), not by guess.

## Rejected

- Feature-Sliced Design in full: seven layers and a public-API barrel per slice are weight this size does not need. Only
  its core rule is taken: slices (here, areas) do not import each other.
- A `index.ts` barrel per area: it hides nothing the rule does not already forbid, and adds files.
- Splitting the read hooks per area: they are per verb and used across areas, so they stay in `shared/api`.
- Folders by file type (the old layout): it spreads one page over three folders.

## History

- 2026-12-11: owner decided "any of the old CSS must get removed, only new" (ui-kit-reassessment-2026-12). Amends item 6 (CSS: utilities and shadcn, no area css, none beyond the entry, theme and base), items 1 and 7 (no `<area>.css`, no `shell.css`) and renames the `palette` area to `kit` (route `/ui/kit`; `/ui/palette` no longer exists, no redirect: core is greenfield).
- 2026-12-10: owner decided. Amends ADR 0098 item 8 (the feature files moved from `frontend/tests/features/` to
  `frontend/tests/areas/<area>/` and `frontend/tests/app/`).
- 2026-12-27: owner decided to drop Radix now. The `shared/ui` parts run on Base UI (`@base-ui/react`); only `shared/ui` imports it (`base-ui-only-in-shared-ui`). They keep shadcn's new-york classes so the UI looks as before: shadcn publishes no new-york style for Base UI, so these files are no longer plain CLI output.
