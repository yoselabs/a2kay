# ontology-engine Specification

## Purpose
The type system itself: registering and updating types with full schemas, describing them from the schema rather than from hand-written docs, and enforcing what a type declares — cardinality, file pattern, parent composition, field enums, nested object sub-fields, and the `statements` opt-in. Type definitions are validated against a meta-schema on both register and load, updates preserve instance compatibility, and writes are crash-safe. `on_create_emit` auto-creates companion entities, and every type declares a `when_to_use` trigger so an agent can choose between types without asking.

## Requirements

### Requirement: Register entity type with full schema

The system SHALL allow registering an entity type via `ontology.register(...)` with a schema containing: `type` (kebab-case identifier), `file_pattern` (path template with `{id}`, `{slug}`, `{parent}` placeholders), `template` (path to a .md skeleton file), `required_relations`, `allowed_relations`, `on_create_emit`, `validation_overrides`, and `cardinality_per_instance` (default: unbounded). The schema SHALL NOT include `cardinality_per_instance_per_parent`; per-parent child counts are expressed by the parent's composition (a required card-1 relation) and enforced by the child-create referential check.

#### Scenario: Successful type registration

- **WHEN** `ontology.register(type="project", file_pattern="Projects/{id}-{slug}/README.md", template="templates/project.md", required_relations=[{name:"timeline", type:"timeline", cardinality:"1"}])` is called
- **THEN** the ontology config persists to `.a2kay/ontology/project.yml` at the vault root (portable; per the vault-layout capability)
- **AND** `ontology.list()` returns `project` among registered types

#### Scenario: Reject type without template

- **WHEN** `ontology.register(type="foo", file_pattern="Foo/{id}.md")` is called without a `template` field
- **THEN** the call fails with `ValidationError` reason `template_required`
- **AND** no config file is written

### Requirement: Update existing type preserving instance compatibility

The system SHALL allow updating a registered type via `ontology.update(type, ...)`. Updates produce warn-class entries via the ValidationService for any existing entities of that type which no longer satisfy the new schema (schema drift). Existing entities are NOT rewritten or invalidated.

#### Scenario: Schema drift surfaces as warning

- **WHEN** a `project` type has 5 existing entities and `ontology.update("project", required_relations=[{name:"timeline"}, {name:"owner"}])` adds a new required relation
- **THEN** `graph.validate_vault()` reports 5 warnings (one per project lacking the new `owner` relation)
- **AND** all 5 existing project entities remain readable and editable

### Requirement: Describe is schema-derived

The system SHALL provide `ontology.describe(type)` returning a description derived from the registered schema. The description MUST include: `type`, `file_pattern`, `required_relations`, `allowed_relations`, `template_path`, `cardinality_per_instance`, `on_create_emit`, `validation_overrides`. No separate human-authored description field is stored.

The description SHALL additionally include a `constitution` field carrying the ingestion constitution slice relevant to this type: the `global` section body plus the body of every constitution section whose scope heading matches a field name the type declares. When `.a2kay/constitution.md` is absent, or no section matches, `constitution` SHALL be null or empty (never an error). The constitution content is read-only prose sourced from `.a2kay/constitution.md`; `describe` MUST NOT persist or derive constitution state.

#### Scenario: Describe returns schema-derived fields

- **WHEN** `ontology.describe("project")` is called after registration
- **THEN** the response contains exactly the schema fields (no extra free-text description field)

#### Scenario: Describe surfaces the type-scoped constitution slice

- **GIVEN** `.a2kay/constitution.md` has a `## global` section and a `## statements` section
- **AND** the `company` type declares a `statements` field
- **WHEN** `ontology.describe("company")` is called
- **THEN** the `constitution` field contains the `global` section body
- **AND** it contains the `statements` section body

#### Scenario: Describe omits non-matching constitution sections

- **GIVEN** `.a2kay/constitution.md` has a `## statements` section
- **AND** the `note` type does NOT declare a `statements` field
- **WHEN** `ontology.describe("note")` is called
- **THEN** the `constitution` field does NOT contain the `statements` section body
- **AND** it still contains the `global` section body if present

#### Scenario: Absent constitution file yields no constitution content

- **GIVEN** `.a2kay/constitution.md` does not exist
- **WHEN** `ontology.describe("company")` is called
- **THEN** the `constitution` field is null or empty
- **AND** no error is raised

### Requirement: Cardinality enforced for singleton types

The system SHALL enforce `cardinality_per_instance` at entity creation time. If a type declares `cardinality_per_instance=1`, attempting to create a second instance MUST fail with `ValidationError` reason `cardinality_exceeded`.

#### Scenario: Profile singleton rejects second instance

- **GIVEN** the `profile` type is registered with `cardinality_per_instance=1`
- **AND** one profile entity already exists for the instance
- **WHEN** `entity.create(type="profile", id="another-me")` is called
- **THEN** the call fails with `cardinality_exceeded`

### Requirement: File pattern is hard-enforced

The system SHALL refuse to register a type whose `file_pattern` collides with another registered type's pattern in a way that produces ambiguous resolution. Files outside any registered pattern are NOT entities — they are surfaced by `admin.reconcile` as orphans.

#### Scenario: Conflicting file_pattern rejected

- **GIVEN** type `project` is registered with `file_pattern="Projects/{id}-{slug}/README.md"`
- **WHEN** `ontology.register(type="study", file_pattern="Projects/{id}-{slug}/README.md")` is called
- **THEN** the call fails with `ValidationError` reason `file_pattern_collision`

### Requirement: on_create_emit auto-creates companion entities

The system SHALL, when creating an entity whose schema declares `on_create_emit`, also create each listed companion entity using the companion type's template. The emit operation is depth-capped at 1 for v0.1 — companions of companions are NOT auto-created transitively.

#### Scenario: Creating Project auto-creates Timeline

- **GIVEN** `project` type declares `on_create_emit=["timeline"]`
- **AND** `timeline` type is registered with `file_pattern="Projects/{parent}/timeline.md"`
- **WHEN** `entity.create(type="project", id="137", slug="example")` is called
- **THEN** `Projects/137-example/README.md` is created
- **AND** `Projects/137-example/timeline.md` is created from the timeline template
- **AND** the audit log records both creations

#### Scenario: No transitive emit cascade

- **GIVEN** `timeline` type itself declares `on_create_emit=["timeline_initial_entry"]`
- **WHEN** a `project` is created (which emits a `timeline`)
- **THEN** the auto-created `timeline` does NOT trigger creation of `timeline_initial_entry`

### Requirement: Validation overrides scoped per type

The system SHALL accept `validation_overrides` per type mapping check names (`required_field`, `required_relation`, `broken_ref`, `type_coerce`, `schema_drift`) to severities (`warn` | `block`). Unspecified checks default to `warn`. Vault-wide validation policy is NOT supported.

#### Scenario: Estimate type blocks on required field

- **GIVEN** `estimate` type registered with `validation_overrides={"required_field": "block"}`
- **WHEN** `entity.create(type="estimate", id="e1", frontmatter={"title": "Q1"})` is called with the `client` required field missing
- **THEN** the call fails (write does not happen)
- **AND** the error reason is `required_field:client`

### Requirement: Parent composition is the canonical child structure

The system SHALL treat a parent type's `required_relations` and `allowed_relations` (each a `RelationSpec` with `name`, `type`, `cardinality`) as the single canonical declaration of which child types the parent contains and how many of each. An `EntityType` SHALL expose its composition as a mapping from child type to `(min, max, relation_name)` derived from these relation tuples, where cardinality tokens map as `"1"`→(1,1), `"0..1"`→(0,1), `"0..n"`→(0,unbounded), `"1..n"`→(1,unbounded). Composition is the shared source read by foldering, referential validation, auto-emit, and `intro`.

#### Scenario: Composition derived from parent relations

- **WHEN** the `project` type declares `required_relations=[{name:"timeline", type:"timeline", cardinality:"1"}]` and `allowed_relations=[{name:"adr", type:"adr", cardinality:"0..n"}]`
- **THEN** the schema's composition reports `timeline → (1, 1)` and `adr → (0, unbounded)`

### Requirement: Child allowed-parents are derived from composition

The system SHALL determine a child type's valid parents by inspecting every registered type whose composition includes that child, rather than from a child-side parent relation. A child type SHALL NOT be required to declare its own parent; where a bootstrap type previously declared a child-side parent relation solely to name its parent, that declaration is removed and the relationship is read from the parent's composition.

#### Scenario: adr's valid parents come from parent composition

- **GIVEN** `project` and `research` both include `adr` in their composition, and `adr` declares no child-side parent relation
- **WHEN** the system resolves the valid parents of `adr`
- **THEN** it returns `project` and `research`

### Requirement: Schema load checks file_pattern against cardinality and shape

The system SHALL, when a type schema is loaded or registered, verify that its `file_pattern` is consistent with the cardinality of the child under its parent's composition: a child with composition max greater than 1 MUST have a `file_pattern` containing a grouping segment for that child; a child with max equal to 1 MUST NOT introduce a per-type folder; a container type's `file_pattern` MUST end with `/README.md`. A mismatch on a newly registered or updated type MUST fail with `ValidationError`; a mismatch on a bootstrapped type is baselined and reported as a warning (ratchet).

#### Scenario: card-n child without grouping segment rejected on register

- **WHEN** `ontology.register` is called for a type whose parent composition gives it max greater than 1 but whose `file_pattern` has no grouping folder segment
- **THEN** the call fails with `ValidationError` reason `pattern_cardinality_mismatch`

#### Scenario: card-1 child stays flat

- **GIVEN** a child type with composition max equal to 1 and a flat `file_pattern` such as `{parent_path}/timeline.md`
- **WHEN** the schema is loaded
- **THEN** no `pattern_cardinality_mismatch` is raised

### Requirement: Fields support an optional value enum

The system SHALL allow a `FieldSpec` to declare an optional `enum` (a non-empty list of allowed values). The `enum` is round-tripped through the ontology store (YAML load/dump) alongside the existing field metadata, and compiles to a JSON Schema `enum` constraint enforced by the validation service. The form-metadata fields (`description`, `widget_hint`, `display_priority`) are unchanged and independent of `enum`.

#### Scenario: Enum round-trips through describe

- **GIVEN** a type registers a field `status` with `enum: ["active", "parked", "done"]`
- **WHEN** the type is persisted and reloaded, then `ontology.describe` is called
- **THEN** the field's `enum` is present and unchanged

#### Scenario: Field without enum is unconstrained by value

- **GIVEN** a field declared without an `enum`
- **WHEN** the type is registered and described
- **THEN** no `enum` constraint is present and any correctly-typed value is accepted

### Requirement: Type definitions are validated against the meta-schema on register and load

The system SHALL validate a type definition against the packaged meta-schema when it is registered (`ontology.register`/`ontology.update`) and when loaded from disk (`ontology_store.load`). A definition that fails the meta-schema (e.g. an unknown `type` token, a malformed `fields` entry, a non-array `enum`) MUST be reported as a malformed-schema error on the register/update path; on the load path a malformed vault-resident type is surfaced as a finding rather than silently accepted.

#### Scenario: Register rejects a malformed type

- **WHEN** `ontology.register` is called with a `fields` entry whose `type` is not an allowed token
- **THEN** the call fails with a malformed-schema error naming the offending field
- **AND** no config file is written

#### Scenario: Bootstrap types load clean

- **WHEN** a fresh instance loads its 10 bootstrap types
- **THEN** every type passes the meta-schema and registers normally

### Requirement: Shape is a declared type property

The system SHALL allow an `EntityType` to declare a `shape` of either `leaf` (a flat file that owns no folder and holds no children) or `container` (a per-node folder holding a `README.md` plus any children). `shape` is round-tripped through the ontology store (YAML load/dump) alongside the existing type metadata. When `shape` is absent from a loaded type (legacy ontologies predating this property), the system SHALL infer an effective shape from the `file_pattern`: `container` when one of the node's own identity placeholders (`{id}` or `{slug}`) appears in a directory (non-final) segment of the pattern (the node owns a folder), otherwise `leaf`. `{parent_path}` is the parent's path and never makes a container. When `shape` is declared, it MUST equal the shape implied by the `file_pattern`; a declared-vs-pattern disagreement is reported by `validate_vault` as a `schema_shape_mismatch` finding (warn-class), because the effective behavior still follows the pattern.

#### Scenario: Declared shape round-trips through the ontology store

- **GIVEN** a type registers with `file_pattern="Areas/{id}-{slug}/README.md"` and `shape: container`
- **WHEN** the type is persisted and reloaded, then `ontology.describe` is called
- **THEN** the type reports `shape: container` unchanged

#### Scenario: Absent shape is inferred from the file pattern

- **GIVEN** a legacy type loaded with `file_pattern="{parent_path}/decisions/{n:04}-{slug}.md"` and no declared `shape`
- **WHEN** the effective shape is resolved
- **THEN** it is `leaf` because no directory segment carries the node's own `{id}`/`{slug}` (it owns no folder)

#### Scenario: Parent-nested singleton infers leaf

- **GIVEN** a legacy type loaded with `file_pattern="{parent_path}/timeline.md"` and no declared `shape`
- **WHEN** the effective shape is resolved
- **THEN** it is `leaf` because `{parent_path}` is the parent's path, not this node's identity, so the node owns no folder

#### Scenario: Declared shape disagreeing with the pattern is reported

- **GIVEN** a type declares `shape: leaf` but `file_pattern="Areas/{id}-{slug}/README.md"` (a container pattern)
- **WHEN** `validate_vault` runs
- **THEN** a `schema_shape_mismatch` finding is reported for that type (warn-class)

### Requirement: Every type declares a when_to_use trigger

An `EntityType` SHALL carry a required `when_to_use` string — a one-line trigger describing when an agent should reach for this type. The packaged meta-schema SHALL enforce its presence: a type definition missing (or with an empty) `when_to_use` fails on the register/update path and is surfaced as a finding on the load path, exactly like any other required meta-schema constraint. `when_to_use` has no validation or storage effect on entity instances; its sole consumer is the discovery `intro` verb, which surfaces it as the type menu.

#### Scenario: A type without when_to_use is rejected on register

- **WHEN** `ontology.register` is called with a type definition that omits `when_to_use`
- **THEN** the call fails with a malformed-schema error naming the missing `when_to_use`
- **AND** no config file is written

#### Scenario: when_to_use round-trips through ontology YAML

- **WHEN** a type declaring `when_to_use` is persisted and reloaded
- **THEN** the reloaded `EntityType` carries the same `when_to_use` string

### Requirement: A type may declare an optional projection

The system SHALL allow an `EntityType` to declare an optional `projection`, indicating that entities of that type derive their body from a raw source attachment via projection (attachment-projection). The declaration SHALL round-trip through the ontology YAML (load and dump) exactly as other optional type properties do, and the meta-schema SHALL accept a well-formed `projection` block and reject a malformed one. The declaration names the attachment role that feeds the body (default `source`); it does not name a converter (the converter is chosen by attachment format). A type without a `projection` declaration is valid and non-projecting.

#### Scenario: A projection declaration round-trips and validates

- **GIVEN** a type definition carrying a `projection` block
- **WHEN** it is dumped to YAML and re-loaded
- **THEN** the loaded `EntityType` carries the same projection declaration
- **AND** the meta-schema accepts the definition

#### Scenario: A malformed projection is rejected by the meta-schema

- **WHEN** a type definition carries a `projection` that is not a well-formed object
- **THEN** meta-schema validation fails

### Requirement: Type-definition writes are crash-safe

The ontology store SHALL persist each type-definition `.yml` atomically — by writing to a temporary
file in the same directory, flushing and fsync-ing it, and then atomically replacing the target —
so that a crash or a concurrent reader never observes a partially-written or truncated definition.

#### Scenario: an interrupted write leaves the previous definition intact

- **WHEN** a type definition already exists on disk and a subsequent persist is interrupted before
  the replace step (the render raises mid-write)
- **THEN** the existing `.yml` on disk is unchanged and still parses

#### Scenario: a completed write replaces the file atomically

- **WHEN** a type definition is persisted
- **THEN** the target `.yml` reflects the full new content (never a partial file)

### Requirement: Fields may declare nested object sub-fields

The system SHALL allow a `FieldSpec` of type `object` or `list[object]` to declare a nested `fields` list — a tuple of child `FieldSpec`s describing the object's sub-fields (each with its own `name`/`type`/`required`/`enum`, recursively). The nested `fields` round-trip through the ontology store (YAML load/dump) alongside existing field metadata and are returned by `ontology.describe`. A flat field (any non-object type) has no `fields` and is unchanged.

#### Scenario: Nested fields round-trip through describe

- **GIVEN** a type registers a field `statements: list[object]` with child fields `content: string (required)`, `link: string`, `evidence: list[string]`
- **WHEN** the type is persisted and reloaded, then `ontology.describe` is called
- **THEN** the `statements` field reports `type = list[object]` and its nested `fields` are present and unchanged

#### Scenario: Flat field carries no nested fields

- **GIVEN** a type registers a flat field `title: string`
- **WHEN** the type is described
- **THEN** the `title` field has no nested `fields`

### Requirement: Kinds opt into the canonical statements field

The system SHALL define a single canonical `statements` field — `type: list[object]` with sub-fields `content` (`string`, required), `link` (`string`, optional), `evidence` (`list[string]`, optional), `attributed_to` (`string`, optional) — in code, once. `attributed_to` is a link to the person/company/call entity that said or produced the claim (attribution), distinct from `evidence` (documents/artifacts that corroborate the claim, feeding the strength/basis ladder). An `EntityType` MAY set `supports_statements: true`; when it does, the canonical `statements` field is injected into the kind's fields at load and register time (so it validates and is `describe`d like any field), UNLESS the kind already declares its own `statements` field (then the declared one wins, no double injection). A kind without the flag is unchanged and has no `statements` field. The injected field is optional, so an entity that sets no `statements` raises no finding; `attributed_to` is likewise optional within each statement entry.

#### Scenario: Opted-in kind gains a validatable statements field

- **GIVEN** a kind `company` with `supports_statements: true`
- **WHEN** its schema is loaded and `describe`d
- **THEN** it has a `statements` field of type `list[object]` whose sub-field `content` is required
- **AND** an entity setting `statements: [{content: "Robin's employer", link: "[[Robin]]"}]` validates clean
- **AND** an entity setting `statements: [{link: "[[x]]"}]` (no `content`) emits a `type_coerce` finding

#### Scenario: Kind without the flag has no statements field

- **GIVEN** a kind `note` without `supports_statements`
- **WHEN** its schema is loaded
- **THEN** it has no `statements` field and an entity without statements validates clean

#### Scenario: A statement records attribution separately from evidence

- **GIVEN** a kind with `supports_statements: true`
- **WHEN** an entity sets `statements: [{content: "FastMCP 3.x ships typed errors", attributed_to: "[[person/12|Alex]]", evidence: ["[[artifact/7|call-transcript]]"]}]`
- **THEN** it validates clean
- **AND** `attributed_to` and `evidence` are both present on the same statement entry without conflict, one denoting who said it and the other what corroborates it

### Requirement: The statements convention round-trips as a flag, not a block

The system SHALL persist `supports_statements: true` to a kind's yml and SHALL NOT re-serialize the injected `statements` field into that yml — the canonical nested shape lives only in code. Reloading the persisted yml re-injects the same field. The meta-schema accepts `supports_statements` as a boolean.

#### Scenario: Dump writes the flag and omits the injected block

- **GIVEN** a loaded kind with `supports_statements: true` (statements field injected)
- **WHEN** the kind is persisted to yml
- **THEN** the yml contains `supports_statements: true`
- **AND** the yml contains no nested `statements` field definition

#### Scenario: Round-trip preserves the effective field

- **GIVEN** a kind persisted with `supports_statements: true`
- **WHEN** it is reloaded
- **THEN** the in-memory kind again has the injected `statements` field with `content` required

#### Scenario: Meta-schema accepts the flag

- **WHEN** a type definition declares `supports_statements: true`
- **THEN** meta-schema validation passes
- **AND** a non-boolean `supports_statements` is rejected

### Requirement: A type declares what its body is for

An `EntityType` SHALL carry a `body` policy declaring the role of the markdown body for entities of that type: `optional` (default — a body may exist and nothing is asserted about it), `expected` (the body carries the type's content), or `none` (the type is fully described by its frontmatter, and a body is an authoring mistake).

The policy SHALL be a property of the type beside `projection`, never an entry in `fields`: a `FieldSpec` names a frontmatter key, and a `body` key would be a second spelling of the file's own text.

A fourth mode, `derived`, SHALL NOT be declarable. A type carrying a `projection` has a machine-written body by definition, so its effective policy SHALL be resolved as `derived` from the presence of `projection` rather than declared a second time. Declaring `body` on a type that also declares `projection` SHALL be a schema-load error, so the two can never disagree.

Omitting `body` SHALL leave the type at `optional`, so every ontology written before this policy existed remains valid and asserts nothing new.

#### Scenario: An undeclared type is optional

- **GIVEN** an ontology type with no `body` key and no `projection`
- **WHEN** its schema is loaded
- **THEN** its effective body policy is `optional`

#### Scenario: A projected type is derived

- **GIVEN** a type declaring `projection` with no `body` key
- **WHEN** its schema is loaded
- **THEN** its effective body policy is `derived`

#### Scenario: Declaring both is refused

- **GIVEN** a type declaring both `projection` and `body: expected`
- **WHEN** its schema is loaded
- **THEN** a schema error names the type and says the projection already determines its body
