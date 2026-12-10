---
id: 0098
title: The web UI is a typed React app built by Vite, with its build committed
statement: The web UI is rewritten as a TypeScript React app (Vite, Tailwind, shadcn, TanStack Query and Router, Zustand, valibot) at the newest majors; its Vite build is committed and shipped in the wheel, still served as plain files by the Python process; the UI stays derived from the ontology, read-only, and typed from the contract's OpenAPI.
concerns: [server, ui]
status: accepted
decided_by: owner
updated: 2026-12-10
---

# 0098 — The web UI is a typed React app built by Vite, with its build committed

## Context

The UI was plain ES modules with no bundler (ADR 0078 item 6, ADR 0093 item 8). Its size and the views the owner wants
(an overview, a work page, a graph, a component page) outgrew hand-written DOM code: state, routing, server data and
components were each rebuilt by hand. The owner chose a component stack over more plain JavaScript (2026-12-09, grill).
The old UI is kept at the git tag `ui-legacy-plain-js`.

## Decision

1. **The stack**: React, Vite, Tailwind, shadcn, TanStack Query (server data), TanStack Router (routes), Zustand (UI
   state), valibot (runtime schemas), TypeScript 7, pnpm. Every library at its newest stable major when the work starts;
   versions are pinned exactly and listed in `frontend/package.json`. A library with no stable major yet (TypeScript 7)
   uses the newest release that passes the gate; this ADR is amended when it settles.
2. **The build is committed and shipped.** `vite build` writes `frontend/dist/`, which is committed. `just build` copies
   it into the backend package, so the wheel carries it and the Python process serves it as plain files at `/ui/`
   with no Node at runtime and no separate server. The UI gate rebuilds and fails on a diff (ADR 0093 item 4 applies
   to the whole build, not only the stylesheet).
3. **The UI stays derived from the ontology.** ADR 0082 is unchanged and is a hard rule: no script names an installed
   kind; kinds, fields, relations and `ui:` hints come from `ontology_ui`. A hard-coded shape is allowed only for a page's
   own layout (Overview, Entity, Work), never for a kind. The rule is revisited only if a page is shown impossible to
   derive, with that page as the evidence.
4. **Still read-only** (ADR 0078 items 3 and 4 stand). Nothing creates, updates or deletes.
5. **The OpenAPI is the source of truth.** `contract/openapi.json` generates the TypeScript types and the valibot
   schemas; both are committed and a gate step regenerates and diffs them. Query hooks take their types from them. This
   extends ADR 0093 item 3: the contract's `schema.json` and samples stay, and the generated types are checked against
   them.
6. **Routing** is TanStack Router with browser history under the base `/ui` (`/ui/kit`, `/ui/e/<kind>/<id>`). Entity links stay
   `/e/<kind>/<id>` (ADR 0089) and redirect to `/ui/e/<kind>/<id>`; the server answers any `/ui/<route>` that is not a built file
   with the page (history fallback).
7. **Pages, in order**: a foundation page first, `/kit`, listing the theme tokens and every component with its variants (it was `/palette` until 2026-12-11); then three core pages:
   Overview (home: browse, recent, problems), Entity (fields, body, links, backlinks), and Work (the task board and the
   attention list as one page, replacing the separate Board and Triage views). The graph (with its play button) comes
   after the core. The map page is dropped. Desktop first; a narrow layout comes later. The Overview tiles and the entity
   breadcrumb link to a small fourth route, a kind list at `/ui/k/<kind>`. Page designs: `docs/design/web-ui/core-pages-2026-12.md`.
8. **UI behaviour is tested as scenarios.** `.feature` files under `frontend/tests/areas/` and `frontend/tests/app/` run through vitest-cucumber on
   happy-dom inside `just check`, tests first, at the highest level that observes the behaviour (the rule of ADR 0047).
   A real browser runs a few smoke checks outside the gate, as the evals do for models.
9. **Browser security** (item 7 of ADR 0078) is the shelf's `asgi-gate` `BrowserGuard`, not a local module.
10. **Gate**: blueprint's node module rows (`lint`, `types`, `deps`, `arch`, `test`, `dep-audit`, `build-check`) apply
    unchanged; no override.

## Why

- A typed component stack gives state, routing, server data and components a tested home each, instead of a hand-written
  copy in every page.
- Committing the build keeps ADR 0093's property that the server serves plain files and runtime needs no npm.
- Generating types from the OpenAPI makes a wire change fail the gate instead of a page.

## Rejected

- Keep plain ES modules: the cost is the one being paid, page after page.
- A separate frontend server (Next, SSR): a second process and a second deploy for a read-only owner UI.
- wouter as the router: a smaller API, but no typed route params or loaders, which the Query integration wants.
- Hard-coding kind shapes in pages: breaks ADR 0082 and forks the UI from the ontology.

## History

- 2026-12-11: the styling is utilities and shadcn on a theme-token file, no bespoke CSS (ADR 0099 item 6 amended); the foundation page is `/ui/kit`, not `/ui/palette`.
- 2026-12-09: owner decided in a grill. Amends ADR 0078 item 6 and ADR 0093 items 2, 4 and 8.
- 2026-12-09: scaffold (a2kay-lsdg.1). TypeScript 7.0.2 is stable, so item 1's caveat no longer applies; dependency-cruiser cannot
  read TypeScript 7, so it parses through `@swc/core` (`parser: "swc"`). Routes use browser history under `/ui` (owner, same day, over a first hash-history cut): `ui_static` falls back to the page for a
  route, and the `/e/<kind>/<id>` redirect lands on `/ui/e/<kind>/<id>` (ADR 0089 amended). Vite `base` is `/ui/`. The build is flat (`index.html`, `app.js`,
  `index.css`, no sub-folder), which `ui_static` and `tests/packaging/test_wheel_ui.py` rely on. zustand and valibot join with
  the first code that uses them (zustand holds the theme); pnpm stays at 10.32.1.
- 2026-12-10: scenario harness (a2kay-lsdg.3) is `@amiceli/vitest-cucumber` 8.0.1: features in `frontend/tests/areas/<area>/` (ADR 0099), shared steps in
  `frontend/tests/steps/`, phrases in `frontend/tests/STEPS.md`. The library matches a step by keyword type, so shared steps are registered with `Step`.
- 2026-12-10: contract generator (a2kay-lsdg.2) is `@hey-api/openapi-ts` 0.99.0 (TypeScript types and valibot schemas, no SDK), in `frontend/gen/` on its own
  TypeScript 5.9.3, writing `frontend/src/gen/`; it replaces openapi-typescript and `api.d.ts`. Replaced by Orval on 2026-12-10 (next entry). `contract/openapi.json` is made lean in
  `backend/tools/contract/contract.py` (the schemas a 200 response reaches drop `required` for fields the wire leaves out), so a real reply parses.
- 2026-12-10: Markdown body (a2kay-lsdg.13) is `marked` 18.4.1, not `markdown-it`: its lexer returns a nested token tree (no flat nesting
  stack to rebuild), it takes the `[[kind/id|name]]` wikilink as an inline extension, ships its own types and has no dependencies
  (about 60 KB source against markdown-it's plus linkify-it, mdurl, punycode and `@types/markdown-it`); only the lexer is used, nothing is
  rendered to HTML, so item 6 of ADR 0078 holds by construction (a raw HTML token is drawn as text).
- 2026-12-10: kind list page (a2kay-lsdg.5.5) is virtualised by `@tanstack/react-virtual` 3.14.34 (fixed 37 px rows; the headless virtualiser keeps the
  real `<table>`, with two spacer rows set through the CSSOM because the page allows no inline `style`). Columns are the kind's `summary` fields;
  the only order is `-when`, since `find.order` documents no other (G9 stays open).
- 2026-12-10: the contract generator is Orval 8.52.0, not `@hey-api/openapi-ts` (owner, after a spike): hey-api crashes on TypeScript 7, needed the
  second TypeScript 5 package `frontend/gen/`, and silently dropped every key of a record whose values are a union (a2kay-lsdg.20). Orval runs
  from `frontend/` (`frontend/orval.config.ts`, `pnpm run gen`), writes `frontend/src/gen/types.ts` and `valibot.ts`; the hand-written client and
  hooks stay. Item 5 stands. Reasons, costs and rejected options: [ADR 0100](0100-generated-types-and-valibot-schemas-come-from-orval-not-hey-api.md).
