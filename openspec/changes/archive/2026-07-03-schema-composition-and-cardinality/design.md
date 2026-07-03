## Context

a2kay v0.1 ships a working ontology engine. Each `KindSchema` (`core/schema.py`) already carries `required_relations`, `allowed_relations` (both tuples of `RelationSpec{name, kind, cardinality}`), `on_create_emit`, `cardinality_per_instance`, and `cardinality_per_instance_per_parent`. Foldering is driven by hand-authored `file_pattern` strings (`core/file_pattern.py`), and creation-time companion emit is driven by `on_create_emit`. Validation (`services/validation.py`) enforces required fields/relations at warn severity by default.

The node-model design record (`docs/design/node-model-architecture.md`) establishes that **parent-declared composition** is the single property that should drive foldering, referential validation, and auto-emit. Three redundancies block that: (1) relations are declared from both ends (parent `allowed_relations` + child `required_relations`), (2) `on_create_emit` restates a required card-1 composition, (3) `cardinality_per_instance_per_parent` is a second cardinality mechanism alongside parent composition. This change removes the redundancy and makes composition canonical.

This is the **foundation** change: `shape-and-convert` depends on the shape/folder rules established here. It is deliberately narrow — it formalizes and de-duplicates existing structure; it does **not** introduce JSON Schema (that is `jsonschema-field-validation`), gate posture (that is `two-gate-validation`), or link format (that is `id-link-format`).

Constraints carried in: whole-codebase `make check` green with no carve-outs (AGENTS.md §1); tests-first; verbs are `async def` run via `asyncio.run` in tests, not pytest-asyncio; existing vault entities must not be rewritten (ratchet posture — drift warns, never blocks reads).

## Goals / Non-Goals

**Goals:**
- Make parent-declared composition the single source of truth for parent→child structure.
- Derive a child's allowed parents from composition (remove child-side back-relations where redundant).
- Derive required-card-1 companion auto-emit from composition (keep `on_create_emit` only as an explicit override).
- Remove `cardinality_per_instance_per_parent`; parent composition subsumes it.
- Add a schema-load consistency check between `file_pattern` and declared cardinality/shape.
- Add referential validation: composition targets a known kind; a child-create is permitted by the parent's composition (kind allowed + card-1 count not exceeded).
- Surface composition through `intro`.

**Non-Goals:**
- Auto-deriving `file_pattern` from composition + shape (later nicety; patterns stay hand-authored in v1).
- Dynamic fold-on-2nd (a flat card-1 file moving into a folder when a 2nd appears) — backlog; eager-by-cardinality only.
- The `leaf`/`container` `shape` field and `convert` behavior — owned by `shape-and-convert` (Change 3). This change establishes the cardinality→folder rule that Change 3 consumes.
- JSON Schema field validation, gate posture, id-link format — separate changes.
- Changing `cardinality_per_instance` (the vault-global singleton, e.g. `profile`).

## Decisions

### D-1: Composition is the parent's `required_relations` + `allowed_relations`, read as a unit
No new schema field. "Composition" is the interpretation of the parent's existing relation tuples as *the* declaration of contained child kinds and counts. `required_relations` with a card-1 target that has a companion template = a required singleton child (auto-emitted). `allowed_relations` = optional children with their max cardinality. A small accessor (`KindSchema.composition()` returning `{child_kind: (min, max, relation_name)}`) centralizes the reading so validation, foldering, and `intro` share one interpretation.
- *Alternative rejected:* a brand-new `composition:` block. More churn, a third way to say what the relation tuples already say, and a migration of all 10 bootstrap kinds for no semantic gain.

### D-2: Child allowed-parents are derived, not declared
A child kind's valid parents = every kind whose composition includes that child. The child-side `required_relations` entry naming its parent (`adr.parent`, `timeline.of`, `scoping_doc.parent`) is removed. **Decided (2026-07-04): for the three bootstrap kinds the child-side parent relation is redundant** — `adr`, `timeline`, and `scoping_doc` all physically nest inside their parent's folder, so the parent↔child bond is already carried by the `contained_in` edge (derived from the path, independent of any declaration). The removed declaration therefore drops no edge backlinks rely on. The reindex backlink-count check (task 2.3 → 9.1) is a **confirmation of that expectation**, not a decision point. Contingency only: if the count *does* move for some kind, re-source that edge from composition before finalizing — but this is not the expected path.
- *Alternative rejected:* keep both ends "for clarity." That is exactly the duplication D6 forbids and the `cardinality_per_instance_per_parent` mistake repeated.

### D-3: `on_create_emit` for required card-1 companions is derived
When a parent's composition has a required (min≥1) card-1 child whose kind ships a template, creation auto-emits that companion. `on_create_emit` remains a valid explicit field, but the bootstrap kinds stop declaring it for the derived case (`project`/`research` → `timeline`). The depth-cap-1 rule (no transitive emit) is unchanged. Precedence: an explicit `on_create_emit` entry is honored as-is; derivation only fills companions not already listed, so no double-emit.
- *Alternative rejected:* keep `on_create_emit` as the sole mechanism. Leaves the redundancy (project says both "requires timeline" and "emit timeline").

### D-4: `cardinality_per_instance_per_parent` is removed
`timeline`'s "one per project" is expressed by the parent's composition (`project` requires exactly one `timeline`, max=1). The child-create referential check enforces the count against the parent's existing children in the graph. The field is deleted from `KindSchema`, `ontology_store` (load/dump), and `timeline.yml`. The existing error reason `cardinality_per_parent_exceeded` is preserved (re-sourced from composition) so the behavior and its test survive.
- *Alternative rejected:* keep it as a child-side convenience. Two mechanisms for one fact; the thing this change exists to kill.

### D-5: Foldering keys on the composition maximum, checked against `file_pattern` at load
max=1 → flat file; max=n → grouping folder. In v1 `file_pattern` is still authored by hand, so the engine does not *generate* the path — it **checks consistency** at schema load: a max=n child's pattern must contain a grouping segment for that child; a max=1 child's pattern must not introduce a per-kind folder; a container kind's pattern ends `/README.md`. A mismatch is a schema-load validation finding (block for a newly registered/updated kind; warn+baseline for bootstrap drift). "Materializes on first child" is already how the filesystem behaves (git ignores empty dirs); no eager mkdir.
- *Alternative rejected:* auto-derive `file_pattern` from composition+shape now. Higher risk, touches every kind's on-disk layout, and the payoff (not hand-writing patterns) is small for 10 kinds. Deferred.

### D-6: Referential validation runs at two moments, reusing the existing severity machinery
(1) **Schema load** (`ontology_store`): every composition target resolves to a registered kind; `file_pattern` ↔ cardinality/shape consistent. (2) **Child create** (`entity.create` path): the parent's composition permits this child kind, and for a card-1 child the parent does not already have one. Both route through the existing `ValidationService` severity model (`validation_overrides`, `DEFAULT_SEVERITY`), so posture (warn vs block) stays per-kind configurable and consistent with v0.1. No new gate — that is Change 4.

## Risks / Trade-offs

- **Removing child-side back-relations could drop a graph edge backlinks depend on.** → D-2 makes edge-preservation an explicit per-kind check at implementation: if an edge is derived from the child-side entry, re-source it from composition before deleting the declaration; a real-vault read-only reindex (the existing `KAY_VAULT` opt-in test) must show unchanged backlink counts for `adr`/`timeline`/`scoping_doc`.
- **Bootstrap YAML shape change is breaking for hand-authored ontologies.** → Only the 10 bootstrap kinds exist today, all migrated in this change; the removed fields are documented in the proposal as BREAKING. No user vault outside the eval has custom kinds.
- **`file_pattern`↔cardinality consistency check could false-positive on legitimate hand-authored patterns.** → The check is conservative (grouping-segment presence, `/README.md` suffix, no per-kind folder for card-1) and baselined for existing bootstrap kinds via the ratchet; new violations block, known drift warns.
- **Deriving auto-emit changes creation side effects.** → Precedence rule (explicit `on_create_emit` honored first, derivation fills the rest, never double-emits) keeps the observable behavior identical for `project`/`research`; the existing "creating Project auto-creates Timeline" scenario must stay green unchanged.

## Migration Plan

1. Land schema accessors + validation checks behind tests (tests-first), with bootstrap kinds still in their current shape → prove the checks fire on the redundancy.
2. Migrate the 10 bootstrap YAML kinds to single-sided composition (drop child back-relations where non-edge-bearing, drop `cardinality_per_instance_per_parent`, drop derived `on_create_emit`).
3. Run the real-vault read-only reindex (`KAY_VAULT`) — node and backlink counts for `adr`/`timeline`/`scoping_doc`/`project`/`research` must match the pre-change baseline (311 nodes / documented edge counts).
4. `make check` green whole-tree.
- **Rollback:** revert the bootstrap YAML + schema field removals; the change is self-contained to the ontology/validation layer and touches no id, path, or stored entity.

## Open Questions

- ~~Per-kind, does the child-side back-relation carry a graph edge backlinks rely on?~~ **Resolved 2026-07-04 (D-2): redundant** — the three bootstrap children all nest in their parent's folder, so `contained_in` already carries the bond; removal is a clean delete, the reindex count is a confirmation. Contingency path documented in D-2 if a count moves unexpectedly.
- Should the `file_pattern`↔cardinality consistency check ship as `block` for newly-registered kinds immediately, or `warn` for one release then `block`? Leaning `block` for new/updated kinds (nothing legacy hits that path) + `warn`+baseline for the bootstrap set.
