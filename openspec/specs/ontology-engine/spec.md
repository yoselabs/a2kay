# ontology-engine Specification

## Purpose
TBD - created by archiving change a2kay-foundation. Update Purpose after archive.
## Requirements
### Requirement: Register entity kind with full schema

The system SHALL allow registering an entity kind via `ontology.register(...)` with a schema containing: `kind` (kebab-case identifier), `file_pattern` (path template with `{id}`, `{slug}`, `{parent}` placeholders), `template` (path to a .md skeleton file), `required_relations`, `allowed_relations`, `on_create_emit`, `validation_overrides`, and `cardinality_per_instance` (default: unbounded). The schema SHALL NOT include `cardinality_per_instance_per_parent`; per-parent child counts are expressed by the parent's composition (a required card-1 relation) and enforced by the child-create referential check.

#### Scenario: Successful kind registration

- **WHEN** `ontology.register(kind="project", file_pattern="Projects/{id}-{slug}/README.md", template="templates/project.md", required_relations=[{name:"timeline", kind:"timeline", cardinality:"1"}])` is called
- **THEN** the ontology config persists to `.a2kay/ontology/project.yml` at the vault root (portable; per the vault-layout capability)
- **AND** `ontology.list()` returns `project` among registered kinds

#### Scenario: Reject kind without template

- **WHEN** `ontology.register(kind="foo", file_pattern="Foo/{id}.md")` is called without a `template` field
- **THEN** the call fails with `ValidationError` reason `template_required`
- **AND** no config file is written

### Requirement: Update existing kind preserving instance compatibility

The system SHALL allow updating a registered kind via `ontology.update(kind, ...)`. Updates produce warn-class entries via the ValidationService for any existing entities of that kind which no longer satisfy the new schema (schema drift). Existing entities are NOT rewritten or invalidated.

#### Scenario: Schema drift surfaces as warning

- **WHEN** a `project` kind has 5 existing entities and `ontology.update("project", required_relations=[{name:"timeline"}, {name:"owner"}])` adds a new required relation
- **THEN** `graph.validate_vault()` reports 5 warnings (one per project lacking the new `owner` relation)
- **AND** all 5 existing project entities remain readable and editable

### Requirement: Describe is schema-derived

The system SHALL provide `ontology.describe(kind)` returning a description derived from the registered schema. The description MUST include: `kind`, `file_pattern`, `required_relations`, `allowed_relations`, `template_path`, `cardinality_per_instance`, `on_create_emit`, `validation_overrides`. No separate human-authored description field is stored.

#### Scenario: Describe returns schema-derived fields

- **WHEN** `ontology.describe("project")` is called after registration
- **THEN** the response contains exactly the schema fields (no extra free-text description field)

### Requirement: Cardinality enforced for singleton kinds

The system SHALL enforce `cardinality_per_instance` at entity creation time. If a kind declares `cardinality_per_instance=1`, attempting to create a second instance MUST fail with `ValidationError` reason `cardinality_exceeded`.

#### Scenario: Profile singleton rejects second instance

- **GIVEN** the `profile` kind is registered with `cardinality_per_instance=1`
- **AND** one profile entity already exists for the instance
- **WHEN** `entity.create(kind="profile", id="another-me")` is called
- **THEN** the call fails with `cardinality_exceeded`

### Requirement: File pattern is hard-enforced

The system SHALL refuse to register a kind whose `file_pattern` collides with another registered kind's pattern in a way that produces ambiguous resolution. Files outside any registered pattern are NOT entities — they are surfaced by `admin.reconcile` as orphans.

#### Scenario: Conflicting file_pattern rejected

- **GIVEN** kind `project` is registered with `file_pattern="Projects/{id}-{slug}/README.md"`
- **WHEN** `ontology.register(kind="study", file_pattern="Projects/{id}-{slug}/README.md")` is called
- **THEN** the call fails with `ValidationError` reason `file_pattern_collision`

### Requirement: on_create_emit auto-creates companion entities

The system SHALL, when creating an entity whose schema declares `on_create_emit`, also create each listed companion entity using the companion kind's template. The emit operation is depth-capped at 1 for v0.1 — companions of companions are NOT auto-created transitively.

#### Scenario: Creating Project auto-creates Timeline

- **GIVEN** `project` kind declares `on_create_emit=["timeline"]`
- **AND** `timeline` kind is registered with `file_pattern="Projects/{parent}/timeline.md"`
- **WHEN** `entity.create(kind="project", id="137", slug="example")` is called
- **THEN** `Projects/137-example/README.md` is created
- **AND** `Projects/137-example/timeline.md` is created from the timeline template
- **AND** the audit log records both creations

#### Scenario: No transitive emit cascade

- **GIVEN** `timeline` kind itself declares `on_create_emit=["timeline_initial_entry"]`
- **WHEN** a `project` is created (which emits a `timeline`)
- **THEN** the auto-created `timeline` does NOT trigger creation of `timeline_initial_entry`

### Requirement: Fields carry form-friendly metadata

The system SHALL allow each `FieldSpec` in a kind schema to declare optional `description` (human-readable help text) and `widget_hint` (e.g. `text`, `textarea`, `date`, `select`, `entity_ref`), and SHALL allow a kind to declare an optional `display_priority` (ordered list of field names). These fields are descriptive metadata that the deferred UI uses to render entity-edit forms without requiring a schema migration; they do NOT affect validation or storage in v0.1. They are returned by `ontology.describe`.

#### Scenario: Field metadata round-trips through describe

- **GIVEN** `project` kind registers a field `status` with `description="Lifecycle state"`, `widget_hint="select"`, and the kind declares `display_priority=["title", "status"]`
- **WHEN** `ontology.describe("project")` is called
- **THEN** the response includes the field's `description` and `widget_hint`
- **AND** the kind's `display_priority` ordering

#### Scenario: Missing form metadata is tolerated

- **GIVEN** a field declared with only `name`, `type`, `required` (no form metadata)
- **WHEN** the kind is registered and described
- **THEN** registration succeeds and the field's `description`/`widget_hint` are absent (not errors)

### Requirement: Validation overrides scoped per kind

The system SHALL accept `validation_overrides` per kind mapping check names (`required_field`, `required_relation`, `broken_ref`, `type_coerce`, `schema_drift`) to severities (`warn` | `block`). Unspecified checks default to `warn`. Vault-wide validation policy is NOT supported.

#### Scenario: Estimate kind blocks on required field

- **GIVEN** `estimate` kind registered with `validation_overrides={"required_field": "block"}`
- **WHEN** `entity.create(kind="estimate", id="e1", frontmatter={"title": "Q1"})` is called with the `client` required field missing
- **THEN** the call fails (write does not happen)
- **AND** the error reason is `required_field:client`

### Requirement: Parent composition is the canonical child structure

The system SHALL treat a parent kind's `required_relations` and `allowed_relations` (each a `RelationSpec` with `name`, `kind`, `cardinality`) as the single canonical declaration of which child kinds the parent contains and how many of each. A `KindSchema` SHALL expose its composition as a mapping from child kind to `(min, max, relation_name)` derived from these relation tuples, where cardinality tokens map as `"1"`→(1,1), `"0..1"`→(0,1), `"0..n"`→(0,unbounded), `"1..n"`→(1,unbounded). Composition is the shared source read by foldering, referential validation, auto-emit, and `intro`.

#### Scenario: Composition derived from parent relations

- **WHEN** the `project` kind declares `required_relations=[{name:"timeline", kind:"timeline", cardinality:"1"}]` and `allowed_relations=[{name:"adr", kind:"adr", cardinality:"0..n"}]`
- **THEN** the schema's composition reports `timeline → (1, 1)` and `adr → (0, unbounded)`

### Requirement: Child allowed-parents are derived from composition

The system SHALL determine a child kind's valid parents by inspecting every registered kind whose composition includes that child, rather than from a child-side parent relation. A child kind SHALL NOT be required to declare its own parent; where a bootstrap kind previously declared a child-side parent relation solely to name its parent, that declaration is removed and the relationship is read from the parent's composition.

#### Scenario: adr's valid parents come from parent composition

- **GIVEN** `project` and `research` both include `adr` in their composition, and `adr` declares no child-side parent relation
- **WHEN** the system resolves the valid parents of `adr`
- **THEN** it returns `project` and `research`

### Requirement: Schema load checks file_pattern against cardinality and shape

The system SHALL, when a kind schema is loaded or registered, verify that its `file_pattern` is consistent with the cardinality of the child under its parent's composition: a child with composition max greater than 1 MUST have a `file_pattern` containing a grouping segment for that child; a child with max equal to 1 MUST NOT introduce a per-kind folder; a container kind's `file_pattern` MUST end with `/README.md`. A mismatch on a newly registered or updated kind MUST fail with `ValidationError`; a mismatch on a bootstrapped kind is baselined and reported as a warning (ratchet).

#### Scenario: card-n child without grouping segment rejected on register

- **WHEN** `ontology.register` is called for a kind whose parent composition gives it max greater than 1 but whose `file_pattern` has no grouping folder segment
- **THEN** the call fails with `ValidationError` reason `pattern_cardinality_mismatch`

#### Scenario: card-1 child stays flat

- **GIVEN** a child kind with composition max equal to 1 and a flat `file_pattern` such as `{parent_path}/timeline.md`
- **WHEN** the schema is loaded
- **THEN** no `pattern_cardinality_mismatch` is raised

### Requirement: Fields support an optional value enum

The system SHALL allow a `FieldSpec` to declare an optional `enum` (a non-empty list of allowed values). The `enum` is round-tripped through the ontology store (YAML load/dump) alongside the existing field metadata, and compiles to a JSON Schema `enum` constraint enforced by the validation service. The form-metadata fields (`description`, `widget_hint`, `display_priority`) are unchanged and independent of `enum`.

#### Scenario: Enum round-trips through describe

- **GIVEN** a kind registers a field `status` with `enum: ["active", "parked", "done"]`
- **WHEN** the kind is persisted and reloaded, then `ontology.describe` is called
- **THEN** the field's `enum` is present and unchanged

#### Scenario: Field without enum is unconstrained by value

- **GIVEN** a field declared without an `enum`
- **WHEN** the kind is registered and described
- **THEN** no `enum` constraint is present and any correctly-typed value is accepted

### Requirement: Kind definitions are validated against the meta-schema on register and load

The system SHALL validate a kind definition against the packaged meta-schema when it is registered (`ontology.register`/`ontology.update`) and when loaded from disk (`ontology_store.load`). A definition that fails the meta-schema (e.g. an unknown `type` token, a malformed `fields` entry, a non-array `enum`) MUST be reported as a malformed-schema error on the register/update path; on the load path a malformed vault-resident kind is surfaced as a finding rather than silently accepted.

#### Scenario: Register rejects a malformed kind

- **WHEN** `ontology.register` is called with a `fields` entry whose `type` is not an allowed token
- **THEN** the call fails with a malformed-schema error naming the offending field
- **AND** no config file is written

#### Scenario: Bootstrap kinds load clean

- **WHEN** a fresh instance loads its 10 bootstrap kinds
- **THEN** every kind passes the meta-schema and registers normally

### Requirement: Shape is a declared kind property

The system SHALL allow a `KindSchema` to declare a `shape` of either `leaf` (a flat file that owns no folder and holds no children) or `container` (a per-node folder holding a `README.md` plus any children). `shape` is round-tripped through the ontology store (YAML load/dump) alongside the existing kind metadata. When `shape` is absent from a loaded kind (legacy ontologies predating this property), the system SHALL infer an effective shape from the `file_pattern`: `container` when one of the node's own identity placeholders (`{id}` or `{slug}`) appears in a directory (non-final) segment of the pattern (the node owns a folder), otherwise `leaf`. `{parent_path}` is the parent's path and never makes a container. When `shape` is declared, it MUST equal the shape implied by the `file_pattern`; a declared-vs-pattern disagreement is reported by `validate_vault` as a `schema_shape_mismatch` finding (warn-class), because the effective behavior still follows the pattern.

#### Scenario: Declared shape round-trips through the ontology store

- **GIVEN** a kind registers with `file_pattern="Areas/{id}-{slug}/README.md"` and `shape: container`
- **WHEN** the kind is persisted and reloaded, then `ontology.describe` is called
- **THEN** the kind reports `shape: container` unchanged

#### Scenario: Absent shape is inferred from the file pattern

- **GIVEN** a legacy kind loaded with `file_pattern="{parent_path}/decisions/{n:04}-{slug}.md"` and no declared `shape`
- **WHEN** the effective shape is resolved
- **THEN** it is `leaf` because no directory segment carries the node's own `{id}`/`{slug}` (it owns no folder)

#### Scenario: Parent-nested singleton infers leaf

- **GIVEN** a legacy kind loaded with `file_pattern="{parent_path}/timeline.md"` and no declared `shape`
- **WHEN** the effective shape is resolved
- **THEN** it is `leaf` because `{parent_path}` is the parent's path, not this node's identity, so the node owns no folder

#### Scenario: Declared shape disagreeing with the pattern is reported

- **GIVEN** a kind declares `shape: leaf` but `file_pattern="Areas/{id}-{slug}/README.md"` (a container pattern)
- **WHEN** `validate_vault` runs
- **THEN** a `schema_shape_mismatch` finding is reported for that kind (warn-class)

### Requirement: Fields declare read-side name aliases

A `FieldSpec` MAY declare `aliases`, an ordered list of alternative frontmatter keys that stand in for the canonical field name when **reading** an entity's frontmatter. Aliases are a parse-side compatibility concern: they let a vault authored with a foreign vocabulary (e.g. `name:` for a label) resolve against a kind that declares the canonical key (e.g. `title:`). Aliases have no effect on the write path — entities are still written with the canonical key. The system SHALL expose a single shared resolver so every read-side consumer resolves a field identically.

#### Scenario: Aliases round-trip through the ontology YAML

- **WHEN** a kind whose `FieldSpec` declares `aliases: [name]` is persisted and reloaded from its ontology YAML
- **THEN** the reloaded `FieldSpec` carries the same aliases as a tuple, and a `FieldSpec` with no aliases omits the key from its serialized form

#### Scenario: field_value returns the canonical value, else the first present alias

- **WHEN** `field_value(frontmatter, fieldspec)` is called for a field whose canonical key is absent but an alias key is present
- **THEN** it returns the value under the first present alias in declared order
- **AND** when the canonical key is present it returns the canonical value regardless of any alias
- **AND** when neither the canonical key nor any alias is present it returns `None`

#### Scenario: field_present reflects key existence under canonical or alias

- **WHEN** `field_present(frontmatter, fieldspec)` is called
- **THEN** it returns true iff the canonical key OR any declared alias key exists in the frontmatter, independent of the value (a key present with a `null` value still counts as present)

#### Scenario: label_field resolves a kind's human-label field

- **WHEN** `label_field(schema)` is called
- **THEN** it returns the kind's `title` `FieldSpec` when declared, otherwise its `display_name` `FieldSpec`, otherwise `None`

