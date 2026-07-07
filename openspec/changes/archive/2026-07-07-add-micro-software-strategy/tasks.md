## 1. Primitive-shelf capability

- [x] 1.1 Author the `primitive-shelf` spec (at archive → `openspec/specs/primitive-shelf/spec.md`):
  requirements for the lifecycle (`inline` → `shelved` → `promoted`), the rule-of-three promotion
  trigger, the born-now escape hatches (bug-fix; deep + external-reuse), the eviction rule for
  divergent sightings, and the requirement that every shelved entry records its call sites so
  promotion refactors all sites together. Scenarios: 2nd sighting shelves (not extracts); 3rd
  sighting triggers a promotion review; a bug-fix candidate is born now; a divergent count-2 entry
  is evicted.
- [x] 1.2 Create the living shelf ledger at `docs/design/primitive-shelf.md` (lifecycle rule at
  top, the seed tables from `design.md` §4 below it) and add a one-line pointer to it from the
  strategy record and from `AGENTS.md` (grep the shelf before hand-rolling a helper).
  *(Ledger reflects reality: `atomic-write` graduated inline→PROMOTED with 2 sites; pointer added to `AGENTS.md §2`.)*

## 2. Disposition record

- [x] 2.1 Confirm `design.md` §3 (the software tree + rejected abstractions + the three bugs) is the
  canonical disposition; no separate doc.
- [x] 2.2 Cross-check the two **reasoned-not-verified** verdicts before they harden: run a
  build-vs-adopt prior-art pass on `git-sync` (subprocess vs GitPython/dulwich/pygit2) and on
  `yaml→jsonschema`; update the tree if either flips.
  *(git-sync BUILD held — libs bypass the git credential helper/SSH agent; yaml→jsonschema FLIPPED to
  keep-inline — a 12-line single-caller helper is a shallow extraction. See design.md §3 cross-check.)*

## 3. Downstream roadmap (each becomes its own change; NOT implemented here)

- [x] 3.1 `fix-substrate-bugs` — bugs ①②③ (correctness-first). May split per-bug.
  *(Shipped `53d7635`: atomic write via born-now `atomic-write`, anthropic retry loop, dead HNSW dropped.)*
- [~] 3.2 `extract-mdfile` — atomic-write + content-hash optimistic concurrency; closes bug ①;
  promotes the `atomic-write` primitive.
  *(Partial: bug ① closed + `atomic-write` promoted `1eab5c9`; the `mdfile` package boundary + content-hash if-match deferred until a 2nd consumer.)*
- [x] 3.3 `extract-convert-md` — the reuse pilot; validate the policy/mechanism split (a2kay keeps
  the hard-coded chain; the package exposes engines + a configurable chain + the fidelity grader).
  *(Shipped `7584e9c`: first `packages/` uv-workspace member; AST-guarded zero-a2kay-import boundary; `render_stub_body` policy kept in a2kay.)*
- [x] 3.4 `dry-store-lifecycle` — the thin `DuckDBSidecar` connection helper across the 4 stores
  (NOT a `derived-index` lifecycle base — rejected in `design.md`). *(Shipped + archived.)*
- [x] 3.5 Further T1 seams as pulls appear: `anyllm`, `anyembed`, `git-sync`, `yaml→jsonschema`,
  `managed-region`. *(All resolved: `anyllm`/`anyembed`/`git-porcelain`/`managed-region` shipped —
  the first three as `packages/`, managed-region as an in-repo T0 primitive. `yaml→jsonschema` FLIPPED
  to keep-inline on the §2.2 cross-check. NB the original "+ adopt anthropic SDK / sentence-transformers"
  parentheticals did NOT happen: bug ② was closed with a hand-rolled retry loop and `anyllm` keeps the
  httpx adapter; `anyembed` keeps `transformers` directly — both hold their own translation seam.)*
- [x] 3.6 Dead-code sweep + systemic DRY. *(Sweep investigated → **zero deletions**: every candidate
  was a live verb, a wire-output field, or a declared-but-unwired parked seam — kept. S2/S3 DRY were
  minor and left inline; not worth a boundary.)*

## 4. Housekeeping

- [x] 4.1 Establish the `packages/` uv-workspace layout on the first real extraction (3.2 or 3.3),
  not before — workspace-in-repo; a member graduates to its own repo only on a real second consumer.
  *(Done in `extract-convert-md`: `[tool.uv.workspace] members=["packages/*"]`, dev tooling as a PEP 735 dependency-group so a bare `uv sync` stays hermetic.)*
- [x] 4.2 On archive, move the `primitive-shelf` spec into `openspec/specs/` and keep the shelf
  ledger (`docs/design/primitive-shelf.md`) as the maintained, living artifact. *(This archive.)*
