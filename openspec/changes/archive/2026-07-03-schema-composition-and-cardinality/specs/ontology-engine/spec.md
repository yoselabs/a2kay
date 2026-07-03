## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: on_create_emit auto-creates companion entities

The system SHALL, when creating an entity whose parent composition includes a required (min at least 1) card-1 child kind that ships a template, also create that companion entity from the companion kind's template — this auto-emit is **derived from composition**, not separately declared. An explicit `on_create_emit` list remains valid as an override: entries listed there are honored, and derivation only fills required card-1 companions not already listed (never double-emitting). The emit operation is depth-capped at 1 for v0.1 — companions of companions are NOT auto-created transitively.

#### Scenario: Creating Project auto-creates Timeline from composition

- **GIVEN** `project` composition includes a required card-1 `timeline` child, and `project` no longer declares `on_create_emit`
- **WHEN** `entity.create(kind="project", id="137", slug="example")` is called
- **THEN** `Projects/137-example/README.md` is created
- **AND** `Projects/137-example/timeline.md` is created from the timeline template
- **AND** the audit log records both creations

#### Scenario: Explicit on_create_emit is honored without double-emit

- **GIVEN** a kind that declares an explicit `on_create_emit=["timeline"]` and whose composition also includes required card-1 `timeline`
- **WHEN** an instance is created
- **THEN** exactly one `timeline` companion is created (no duplicate)

#### Scenario: No transitive emit cascade

- **GIVEN** an auto-emitted `timeline` whose own composition includes a required card-1 companion
- **WHEN** a `project` is created (which emits a `timeline`)
- **THEN** the auto-created `timeline` does NOT trigger creation of its companion

<!-- The `cardinality_per_instance_per_parent` field removal is intentionally NOT
     a REMOVED delta in this capability: it was never a named ontology-engine
     requirement — it existed only as a scenario under bootstrap-ontology's
     "Timeline, RawSignal, Artifact, ScopingDoc patterns" requirement, which this
     change's bootstrap-ontology delta MODIFIES (dropping the field, re-sourcing
     the per-parent count from composition). The positive enforcement is captured
     by validation-service's "Child creation is permitted by parent composition"
     (second card-1 child → cardinality_per_parent_exceeded). Migration for any
     hand-authored YAML is documented in proposal.md as BREAKING. -->

## MODIFIED Requirements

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
