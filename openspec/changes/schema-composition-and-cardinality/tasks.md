## 1. Composition accessor (tests-first)

- [ ] 1.1 Write tests for `KindSchema.composition()` returning `{child_kind: (min, max, relation_name)}` from `required_relations` + `allowed_relations`, covering all four cardinality tokens (`"1"`, `"0..1"`, `"0..n"`, `"1..n"`)
- [ ] 1.2 Implement the composition accessor on `KindSchema` (`core/schema.py`); no new stored field, pure interpretation of existing relation tuples
- [ ] 1.3 Write tests for `valid_parents(child_kind)` derivation (every kind whose composition includes the child)
- [ ] 1.4 Implement valid-parents derivation (a schema-set query helper; place next to the ontology store or schema module per DI shape)

## 2. Single-sided relation migration (§7 item 5)

- [ ] 2.1 Inspect `graph_indexer` to determine, per child kind (`adr`, `timeline`, `scoping_doc`), whether its child-side parent/of relation currently produces a graph edge backlinks depend on (design D-2 open question)
- [ ] 2.2 For each edge-bearing case, re-source the edge derivation from the parent's composition so removing the child-side declaration does not drop the edge
- [ ] 2.3 Write a real-vault read-only reindex assertion (`KAY_VAULT` opt-in) capturing pre-change backlink counts for `adr`/`timeline`/`scoping_doc`/`project`/`research` as the baseline to preserve
- [ ] 2.4 Remove child-side parent/of relation declarations from `adr.yml`, `timeline.yml`, `scoping_doc.yml`; update `ontology_store` load/dump if the shape changes

## 3. Remove cardinality_per_instance_per_parent (§7, D-4)

- [ ] 3.1 Write test that "one timeline per project" is enforced from parent composition (reason `cardinality_per_parent_exceeded` preserved) with no `cardinality_per_instance_per_parent` present
- [ ] 3.2 Remove `cardinality_per_instance_per_parent` from `KindSchema` (`core/schema.py`) and from `ontology_store` load/dump (`_to_yaml`/`_from_yaml`)
- [ ] 3.3 Remove `cardinality_per_instance_per_parent: 1` from `timeline.yml`
- [ ] 3.4 Re-source the per-parent count enforcement from the child-create referential check (task 5)

## 4. Derived on_create_emit (§7 item 6, D-3)

- [ ] 4.1 Write tests: creating a `project`/`research` with no `on_create_emit` still auto-creates the required card-1 `timeline`; an explicit `on_create_emit=["timeline"]` alongside required-card-1 composition emits exactly one (no double-emit); depth-cap-1 preserved
- [ ] 4.2 Implement derivation: at create, compute required card-1 companions from parent composition, honor explicit `on_create_emit` first, fill the rest, never double-emit (`routers/entity.py` / `_entity_helpers.py`)
- [ ] 4.3 Remove `on_create_emit` from `project.yml` and `research.yml`

## 5. Referential validation (D-6)

- [ ] 5.1 Write tests: composition referencing an unknown kind flagged at schema load + in `validate_vault`; child-create rejected when kind not in parent composition (`child_kind_not_permitted`); second card-1 child rejected (`cardinality_per_parent_exceeded`)
- [ ] 5.2 Implement composition-target-known check at schema load (`services/ontology_store.py` load path + `services/validation.py`)
- [ ] 5.3 Implement child-create permission check (parent composition permits kind + card-1 count) in the create path, routed through the existing `ValidationService` severity model
- [ ] 5.4 Ensure findings appear in `graph.validate_vault()` output with correct severity (block new/updated kinds, warn+baseline bootstrapped drift)

## 6. file_pattern ↔ cardinality/shape consistency (D-5)

- [ ] 6.1 Write tests: card-n child without grouping segment rejected on register (`pattern_cardinality_mismatch`); card-1 flat pattern passes; container kind pattern must end `/README.md`; bootstrapped mismatch is warn+baseline not block
- [ ] 6.2 Implement the consistency check at schema load/register (`services/ontology_store.py` / `services/validation.py`), block for new/updated kinds
- [ ] 6.3 Baseline existing bootstrap kinds so known drift warns rather than blocks (ratchet)

## 7. Foldering resolution keys on cardinality (graph-index)

- [ ] 7.1 Write tests: first card-n child materializes the grouping folder; card-1 child stays flat with no per-kind folder
- [ ] 7.2 Confirm/adjust `core/file_pattern.py` + `routers/_entity_helpers.py` so target-path resolution reflects composition cardinality (existing `{parent_path}` behavior preserved)

## 8. Surface composition in intro

- [ ] 8.1 Write test that `intro` output includes each parent kind's composition (child kinds + cardinality)
- [ ] 8.2 Implement composition surfacing in `routers/meta.py` `intro`

## 9. Migration + gate

- [ ] 9.1 Run the real-vault read-only reindex (`KAY_VAULT`); confirm node and backlink counts for `adr`/`timeline`/`scoping_doc`/`project`/`research` match the task-2.3 baseline
- [ ] 9.2 Update any bootstrap-ontology / ontology-engine test fixtures affected by the single-sided migration
- [ ] 9.3 `make check` green across the whole codebase, no carve-outs (AGENTS.md §1)
