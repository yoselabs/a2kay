# ontology-engine Specification

## Purpose
TBD - created by archiving change a2kay-foundation. Update Purpose after archive.
## Requirements
### Requirement: Register entity kind with full schema

The system SHALL allow registering an entity kind via `ontology.register(...)` with a schema containing: `kind` (kebab-case identifier), `file_pattern` (path template with `{id}`, `{slug}`, `{parent}` placeholders), `template` (path to a .md skeleton file), `required_relations`, `allowed_relations`, `on_create_emit`, `validation_overrides`, and `cardinality_per_instance` (default: unbounded).

#### Scenario: Successful kind registration

- **WHEN** `ontology.register(kind="project", file_pattern="Projects/{id}-{slug}/README.md", template="templates/project.md", required_relations=[{name:"timeline", kind:"timeline", cardinality:1}], on_create_emit=["timeline"])` is called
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

