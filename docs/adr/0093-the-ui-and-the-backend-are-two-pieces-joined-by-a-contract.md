---
id: 0093
title: The UI and the backend are two pieces joined by a contract
statement: The web UI (ui/) and the Python backend are two software pieces in one repository, each built, tested and gated alone, joined only by a committed contract (schema, sample responses, kind names); neither reads the other's source.
concerns: [server, ui]
status: accepted
decided_by: owner
updated: 2026-11-22
---

# 0093 — The UI and the backend are two pieces joined by a contract

Epic a2kay-bde0. The UI was ~3.8k lines of JavaScript tested from Python (node run under pytest, a Python freshness
test for `style.css`, Python guards scanning UI source). Measured 2026-11-22: 57% of the UI (`app.js`, `livegraph.js`)
had no behavioural test, and the Python coverage floor said nothing about it.

## Decision

1. **Two pieces, one repository, two folders.** `ui/` (the [UI](../../CONTEXT.md#ui)) and the Python backend ship in one
   wheel, one release. Each folder behaves as if it were its own repository: it builds, tests and passes its gate
   alone, given only the contract.
2. **The UI is a top-level `ui/` project** with its own `package.json`, lockfile, vitest tests beside the code,
   strict types, Biome, knip, dependency-cruiser and Tailwind. Each stack runs its own tests under its own runner
   (vitest, pytest); no stack drives another's. (Until 2026-12-09: `checkJs` types with `noEmit` and no build step; the
   stack is now ADR 0098's.)
3. **The [contract](../../CONTEXT.md#contract) is a committed artifact, not shared files.** `contract/` holds a JSON
   schema generated from the backend's pydantic wire models, one sample response per call the UI makes, and
   `kinds.json`. Backend test: real responses validate against the schema. UI test: vitest feeds the samples to UI
   code. Neither side reads the other's source.
4. **What the UI produces, the UI guarantees.** `style.css` freshness is a UI gate step (rebuild, fail on diff).
5. **ADR 0082 (no script names an installed kind) needs the contract.** The kind list lives in the backend, so the
   backend exports the shipped kind names to `contract/kinds.json` and the UI test reads that file.
6. **A UI-only change runs only UI gate steps; a Python-only change skips them** (`gate-inputs.toml`, per step).
7. **No overrides** for the node rows (types, tests, coverage, architecture, hooks): the work is done.
8. **Not done now:** separating content from backend further; a runtime build step. The server still serves plain files
   and runtime needs no npm. (A UI framework and bundler were listed here until 2026-12-09; ADR 0098 adopts both, with the
   build committed.)

## Why

- One release, one owner: separate repositories fit separate cadence or owners, and neither exists.
- A contract makes the join checkable from both sides, so a wire change fails a test instead of a page.
- Each guarantee sits with the software that produces it, so the gate for a piece can run in seconds alone.

## Rejected

- Two repositories: one release, no separate owners; adds version coordination for nothing.
- Overrides with an expiry for types, tests, coverage: records a gap blueprint can close and removes the only cheap check
  reaching the untested 57%.
- Porting the tests to vitest in place at the repo root: leaves the mixed root.
- Editing blueprint's checkpoints to keep rows "new", or a token `node --test` script: hides or games the row.
- Shared source files as the join: couples the two pieces' internals; the contract is what is promised.

## History

- 2026-11-22: owner decided in a grill (epic a2kay-bde0). Amends ADR 0103 item 6.
- 2026-12-09: ADR 0098 amends items 2, 4 and 8. Item 2: the UI's stack is React with Vite, not "no build step". Item 4: the
  guarantee covers the whole committed build, not only `style.css`. Item 8: a framework and bundler are adopted.
  The contract (item 3) gains generated TypeScript types and valibot schemas.
- 2026-11-28: the folders were renamed (shelf-a0sn): `ui/` is now `frontend/`, and the Python stack (`src/`, `tests/`, `src/evals/`, `pyproject.toml`, `uv.lock`) lives in `backend/`. The decision is unchanged; read every path above with those names.
