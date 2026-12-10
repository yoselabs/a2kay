# Frontend architecture options, 2026-12-10

Question: how to organise a growing React + TypeScript frontend, and what fits a2kay's web UI (ADR 0098, milestone review
2026-12-10 section 2). Facts fetched 2026-12-10; "untested" = not verified in this repo or from a primary source today.

Facts about a2kay that decide this: 4 areas now (overview, entity, kind-list, palette), Work and Graph next; pages generic over
kinds (ADR 0082); read-only; one owner plus AI agents; the gate (biome, knip, dependency-cruiser) is the only enforcer that
works on agents. Current tree already moved to `src/{app,shared,areas/<area>}` (in progress by another agent).

## 1. Verdict table

| Option | Unit of organisation | Boundary enforcer | Verdict | Why |
|---|---|---|---|---|
| Feature-Sliced Design v2.1 (full) | layer > slice > segment | steiger (21 rules) or eslint-plugin-boundaries | ❌ full, ✅ its core rule | 6 layers + per-slice public API + segment naming rules for 4 slices is ceremony; every ticket must decide widgets vs features vs entities |
| bulletproof-react `features/` | feature folder | eslint `import/no-restricted-paths` | ✅ closest match (it is what we are doing) | Same rule: feature imports shared only, app composes features |
| Plain feature folders / vertical slices | folder per feature | none by itself; add dep-cruiser | ✅ the base | Colocation is the consensus; the missing part is enforcement, which we have a tool for |
| DDD on the frontend (bounded contexts, aggregates) | bounded context | convention | ❌ as architecture; ⚠️ vocabulary only | Read-only UI has no invariants, no aggregates, no writes; the model is the backend ontology |
| Hexagonal / clean architecture | ports and adapters, use-cases | convention, DI | ❌ | The generated valibot/OpenAPI client already is the port; adapter layers add indirection over TanStack Query hooks with nothing to swap |
| Monorepo packages per area (nx, turborepo), module federation | package / remote | nx tags (`depConstraints`), package.json deps | ❌ | Pays for independent teams, builds, deploys. One owner, one committed flat build (ADR 0098 item 2, `ui_static` needs a flat `dist/`). Federation is a runtime-deploy tool: contradicts the committed build |
| Route-colocated (Next/Remix/TanStack Start/Router file routes) | route | route tree; `-` prefix excludes files from tree | ⚠️ borrow one idea | Routes as unit gives a tidy 1 page = 1 folder, but non-route sharing still needs a shared home. TanStack Router `-prefix` colocation is a fit if file routes are adopted (untested here; router today is code-defined in `app/router.tsx`) |
| Atomic design | component taxonomy | none | ❌ as structure | Atoms/molecules/organisms classify by size, not by change reason; every edit still crosses folders. A name for `shared/ui` vs `shared/kit` at most |
| By layer (`components/ lib/ pages/`) | file type | none | ❌ | The state we left (S1): one page change touches 4 folders |

## 2. Per-option facts

| Option | Popularity signals | Scalability limit | Cost for an AI agent |
|---|---|---|---|
| FSD | docs repo 2.4k stars; steiger 469 stars, no GitHub releases listed, config format changed at 0.5.0 (breaking); many Russian-language adopters (Habr), little English criticism; no 2026 critique found | Steiger's own `insignificant-slice` and `excessive-slicing` rules say that most `entities`/`features`/`widgets` slices used once should not exist, i.e. the tool itself pushes you back toward pages + shared. Layer renaming unsupported (Habr comment). FSD docs: migrate "only if current architecture hurts" | High: decision per new file (which layer?) with no mechanical answer; rules about segment names, plural entity naming, public-API sidestep are checkable but a lot to brief |
| bulletproof-react | 36.1k stars, sample apps for Next and Vite | The rule is flat (one feature tier); a piece shared by two features has no named home except `shared` | Low: 2 rules. Doc says features may not import each other; app composes; shared never imports features |
| Feature folders | the pattern behind Next/Remix colocation; no single owner | Needs a linter or it rots (our S2) | Low |
| DDD | huge in backend, rare as a frontend architecture; no packaged tooling | Overhead without domain logic | Medium: invites `domain/` `application/` folders with nothing in them |
| Nx / Turborepo | Nx `enforce-module-boundaries` is mature (tags + `depConstraints`) | Pays from several apps/teams; cost is tooling and a package.json per area | Medium: tags per project, but a2kay has one app |
| Barrel `index.ts` per area | FSD requires it; bulletproof-react advises against: "can cause issues for Vite to do tree shaking" | Cost grows with barrel depth: Atlassian reported 75% faster builds after removing barrels (blog, undated in fetch); 2026 posts say barrels are the main source of hidden import cycles. Vite dev serves modules unshaken (2026 post, unverified) | Barrels make knip report "unused export" noise and hide real consumers |

Sources: [FSD overview](https://feature-sliced.design/docs/get-started/overview) ·
[FSD tutorial](https://feature-sliced.design/docs/get-started/tutorial) ·
[steiger](https://github.com/feature-sliced/steiger) ·
[FSD docs repo](https://github.com/feature-sliced/documentation) ·
[bulletproof-react](https://github.com/alan2207/bulletproof-react) ·
[its structure doc](https://github.com/alan2207/bulletproof-react/blob/master/docs/project-structure.md) ·
[eslint-plugin-boundaries](https://github.com/javierbrea/eslint-plugin-boundaries) (1.0k stars) ·
[Nx module boundaries](https://nx.dev/docs/features/enforce-module-boundaries) ·
[TanStack Router file naming](https://tanstack.com/router/latest/docs/framework/react/routing/file-naming-conventions) ·
[Atlassian on barrels](https://www.atlassian.com/blog/atlassian-engineering/faster-builds-when-removing-barrel-files) ·
[barrels 2026](https://dev.to/childrentime/barrel-files-why-indexts-re-exports-hurt-tree-shaking-nextjs-dev-memory-and-tsc-2026-3kpm) ·
[Habr on FSD](https://habr.com/ru/post/890652) ·
[codecentric on FSD](https://www.codecentric.de/en/knowledge-hub/blog/feature-sliced-design-and-good-frontend-architecture).
Not verified: FSD v2.1 "pages-first" text (fetched pages did not carry it), npm download counts, steiger last release date.

## 3. Answers to the specific questions

### Q1. Is "areas with shared, never area-to-area" a recognised pattern?

| Source | Name for our `area` | Name for our `shared` | Cross rule |
|---|---|---|---|
| bulletproof-react | feature | shared (`components`, `hooks`, `lib`...) | features do not import each other; app composes them |
| FSD | slice (on the `pages` layer; "slices on the same layer cannot use each other") | `shared` layer | same-layer slices cannot import each other; only layers below |
| Nx | project with `scope:` tag | `scope:shared` | `depConstraints` |
| Ours | area | shared | area imports shared, never another area; app imports areas |

Yes, recognised: it is bulletproof-react's feature rule and FSD's `app > pages > shared` subset (the FSD tutorial itself says a small
app "may fit into three layers: App, Pages, and Shared"). So we already are FSD-with-three-layers. Cheap upgrade path exists if it hurts.

What we lose by skipping `entities`/`widgets`:

| Loss | Real here? | Handling |
|---|---|---|
| A named home for a reusable "kind tile" / "entity table" with domain knowledge | Yes, this is the one real pressure | Two-tier shared (below) |
| Rule that `widgets` may combine `entities` | No: no composition problem in a read-only UI | skip |
| Steiger's checks | Replaced by dependency-cruiser | skip |

Junk-drawer control for `shared/` (machine-checkable, ranked by strength):

| # | Rule | Enforcer |
|---|---|---|
| 1 | Two tiers: `shared/ui` (domain-free primitives: button, table, tabs; shadcn) cannot import `shared/kit` or `shared/api` | dependency-cruiser |
| 2 | `shared/kit` (ontology-aware pieces: entity-link, kind-tile, status, field-value, entity-table) may import `ui`, `lib`, `api`; none of them imports an area | dependency-cruiser |
| 3 | Promotion rule: a piece moves to `shared` on its **second** area consumer, never earlier (rule of two; a2kay's own primitive-shelf uses three for backend, one tier looser is fine for a UI of 4 areas) | convention, in the brief |
| 4 | No dead shared exports | knip (already in the gate) |
| 5 | Every folder in `shared/` is one of `ui kit lib api` | dependency-cruiser `from.path` allowlist on `^src/shared/(?!(ui\|kit\|lib\|api)/)` |

Untested: a rule that flags a `shared/kit` file with exactly one importer (steiger's `insignificant-slice` idea); dependency-cruiser has no
built-in "number of dependents" rule, a small script over `depcruise --output-type json` would. Not worth it before shared has ~30 files.

### Q2. How do areas link to each other?

| Mechanism | Verdict | Reason |
|---|---|---|
| Router paths as the contract (`/ui/e/<kind>/<id>`, `/ui/k/<kind>`) via a shared `EntityLink` / `KindLink` in `shared/kit` | ✅ | A URL is already the public API between pages; Overview tile to kind list and breadcrumb to kind list are both just links |
| `app` composition layer passing components or callbacks into areas | ❌ | Pages are routes; nothing composes them side by side. Needed only when one page embeds another area's widget (palette showing live entity? it should show `shared` pieces only) |
| Events / contract file between areas | ❌ | No cross-area state exists; Zustand is already marked for removal (review T6) |
| Area imports another area's route constant | ❌ | That is the import the rule forbids |

How `shared` builds a link without importing `app`: TanStack Router types links by module augmentation (`declare module "@tanstack/react-router"
{ interface Register { router: ... } }`), so `<Link to="/e/$kind/$id">` type-checks anywhere; if the augmentation lives in `app/router.tsx`, it is a
type-only global, not an import. Verify with `tsc` once (untested in this repo). Fallback: keep the link builders as plain string helpers in
`shared/lib/paths.ts`, and have the router reference the same constants.

An embedded second-area widget (Graph showing an entity card) is the single case that needs composition: render it in `app` and pass it down as `children`/props, or promote the card to `shared/kit`. Prefer promotion.

### Q3. Colocation, public API, barrels

| Concern | Placement | Why |
|---|---|---|
| Page, its components, hooks, area-only helpers | `areas/<a>/` | one change = one folder |
| API read hooks used by one area | `areas/<a>/api.ts` (hooks over `shared/api` client) | colocated; shared if a second area needs it |
| API client, generated types/valibot (`src/gen`), query-key helpers shared by 2+ areas | `shared/api` | the one boundary to the backend |
| Area styles | `areas/<a>/<a>.css` imported by `page.tsx`; tailwind utilities in tsx; `index.css` keeps tokens and base only | fixes S3 (1,416-line file). Check Tailwind 4 `@source` picks the area CSS (untested) |
| Tests | stay under `frontend/tests/features/<area>/` mirroring areas (vitest-cucumber, shared steps in `tests/steps/`); pure unit tests `*.test.ts` beside the module only if knip entry globs include `src/**/*.test.*` | colocating `.feature` files would pull them into knip `project` and the Vite graph; mirror instead |
| Public API | **the area's `page.tsx` only**, no `index.ts` | see below |

Barrel verdict: ❌ per-area `index.ts`. Reasons: (a) the router is the only legitimate consumer of an area, and it needs exactly one symbol (the page);
(b) a barrel adds an edge to every import and is the usual source of cycles; (c) knip then judges exports through the barrel; (d) Vite/Rolldown
shake production builds, but dev and dependency-cruiser both pay for barrels (sources above; Vite-version-specific claims untested). The enforced rule
"outside an area, only `app/router.tsx` may import `areas/*/page.tsx`" is the public API, with zero extra files. Route code-splitting also wants one lazy
entry per area (bundle is 528 KB, review T5): `lazy(() => import("../areas/entity/page"))` is that entry.

### Q4. dependency-cruiser rules

Replace the two-rule config; keep `no-circular` and `no-orphans` (extend orphans to allow `src/main.tsx`, `src/gen`). Dependency-cruiser `$1` in `pathNot` back-references the `from` capture group.

```js
forbidden: [
  // 1. area -> other area
  { name: "area-no-sibling", severity: "error",
    from: { path: "^src/areas/([^/]+)/" },
    to:   { path: "^src/areas/", pathNot: "^src/areas/$1/" } },
  // 2. area -> app
  { name: "area-no-app", severity: "error",
    from: { path: "^src/areas/" }, to: { path: "^src/app/" } },
  // 3. shared -> app or areas
  { name: "shared-no-up", severity: "error",
    from: { path: "^src/shared/" }, to: { path: "^src/(app|areas)/" } },
  // 4. shared tiers: ui is the bottom
  { name: "shared-ui-bottom", severity: "error",
    from: { path: "^src/shared/ui/" }, to: { path: "^src/shared/(kit|api)/" } },
  // 5. app reaches an area only through its page
  { name: "app-via-page-only", severity: "error",
    from: { path: "^src/app/" },
    to:   { path: "^src/areas/", pathNot: "^src/areas/[^/]+/page\\.tsx$" } },
  // 6. the generated contract is reached only through shared/api (and tests)
  { name: "gen-via-shared-api", severity: "error",
    from: { path: "^src/", pathNot: "^src/(shared/api|gen)/" }, to: { path: "^src/gen/" } },
  // 7. shared has only known folders
  { name: "shared-known-folders", severity: "error",
    from: { path: "^src/shared/(?!(ui|kit|lib|api)/)" }, to: {} },
  // 8. depth cap inside an area: areas/<a>/<dir>/<file>, no deeper
  { name: "area-max-depth", severity: "error",
    from: { path: "^src/areas/[^/]+/[^/]+/[^/]+/" }, to: {} },
]
```

Rules 7 and 8 use `to: {}` on a `from`-only pattern; dependency-cruiser fires them only for files that have a dependency, so a leaf file escapes.
Do these two as a `just`/vitest file-listing test instead (a 10-line test over `glob("src/**")`). Rules 1-6 are verified against the documented
syntax, not run in this repo (untested). Plant a forbidden edge, see the gate fail, remove it (AGENTS.md architecture rule).

Alternatives considered: `eslint-plugin-boundaries` (1.0k stars, element types with captured patterns) needs ESLint, but the gate uses biome: ❌.
Biome has no import-boundary rule that expresses these (untested for 2026 releases; check `noRestrictedImports` supports per-folder scoping via `overrides`:
if it does it can duplicate rules 1 to 3 cheaply, as a second net). steiger: ❌ it hard-codes FSD layer names.

### Q5. Migration from the current layout

State on 2026-12-10: `app/`, `areas/`, `shared/{ui,components,lib,api}` exist; stray `api/`, `components/ui/`, `lib/`, `pages/` directories linger (empty or being drained); `index.css` still monolithic.

| Step | Action | Done when |
|---|---|---|
| 1 | Finish the move; delete empty `api/ components/ lib/ pages/` | `find src -maxdepth 1` shows `app areas shared gen` plus entry files |
| 2 | Rename `shared/components` to `shared/kit` (ontology-aware pieces: block, field-value, status, stamp, markdown, api-error) | rule 4 and 7 green |
| 3 | Add rules 1-6 to `.dependency-cruiser.cjs`; plant a violation per rule | each fails once, then removed |
| 4 | Split `index.css` into area CSS; keep tokens in `index.css` | no area style rules left in `index.css` |
| 5 | `React.lazy` per area page; check bundle under 500 KB chunks | build warning gone |
| 6 | Mirror tests under `tests/features/<area>/`; record the rules in `docs/agents` via blueprint `[agents]` and a short ADR amending 0098 item 7 | gate green, ADR indexed |
| 7 | Feed the rule set to the shelf's `structure.slices` blueprint concern (milestone review S5) | shelf bead filed |

### Q6. Is "bounded context" worth borrowing for naming?

❌ Keep `area`. A bounded context names a model boundary with its own language and invariants. Our areas share one language (the ontology) and one
model (the backend's); they differ only by screen. "Bounded context" would mislead an agent into inventing per-area models and mappers, which is exactly the
overhead rejected in section 1. Do not name the folder `features` either: pages are not features, and `features` is also an FSD layer with other rules.
Note for the glossary: area = one route family and everything private to it.

## 4. Recommendation (one)

Adopt **three-tier "areas" (bulletproof-react features + FSD's three-layer subset), enforced by dependency-cruiser, no barrels, two-tier shared.**

| Item | Decision |
|---|---|
| Structure | `src/app` (router, shell, providers) > `src/areas/<area>` (page + private pieces) > `src/shared/{ui,kit,lib,api}`; `src/gen` generated; `src/main.tsx` entry |
| Imports | app imports areas only via `areas/*/page.tsx`; area imports shared only; shared imports never up; `shared/ui` imports neither `kit` nor `api` |
| Where shared pieces go | domain-free primitive: `shared/ui`; knows kinds, fields, status, entities: `shared/kit`; helper: `shared/lib`; backend access: `shared/api` |
| Promotion | on the second area consumer, in the second consumer's ticket; knip keeps shared honest |
| Cross-area links | router paths via `shared/kit` link components built on typed `<Link>`; no events, no composition layer until one area must embed another (then promote to `kit`) |
| Public API | `page.tsx`, lazy-loaded; no `index.ts` |
| Naming | `area`, never `feature`, `slice`, `bounded context` |
| Colocated | components, hooks, area `api.ts`, area CSS; features in `tests/features/<area>/` |
| Gate | rules 1-6 in dependency-cruiser; folder allowlist and depth cap as a small test; both written into the ADR and `docs/agents` |

Change it when:

| Trigger | Change |
|---|---|
| `shared/kit` passes ~30 files, or two areas keep needing one another's pieces | add a middle layer (`widgets`: may import kit, areas may import it); that is FSD's upgrade, not a rewrite |
| Work and Graph need to embed an Entity card or similar | promote the card to `shared/kit`; do not allow area to area |
| A second app (CLI web, mobile) shares code | packages via pnpm workspaces; Nx only if builds exceed minutes |
| The router goes file-based (TanStack file routes) | move `page.tsx` to routes dir with `-` prefix colocation; update rule 5 |
| Agents keep breaking the rules after the gate catches them | add the dependents-count script, not more layers |
| A real cross-area state arises (selection shared by Work and Graph) | a `shared/lib` store behind one hook; still no area to area |
