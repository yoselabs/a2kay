## MODIFIED Requirements

### Requirement: Register entity type with full schema

The system SHALL allow registering an entity type via `ontology.register(...)` with a schema containing: `type` (kebab-case identifier), `file_pattern` (path template with `{id}`, `{slug}`, `{parent}` placeholders), `template` (path to a .md skeleton file), `fields` (a relation to an entity that is not a child is a link field), `children` (child kind → cardinality token), `on_create_emit`, `validation_overrides`, and `cardinality_per_instance` (default: unbounded). The schema SHALL NOT include `cardinality_per_instance_per_parent`; per-parent child counts are expressed by the parent's composition (a `children:` entry with cardinality `"1"`) and enforced by the child-create referential check. `ontology.register` SHALL refuse a schema declaring the old keys `required_relations` or `allowed_relations`.

#### Scenario: Successful type registration

- **WHEN** `ontology.register(type="project", file_pattern="Projects/{id}-{slug}/README.md", template="templates/project.md", children={timeline: "1"})` is called
- **THEN** the ontology config persists to `.a2kay/ontology/project.yml` at the vault root (portable; per the vault-layout capability)
- **AND** `ontology.list()` returns `project` among registered types

#### Scenario: Reject type without template

- **WHEN** `ontology.register(type="foo", file_pattern="Foo/{id}.md")` is called without a `template` field
- **THEN** the call fails with `ValidationError` reason `template_required`
- **AND** no config file is written

### Requirement: Update existing type preserving instance compatibility

The system SHALL allow updating a registered type via `ontology.update(type, ...)`. Updates produce warn-class entries via the ValidationService for any existing entities of that type which no longer satisfy the new schema (schema drift). Existing entities are NOT rewritten or invalidated.

#### Scenario: Schema drift surfaces as warning

- **WHEN** a `project` type has 5 existing entities and `ontology.update("project", ...)` adds a new required link field `owner: link[person]`
- **THEN** `graph.validate_vault()` reports 5 warnings (one per project lacking the new `owner` link)
- **AND** all 5 existing project entities remain readable and editable

### Requirement: Describe is schema-derived

The system SHALL provide `ontology.describe(type)` returning a description derived from the registered schema. The description MUST include: `type`, `file_pattern`, `fields`, `children` (child kind → cardinality token, in place of the old `required_relations`/`allowed_relations` lists), `template_path`, `cardinality_per_instance`, `on_create_emit`, `validation_overrides`. No separate human-authored description field is stored.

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

### Requirement: Parent composition is the canonical child structure

The system SHALL treat a parent type's `children` mapping (child kind → cardinality token) as the
single canonical declaration of which child kinds the parent contains and how many of each. A
child is stored as a file in the parent's folder. An `EntityType` SHALL expose its composition as
a mapping from child kind to `(min, max)`, where cardinality tokens map as `"1"`→(1,1),
`"0..1"`→(0,1), `"0..n"`→(0,unbounded), `"1..n"`→(1,unbounded). Composition is the shared source
read by foldering, referential validation, auto-emit, and `intro`. A relation to an entity that is
not a child is a link field.

#### Scenario: Composition derived from parent relations

- **WHEN** the `project` type declares `children: {timeline: "1", decision: "0..n"}`
- **THEN** the schema's composition reports `timeline → (1, 1)` and `decision → (0, unbounded)`

### Requirement: Fields declare links

A field MAY declare `type: link[<kinds>]` or `list[link[<kinds>]]`, where `<kinds>` is `any`, one
kind, or several kinds joined by `|` (`link[company|person]`). Each value of such a field SHALL be
a link from the entity to the named entity. `<kinds>` restricts which kinds the target may be;
`any` accepts every kind. The field name is the link's name.

#### Scenario: A link field is described with its target

- **GIVEN** a kind `person` with a field `employer` of type `list[link[company]]`
- **WHEN** the kind is described
- **THEN** the `employer` field reports type `list[link[company]]`

#### Scenario: A union link accepts each named kind and no other

- **GIVEN** a kind `project` with a field `origin` of type `link[company|person]`
- **WHEN** `origin` links a company, then a person, then a decision
- **THEN** the company and the person are accepted
- **AND** the decision is a `link_target` finding

### Requirement: The old claim keys are reported

A type definition declaring `supports_statements` or `default_strength` SHALL receive a
meta-schema finding naming the replacement: a `statements: list[statement]` field, or a field
`default`. A type definition declaring `required_relations` or `allowed_relations` SHALL receive a
finding naming `children:` for a child kind and a link field for any other target.

#### Scenario: supports_statements is reported

- **WHEN** a type definition declares `supports_statements: true`
- **THEN** the meta-schema finding names `statements: list[statement]`

#### Scenario: required_relations is reported

- **WHEN** a type definition declares `required_relations`
- **THEN** the meta-schema finding names `children:`

## ADDED Requirements

### Requirement: Every kind inherits the base kind's fields

The system SHALL ship a core `base` definition whose fields every registered kind inherits. It
SHALL declare the fields the engine reads on every entity — `title` (string), `aliases`
(`list[string]`) and `legal_name` (string) — and `extra` of type `object`, in which any key may be
stored. A kind MAY declare a field of the same name to override an inherited one. Inherited fields
SHALL NOT be written into a kind's file. `base` is not a kind: no entity has type `base`, and it
does not appear in `intro`. Nothing inside `extra` becomes an edge.

#### Scenario: A kind has extra without declaring it

- **GIVEN** a kind `project` whose definition does not mention `extra`
- **WHEN** a project is written with `extra: {k_source: "Projects/114-Planet Express/README.md"}`
- **THEN** it validates without an `undeclared_field` finding
