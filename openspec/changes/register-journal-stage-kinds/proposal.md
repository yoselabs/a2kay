## Why

The ontology decisions in `a2kay-vault/ontology-decisions.md` (D1–D6, resolved
2026-07-11..14) established that the vault's most valuable un-migrated content —
health problem/med registers (119/122), hypothesis registers, daily-flow journals,
and client-engagement phase structure — cannot be modeled today because three
container/leaf mechanisms are missing. Three domains (health, relationships, hypothesis
tracking) each independently invented the same shape: a list of stable-id items with
a mutable status and an append-only history. This change introduces the primitives
that shape composes from, so the precious 20% can migrate faithfully instead of being
flattened to prose. It is the first of three engine changes the decisions crystallized
into; it deliberately excludes the edge-extraction refactor and the smaller engine bits.

## What Changes

- Add **`register`** (container) + **`register_item`** (leaf). The register's own
  frontmatter declares `item_kind` (the domain word — `hypothesis`/`problem`/`lead`/…)
  and a `status_vocab`; items are `{n:04}-{slug}.md` with **stable, never-reused ids**,
  a mutable `status`, and an append-only body. Hypotheses, health problems, inbox,
  leads, and risk registers all compose from this one mechanism. Hypothesis modeling
  (D2) collapses into it — no separate `hypothesis` kind.
- Add **`journal`** (leaf): id = the date `YYYY-MM-DD`, **idempotent** (creating a
  second journal for the same date is a hard error), UTC, file pattern
  `{parent_path}/journal/{yyyy}/{mm}/{yyyy-mm-dd}.md`. One append-only stream per container.
- Add **`stage`** (container): child of `project` **or** `research`, **exactly one
  level deep** (no stage-in-stage), `{parent_path}/stages/{nn-slug}/`, holds any kind,
  ordered by slug prefix (no ordering edges). Optional grouping, used when client-turn
  structure is real. `stage` is added to `project`'s and `research`'s allowed relations.
- **Transitive containment queries:** `graph_query(parent=…)` rolls up through one
  level of stage nesting, so "all decisions for project X" reaches into its stages
  automatically (the "graphs built correctly around it" guarantee from D6/Round 5).

No breaking changes to existing kinds. `purchase_list` stays as-is (it remains a valid
standalone leaf; retrofitting it as a register instance is explicitly out of scope here).

## Capabilities

### New Capabilities
- `register-kind`: the `register` container + `register_item` leaf, container-declared
  `item_kind`/`status_vocab`, stable-id/mutable-status/append-only-history semantics.
- `journal-kind`: the append-only dated `journal` leaf (date id, idempotent, UTC, year/month path).
- `stage-kind`: the `stage` phase container under project/research, one level deep, any-kind children.

### Modified Capabilities
- `graph-index`: containment queries become transitive through one level of stage
  nesting (parent rollup reaches stage children).

## Impact

- New kind YAMLs + templates under `src/a2kay/bootstrap/packs/` (kernel pack); `project`
  and `research` kind YAMLs gain a `stage` allowed relation.
- Graph indexer / `graph_query`: a transitive-descendants traversal for the `parent` filter.
- Ontology engine: container-declared `item_kind`/`status_vocab` handling — design.md
  decides whether this is kernel validation or a documented convention.
- Unblocks precious-content migration (119/122/126, hypothesis registers, daily journals)
  and the client-engagement stage structure in the Projects-side remediation. No consumer
  wire/API breakage; purely additive kinds + one query-semantics extension.
