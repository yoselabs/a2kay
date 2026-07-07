## Why

a2kay carries code for two different reasons, and today they are tangled: **business logic**
(the ontology engine, the MCP verbs, discovery/intro/meta assembly — what a2kay is *for*) and
**substrate scar tissue** (glue that exists only because a library, framework, or provider is
awkward). Every line spent caring about a substrate's quirks is a line that does not express the
product, and it makes the product harder to read, test, and evolve.

A two-lens audit of the whole `src/a2kay` tree (a reuse lens and a simplification/over-DIY lens,
cross-checked by prior-art build-vs-adopt research) reached a consistent verdict: **a2kay is not a
messy codebase** — but its substrate layer is real, under-served by the ecosystem, and worth
pulling behind thin, deep seams so a2kay's domain code can "stop caring" about it. The audit also
surfaced three latent bugs and a repeatable way to decide *where to draw the line* that we do not
want to lose.

This change captures that method and its findings as durable OpenSpec artifacts, and stands up the
one *process* the method needs to keep working over time: the **primitive shelf**. It does **not**
implement any extraction or fix — those land as their own downstream changes, sequenced here.

## What Changes

- **Establish the `primitive-shelf` capability** — a living, rule-of-three ledger of candidate
  primitives. A helper's 2nd sighting is *recorded* (named + call sites); its 3rd sighting triggers
  a *promotion review* (extract into a real module, refactoring all sites together). Two escape
  hatches promote immediately (a bug fix; a deep module with obvious external reuse). Entries whose
  sightings diverge are *evicted*. The shelf is seeded with a2kay's current candidates.
- **Record the micro-software decomposition method** in `design.md`: the "stop-caring" litmus, the
  T0–T3 tier model, the dual justification (reuse XOR simplification) gated by the deep-module test,
  the entanglement×reuse 2×2, build-vs-adopt as a hard gate, and the design law for the "any-*"
  tier (*hide the compute boundary, surface the state boundary*).
- **Record the full disposition** (the "software tree") in `design.md`: every substrate candidate
  with its verdict (build / adopt / keep+wrap / defer / ride-along / rejected) and the evidence
  behind it, plus the rejected abstractions (derived-index, litellm, mdstore-ODM, `a2kit_extra`).
- **Sequence the downstream program** (bugs-first) as a roadmap of follow-on changes. No code in
  this change.

## Capabilities

### New Capabilities
- `primitive-shelf`: the shelf ledger and its lifecycle rules — the states (`inline` → `shelved` →
  `promoted`), the rule-of-three promotion trigger, the born-now escape hatches (bug-fix;
  deep+external-reuse), the eviction rule for divergent sightings, and the requirement that a
  candidate records its call sites so promotion refactors every site at once.

## Impact

- **Docs / process**: new `openspec/changes/add-micro-software-strategy/design.md` (method + tree +
  evidence + shelf). At archive, `primitive-shelf` becomes `openspec/specs/primitive-shelf/spec.md`
  and the shelf ledger lives as a maintained file (`docs/design/primitive-shelf.md`).
- **Code**: **none in this change.** The disposition it records drives downstream changes.
- **Tests**: none in this change (the `primitive-shelf` spec's scenarios are process assertions,
  authored with the spec at archive).
- **Dependencies**: none.
- **Sequencing (downstream roadmap, each its own change)**:
  1. `fix-substrate-bugs` — ① `ontology_store` non-atomic write (crash-corrupts a type def);
     ② `llm-adapter` marks errors retryable but never retries; ③ dead HNSW index +
     crash-corruption-prone `hnsw_enable_experimental_persistence` flag, both unused by the query
     path. Correctness-first.
  2. `extract-mdfile` — atomic-write + content-hash optimistic concurrency behind one module;
     closes bug ①; born-now primitive `atomic-write`.
  3. `extract-convert-md` — the reuse pilot (cross-vendor fallback + fidelity grader).
  4. `dry-store-lifecycle` — the `DuckDBSidecar` connection helper across the 4 stores (thin helper
     only; the `derived-index` lifecycle base is **rejected** — see design.md).
  5. Further T1 seams as reuse/simplification pulls: `anyllm`, `anyembed`, `git-sync`,
     `yaml→jsonschema`, `managed-region`.
- **Out of scope (non-goals)**: implementing any extraction, bug fix, or DRY pass; publishing any
  package to its own repo (workspace-in-repo first, graduate on a real second consumer); forcing
  single-backend wrappers (`git`, DuckDB) into false "any-*" costume.
