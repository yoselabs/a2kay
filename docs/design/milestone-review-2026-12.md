# Milestone review, 2026-12-10: the web UI rewrite so far

Scope: epic a2kay-lsdg (ADR 0098), the shelf and blueprint work around it, from the first scaffold to the Entity page. State: Overview, Entity and kind list built; Work and Graph not started. 1,452 commits in the repo, 76 test files in `frontend/`, 3,337 lines of tsx.

Not measured here: how the pages look in a real browser (none of the three was opened); the deploy runs; the backend beyond the verbs this epic touched. Verdicts are judgments from this session's evidence, not benchmarks. "Untested" is stated where it applies.

## 1. Problems met, by cause

### Structure (the one the owner named)

| # | Problem | Evidence | Verdict |
|---|---|---|---|
| S1 | The frontend is layered by file type (`components/`, `lib/`, `pages/`, `api/`), not sliced by feature. The Entity page is 4 components + 3 lib files + 1 page + 1 hook set, in 4 folders | `frontend/src` listing; `entity-*` files in `components/` and `lib/` | ❌ Wrong shape. A change to Entity touches 4 folders; nothing stops Overview importing Entity internals |
| S2 | No rule enforces any boundary in the frontend: dependency-cruiser checks only cycles and orphans | `.dependency-cruiser.cjs` | ❌ A layering the gate cannot see is a wish |
| S3 | `index.css` is one 1,416-line file holding every page's styles | `wc -l` | ❌ Slices would own their styles |
| S4 | The backend has the decision (ADR 0045: seven domains named for tests and code, move "over time") and a measured slice map (shelf `docs/research/a2kay-slice-map.md`: 225 modules, 157 cross-slice import statements, 35 flat singletons in `services/`). The code move is only partly done | ADR 0045 item 5; slice map | ⚠️ Decided, researched, unfinished |
| S5 | Blueprint never advertised vertical slicing. A search of `packages/blueprint/src` for "slice"/"vertical" finds nothing: no rule, no template, no stack guidance. Slicing lives in one research note and one a2kay ADR | grep over the shelf | ❌ Blueprint's job is to set the standard shape; it is silent on the biggest structural choice |

### Tooling and generated code

| # | Problem | Evidence | Verdict |
|---|---|---|---|
| T1 | The valibot generator emitted `v.object({})` for any `additionalProperties` that is a union or `$ref`, so valibot stripped every key. Row `fields` were empty in production code paths and no test noticed until an agent used it. Fixed with a resolver override (a2kay-lsdg.20) | `valibot.gen.ts`, hey-api 0.99.0 | ❌ A generator that silently drops data, patched by config |
| T2 | The generator needs TypeScript 5 and the app is on TypeScript 7, so `frontend/gen/` is a second package with its own lockfile | `frontend/gen/package.json` | ⚠️ A workaround that is a permanent second toolchain |
| T3 | Refusal samples (a 403 body) were validated as 200 replies; the contract tool had no notion of a refusal until patched by hand | refusal-samples.patch | ⚠️ Fixed; the contract format still has no first-class "error sample" |
| T4 | `@amiceli/vitest-cucumber` is a small project; step phrases, `Step` keyword, outline quirks cost agent time. 123-case outlines in one feature | harness work, kind-list.feature | ⚠️ Works, fragile bus factor |
| T5 | Bundle 528 KB trips Vite's 500 kB warning | build output | ⚠️ Not split; one route tree |
| T6 | Zustand is a dependency used in one file; class-variance-authority, tailwind-merge, radix-ui in 1 to 2 files each | grep of `src/` | ❌ Zustand for one toggle is dead weight; the shadcn trio is justified only while `components/ui/` grows |
| T7 | Palette rounds: three design directions rejected (Claude-alike palette, hash routing) before p2 Harbor. Cost came from deciding the look late, not from the stack | session | ⚠️ Process, not tech |

### Gate and process

| # | Problem | Evidence | Verdict |
|---|---|---|---|
| G1 | Receipts skip a step when its inputs are unchanged. A subagent's gate "passed" with test units skipped; the real run in a fresh tree failed 8 tests | earlier gate run | ❌ Green by receipt is not green; every agent report had to be re-gated by hand |
| G2 | Agents ran `just check > file` against the written rule (bare, no redirect) | Overview agent report | ⚠️ The rule is in AGENTS.md; briefs must repeat it |
| G3 | `agents.worktrees-in-sync` compares against `origin/main`, so after 24 hours the only way to turn the gate green is a push to `main`, which deploys | `agents.py` `_merge_base_ref` | ⚠️ By design (ADR 0019), but it makes the gate demand a deploy |
| G4 | `blueprint` failed the pre-push on an ADR index mismatch from uncommitted ADRs | earlier | ⚠️ Fixed by ordering |
| G5 | Subagent worktree could not write into the main tree; changes came back as patches, one malformed | backend verbs work | ❌ Parallel agents on a shared tree is the only mode that worked, and it forces serial work |
| G6 | knip fails on unused exports: an agent exported builders nothing imported (twice, one missed by my own sed) | gate logs | ⚠️ The gate caught it; fine |
| G7 | `bd` rejects bugs and epics missing sections, and terse close reasons | refiled twice | ⚠️ Friction, by design |

### Open defects (not fixed)

| # | Problem | Status |
|---|---|---|
| D1 | The owner API outline needs `@bundled_jobs` in this tree to pass; on `main` it passes without it. Unexplained | open |
| D2 | A flaky job test, "failed to invoke claude CLI" | bug bead filed |
| D3 | Untested: skip-link focus and the `/` shortcut in a real browser; `DigestCache` on a real vault; Vite dev proxy for `/v1`; the three pages in a browser | open |
| D4 | Overview gaps: "need attention" count, job last-run time and valid-job count, `synced_at` | no ticket |
| D5 | `find.order` accepts only `-when`: kind list headers cannot sort (G9) | open verb gap |
| D6 | Out-links "All N" on Entity not built | open |

## 2. What to change

### Structure: vertical slices, frontend first ✅

Do: reorganise `frontend/src` into slices, one folder per feature, each owning its page, components, lib, hooks and styles; a shared layer below them; and enforce it in the gate.

Proposed shape:

- `app/` router, providers, shell
- `slices/overview/`, `slices/entity/`, `slices/kind-list/` (later `work/`, `graph/`), each with `page.tsx`, its components, its `lib`, its `reads`
- `shared/` `ui/` (shadcn), `api/` (client, generated), `lib/` (kind hash, time, status, markdown)

Rules, enforced by dependency-cruiser (today it checks only cycles and orphans): a slice imports `shared/` and never another slice; `shared/` imports no slice; `app/` imports slices. A forbidden edge is planted, the gate fails, the edge is removed, and an ADR records it, as AGENTS.md already requires for the architecture map.

Cost: a mechanical move of about 45 files, plus splitting `index.css` per slice. Tests move with their slices. It is cheapest now, before Work and Graph add two more slices.

Not Feature-Sliced Design (FSD) in full: FSD's seven layers and public-API ceremony are heavy for four slices. Take its core rule (slices do not import each other) and nothing else.

Backend: finish ADR 0045's code move in the slice map's order; that is a separate epic and the slice map already sizes it (157 edges to remove, largest `retrieval -> search`, 16). ❌ Not this milestone's work, but it should get a bead and a date.

### Blueprint: advertise slicing ✅

Blueprint should carry a `structure.slices` concern: for each stack, a declared slice layout and a generated import contract (import-linter for Python, dependency-cruiser for TypeScript), so a repo that has no slices fails an audit row instead of passing in silence. Today S5 means every repo built from blueprint repeats this mistake. Needs a shelf ticket and a design pass; the shelf's own AGENTS.md says to promote the moment a pattern is shape-proven, and this one is (a2kay's ADR 0045 plus the slice map).

### Technology verdicts

| Part | Verdict | Reason | Replacement to assess |
|---|---|---|---|
| React 19, Vite 8, Tailwind 4, TanStack Query and Router, valibot, marked, @tanstack/react-virtual | ✅ keep | Each does its job; the problems were not theirs | none |
| TypeScript 7 | ✅ keep, but it forces T2 | Native compiler is fast; generator split is the cost | revisit when hey-api supports 7 |
| `@hey-api/openapi-ts` valibot output | ❌ replace or wrap | T1 corrupted data silently; the fix is a config override of generator internals | assess `orval` (valibot target), or generate types only (`openapi-typescript`) and derive validation from one hand-checked path; either must pass a round-trip test that every committed sample parses with all keys intact (a test this repo lacked) |
| Zustand | ❌ remove | One use. Either the Router's search params or a 15-line theme hook does it | delete the dependency; reintroduce only for real cross-slice state |
| `@amiceli/vitest-cucumber` | ⚠️ untested alternative | Works; risk is the project size, and outlines make 123-case features | assess plain vitest with Given/When/Then helpers keeping the `.feature` files as the spec, or `quickpickle`. Do not switch without a spike: 76 test files depend on the current one |
| happy-dom | ⚠️ keep for now | Fast; a zero-height scroller needed an assumed 640 px window (kind-list) | real-layout checks need a browser test; assess Vitest browser mode with Playwright for the 3 or 4 layout-dependent scenarios only |
| shadcn trio (cva, tailwind-merge, radix-ui) | ⚠️ keep while `components/ui/` is used | Justified if the UI set grows; 7 ui files today | none |
| `@tanstack/react-router` | ✅ keep | History routing works with the guard change | none |

## 3. Proposed order

1. Commit the open `fields` fix (a2kay-lsdg.20). The review was written on top of it.
2. **Slice the frontend** (one ticket, mechanical, gate-enforced). Then Work and Graph are built as slices from day one.
3. Generator spike: round-trip test over all samples first (it would have caught T1), then decide keep or replace.
4. Remove Zustand.
5. Blueprint `structure.slices` ticket in the shelf, with a2kay as the first consumer.
6. A browser pass over the three pages (D3), before building Work.
7. Backend slice move: epic with a date, not this milestone.

Decisions that are the owner's: the order above; whether to swap the test runner (a spike, not a switch); whether the backend slice move gets scheduled now.
