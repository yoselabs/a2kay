## ADDED Requirements

### Requirement: A kind carries writing guidance and starting values, not a template

A kind SHALL NOT have a template. What a template carried moves into the kind file:

- writing advice — how an entity of this kind is usually written (a decision's Y-statement,
  a project's sections) — in an optional `guidance` text, returned by `ontology.describe`
  and never written into an entity;
- a starting value in the field's `default`, which the graph records when the entity omits
  the field.

A new entity's file holds what the caller wrote plus what the server writes, nothing else.
A `template` key in a kind definition is a meta-schema finding (`template:replaced`) and is
ignored.

#### Scenario: Describe returns the guidance

- **GIVEN** the kernel `decision` kind carries `guidance` describing the Y-statement
- **WHEN** `ontology.describe("decision")` is called
- **THEN** the result's `guidance` contains the Y-statement advice

#### Scenario: A created entity holds only what was written

- **WHEN** `entity.create(type="decision", parent="project/7", frontmatter={"title": "Use DuckDB"})` is called with no body
- **THEN** the file's frontmatter holds `title` and the keys the server writes, and its body is empty
- **AND** a graph query for decisions with `status: Proposed` finds it, from the field's default

#### Scenario: A template key is reported and ignored

- **GIVEN** a kind file with `template: project.md`
- **WHEN** the ontology loads
- **THEN** a load finding names `template:replaced`, and the kind loads without it

## MODIFIED Requirements

### Requirement: Register entity type with full schema

The system SHALL allow registering an entity type via `ontology.register(...)` with a schema containing: `type` (kebab-case identifier), `file_pattern` (path template with `{id}`, `{slug}`, `{parent}` placeholders), `fields` (a relation to an entity that is not a child is a link field), `children` (child kind → cardinality token), `on_create_emit`, `validation_overrides`, and `cardinality_per_instance` (default: unbounded). The schema SHALL NOT include `cardinality_per_instance_per_parent`; per-parent child counts are expressed by the parent's composition (a `children:` entry with cardinality `"1"`) and enforced by the child-create referential check. `ontology.register` SHALL refuse a schema declaring the old keys `required_relations` or `allowed_relations`.

#### Scenario: Successful type registration

- **WHEN** `ontology.register(type="project", file_pattern="Projects/{id}-{slug}/README.md", children={timeline: "1"})` is called
- **THEN** the ontology config persists to `.a2kay/ontology/project.yml` at the vault root (portable; per the vault-layout capability)
- **AND** `ontology.list()` returns `project` among registered types

#### Scenario: Reject type without template

- **WHEN** `ontology.register(type="foo", file_pattern="Foo/{id}.md")` is called without a `template` field
- **THEN** the type registers; a kind has no template (kinds-without-templates)

#### Scenario: A template key is a finding

- **WHEN** `ontology.register(...)` is called with a definition carrying `template`
- **THEN** the meta-schema reports `template:replaced` — writing advice goes in `guidance`, starting values in a field's `default`

### Requirement: Describe is schema-derived

The system SHALL provide `ontology.describe(type)` returning a description derived from the registered schema. The description MUST include: `type`, `file_pattern`, `fields`, `children` (child kind → cardinality token, in place of the old `required_relations`/`allowed_relations` lists), `guidance`, `cardinality_per_instance`, `on_create_emit`, `validation_overrides`. No separate human-authored description field is stored.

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

### Requirement: on_create_emit auto-creates companion entities

The system SHALL, when creating an entity whose schema declares `on_create_emit`, also create each listed companion entity, and every child kind its composition requires exactly once (`"1"`), with no fields beyond what the server writes. The emit operation is depth-capped at 1 for v0.1 — companions of companions are NOT auto-created transitively.

#### Scenario: Creating Project auto-creates Timeline

- **GIVEN** `project` type declares `on_create_emit=["timeline"]`
- **AND** `timeline` type is registered with `file_pattern="Projects/{parent}/timeline.md"`
- **WHEN** `entity.create(type="project", id="137", slug="example")` is called
- **THEN** `Projects/137-example/README.md` is created
- **AND** `Projects/137-example/timeline.md` is created
- **AND** the audit log records both creations

#### Scenario: No transitive emit cascade

- **GIVEN** `timeline` type itself declares `on_create_emit=["timeline_initial_entry"]`
- **WHEN** a `project` is created (which emits a `timeline`)
- **THEN** the auto-created `timeline` does NOT trigger creation of `timeline_initial_entry`
