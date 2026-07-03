## Why

a2kay's node model rests on one property the ontology does not yet formalize: **a parent kind's composition** — which child kinds it contains and how many of each. Today the same fact is declared twice and inconsistently (a parent's `allowed_relations` lists `adr: 0..n` while `adr`'s own `required_relations` re-declares `parent: project`; a `project` both requires `timeline: 1` and separately lists `on_create_emit: [timeline]`). Making composition the single canonical property lets one knob drive **foldering** (card-1 → flat file, card-n → folder), **referential validation** (a child may only be created where its parent's composition permits it), **auto-emit** (derived, not hand-declared), and **AI intent**. This is the foundation change: the other node-model changes (shape/convert, id-links) build on the structure it establishes. Full rationale: `docs/design/node-model-architecture.md` §2 (D5, D6, D10) and §7 items 5–6.

## What Changes

- **Composition becomes canonical on the parent `KindSchema`.** A parent declares each child kind and its cardinality using the existing `required_relations`/`allowed_relations` + `RelationSpec.cardinality` vocabulary (`"1" | "0..1" | "0..n" | "1..n"`). No new field type; this formalizes and constrains what the fields already express.
- **Foldering keys on the composition maximum.** max=1 → the child sits as a flat file per its `file_pattern`; max=n → a grouping folder (materializes on the first child; git does not track empty folders). `file_pattern` stays hand-authored in v1; a schema-load **consistency check** enforces that the pattern agrees with the declared cardinality/shape.
- **Referential integrity on composition.** A composition referencing an unknown child kind is flagged at schema load; creating a child whose parent's composition does not permit it (kind not allowed, or card-1 count exceeded) is a validation finding.
- **§7 item 5 — single-sided relations.** Parent-declared composition is canonical; a child's allowed parents are **derived** (every kind whose composition includes it). Child-side `parent`/`of` relation entries are removed from the bootstrap kinds unless code inspection shows they carry a distinct named frontmatter-ref edge.
- **§7 item 6 — derived `on_create_emit`.** Auto-emit of a required card-1 companion (e.g. `project` → `timeline`) is **derived from composition**, not separately declared. The `on_create_emit` field remains only as an explicit override.
- **One cardinality mechanism.** The child-side `cardinality_per_instance_per_parent` (used by `timeline.yml`) is **subsumed** by parent-declared composition and removed. `cardinality_per_instance` (the profile-style vault-global singleton) is unaffected.
- **`intro` surfaces composition** so agents can read a parent's child structure.

## Capabilities

### New Capabilities
<!-- none — this formalizes existing behavior -->

### Modified Capabilities
- `ontology-engine`: composition is the canonical parent-declared structure; child allowed-parents are derived; `on_create_emit` for required card-1 companions is derived from composition; `cardinality_per_instance_per_parent` is removed in favor of parent composition; schema-load consistency check between `file_pattern` and cardinality/shape.
- `bootstrap-ontology`: the 10 bootstrap kinds migrate to single-sided (parent-canonical) composition; `timeline` drops `cardinality_per_instance_per_parent` and its `of` back-relation; `project`/`research` express `timeline` as a required card-1 composition (auto-emit derived).
- `validation-service`: new referential checks — composition references a known kind; child-create permitted by parent composition (kind allowed + card-1 count not exceeded); pattern↔cardinality consistency at schema load.
- `graph-index`: cardinality-driven foldering resolution (card-n grouping folder materializes on first child).

## Impact

- **Code:** `core/schema.py` (composition accessors on `KindSchema`), `core/file_pattern.py` + `routers/_entity_helpers.py` (cardinality→folder resolution), `services/validation.py` (referential + consistency checks), `services/ontology_store.py` (load-time consistency check; drop removed fields), `routers/meta.py` (`intro` surfaces composition), `src/a2kay/bootstrap/ontology/*.yml` (single-sided migration).
- **Data / migration:** bootstrap YAML shape changes (single-sided relations, no `cardinality_per_instance_per_parent`). Existing vault entities are **not** rewritten; drift surfaces as warnings per the ratchet posture. No id or path changes.
- **Dependencies:** none new.
- **Surface:** no new MCP verbs; `intro` output gains composition. `convert`/foldering behavior consumed by later changes (shape-and-convert depends on this).
- **Breaking:** the removed schema fields (`cardinality_per_instance_per_parent`, redundant child back-relations) are **BREAKING** for any hand-authored ontology YAML that used them; the bootstrap kinds are migrated in this change.
