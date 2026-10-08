# ontology-engine Specification

## Purpose
The type system itself: registering and updating types with full schemas, describing them from the schema rather than from hand-written docs, and enforcing what a type declares — cardinality, file pattern, parent composition, field enums, nested object sub-fields, and the `statements` opt-in. Type definitions are validated against a meta-schema on both register and load, updates preserve instance compatibility, and writes are crash-safe. `on_create_emit` auto-creates companion entities, and every type declares a `when_to_use` trigger so an agent can choose between types without asking.

## Requirements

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

### Requirement: Update existing type preserving instance compatibility

The system SHALL allow updating a registered type via `ontology.update(type, ...)`. Updates produce warn-class entries via the ValidationService for any existing entities of that type which no longer satisfy the new schema (schema drift). Existing entities are NOT rewritten or invalidated.

#### Scenario: Schema drift surfaces as warning

- **WHEN** a `project` type has 5 existing entities and `ontology.update("project", ...)` adds a new required link field `owner: link[person]`
- **THEN** `graph.validate_vault()` reports 5 warnings (one per project lacking the new `owner` link)
- **AND** all 5 existing project entities remain readable and editable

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

### Requirement: Validation overrides scoped per type

The system SHALL accept `validation_overrides` per type mapping check names (`required_field`, `required_relation`, `broken_ref`, `type_coerce`, `schema_drift`) to severities (`warn` | `block`). Unspecified checks default to `warn`. Vault-wide validation policy is NOT supported.

#### Scenario: Estimate type blocks on required field

- **GIVEN** `estimate` type registered with `validation_overrides={"required_field": "block"}`
- **WHEN** `entity.create(type="estimate", id="e1", frontmatter={"title": "Q1"})` is called with the `client` required field missing
- **THEN** the call fails (write does not happen)
- **AND** the error reason is `required_field:client`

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

### Requirement: A position placeholder needs a parent

The meta-schema SHALL refuse a type whose `file_pattern` contains `{n}` but not
`{parent_path}`, with reason `ordinal_without_parent`. A position is counted inside a
parent's folder; a pattern with no parent has nothing to count within.

#### Scenario: A top-level numbered pattern is refused

- **GIVEN** a type definition with `file_pattern="Decisions/{n:04}-{slug}.md"`
- **WHEN** it is registered
- **THEN** registration fails with reason `ordinal_without_parent`

### Requirement: Core kinds are always registered

A kind the engine itself depends on SHALL be a core kind: its definition SHALL ship with
the package and SHALL be registered on every vault, whatever pack was installed. A vault MAY
override a core kind's definition, and the vault's definition SHALL win. `delete_type` SHALL
refuse a core kind with reason `core_kind`. `profile` and `ask` SHALL be the core kinds.

#### Scenario: A vault installed with no pack still has a profile kind

- **GIVEN** a vault initialized with `pack="none"`
- **WHEN** its ontology is loaded
- **THEN** `profile` and `ask` are registered

#### Scenario: A core kind cannot be deleted

- **GIVEN** any vault
- **WHEN** `ontology.delete_type(type="profile")` is called
- **THEN** it fails with reason `core_kind` and `profile` stays registered

#### Scenario: A vault override wins

- **GIVEN** a vault whose ontology defines `profile` at `Identity/me.md`
- **WHEN** the ontology is loaded
- **THEN** the kernel's location is `Identity/me.md`

### Requirement: Fields declare links

A field MAY declare `type: link[<kinds>]`, `set[link[<kinds>]]` or `list[link[<kinds>]]`, where
`<kinds>` is `any`, one kind, or several kinds joined by `|` (`link[company|person]`). Each value of
such a field SHALL be a link from the entity to the named entity. `<kinds>` restricts which kinds
the target may be; `any` accepts every kind. The field name is the link's name.

A `set[...]` field (`set[string]`, `set[link[<kinds>]]`, `set[<inline kind>]`) holds members with
no order and no duplicates; `update` changes it by `add` and `remove`, never by `fields`. A
`list[...]` field holds values in order and is replaced whole. `set[object]` is not a type: an
object member has no identity to match on.

#### Scenario: A link field is described with its target

- **GIVEN** a kind `person` with a field `employer` of type `set[link[company]]`
- **WHEN** the kind is described
- **THEN** the `employer` field reports type `set[link[company]]`

#### Scenario: A set type is described as declared

- **GIVEN** a kind `claim` with a field `evidence` of type `set[link[signal]]`
- **WHEN** the kind is described
- **THEN** the `evidence` field reports type `set[link[signal]]` and `list: true`

#### Scenario: A set of objects is not a type

- **WHEN** a kind declares a field of type `set[object]`
- **THEN** the kind is refused as malformed

#### Scenario: A union link accepts each named kind and no other

- **GIVEN** a kind `project` with a field `origin` of type `link[company|person]`
- **WHEN** `origin` links a company, then a person, then a decision
- **THEN** the company and the person are accepted
- **AND** the decision is a `link_target` finding

### Requirement: Inline kinds are stored inside their owner

A kind MAY declare `storage: inline` and `key: <field>`. An inline kind SHALL have no
`file_pattern`, SHALL NOT be creatable as an entity, and SHALL NOT appear among the vault's file
kinds. A field of another kind MAY declare `type: list[<inline kind>]` or `set[<inline kind>]`;
each item of that field is an instance of the inline kind. In a set, items are matched by their
`id`, else by the inline kind's key. When the ontology loads, the owning field SHALL carry the
inline kind's fields, so it validates and is described like a nested field. The owning kind's
file SHALL keep only the type as declared.

#### Scenario: An owning field validates against the inline kind

- **GIVEN** the inline kind `statement` with required field `content`, and a kind `person` with
  field `statements: list[statement]`
- **WHEN** a person sets `statements: [{link: "[[acme]]"}]`
- **THEN** a `type_coerce` finding names the missing `content`

#### Scenario: The expansion is not written back

- **GIVEN** a loaded kind with `statements: list[statement]`
- **WHEN** the kind is persisted
- **THEN** its file declares `statements` with `type: list[statement]` and no nested fields

#### Scenario: An inline kind cannot be created

- **WHEN** an agent creates an entity of type `statement`
- **THEN** the create is refused as an unknown type

### Requirement: Enums may be ordered

A field MAY declare `type: enum[a < b < c]`. Its values SHALL be exactly the listed ones, and the
listed order (weakest first) SHALL be shown when the kind is described.

#### Scenario: An ordered enum accepts its members only

- **GIVEN** a field `strength: enum[asserted < corroborated < documented]`
- **WHEN** an entity sets `strength: strong`
- **THEN** a `type_coerce` finding is reported

### Requirement: Fields may declare a default

A field MAY declare `default: <value>`. The default SHALL be what the graph records for an entity
that leaves the field out. It SHALL NOT be written into the entity's file.

#### Scenario: A default is not authored

- **GIVEN** `artifact.strength` with `default: documented`
- **WHEN** an artifact is created without `strength`
- **THEN** its file has no `strength` key

### Requirement: The old claim keys are reported

A type definition declaring `supports_statements` or `default_strength` SHALL receive a
meta-schema finding naming the replacement: a `statements: list[statement]` field, or a field
`default`. A type definition declaring `required_relations` or `allowed_relations` SHALL receive a
finding naming `children:` for a child kind and a link field for any other target, and those keys
SHALL NOT be read: they give the kind no composition and no links.

#### Scenario: supports_statements is reported

- **WHEN** a type definition declares `supports_statements: true`
- **THEN** the meta-schema finding names `statements: list[statement]`

#### Scenario: required_relations is reported

- **WHEN** a type definition declares `required_relations`
- **THEN** the meta-schema finding names `children:`
- **AND** the loaded kind has no composition from it

### Requirement: A hand-edited kind applies without restart

While `serve` runs, a change to a kind definition file in the vault's ontology directory
SHALL reload the ontology and re-index the vault. A reader SHALL see either the ontology
before the reload or after it, never a partly loaded one.

#### Scenario: A field added by hand is live

- **GIVEN** `serve` running over a vault with kind `note`
- **WHEN** a field `mood` is added to `note.yml` by hand
- **THEN** within the watcher's debounce `note` has a `mood` field for every reader

### Requirement: Every kind inherits the base kind's fields

The system SHALL ship a core `base` definition whose fields every registered kind inherits. It
SHALL declare the fields the engine reads on every entity — `title` (string), `aliases`
(`set[string]`) and `legal_name` (string) — `extra` of type `object`, in which any key may be
stored, and three link fields, each `set[link[any]]` and optional: `about` (what the entity is
about or serves), `related` (see also, no direction claimed) and `derived_from` (where it came
from: made from, or said in). A kind MAY declare a field of the same name to override an
inherited one. Inherited fields SHALL NOT be written into a kind's file. `base` is not a kind: no
entity has type `base`, and it does not appear in `intro`. Nothing inside `extra` becomes an
edge. An inherited link field SHALL be an edge whose `edge_type` is the field name, exactly as a
declared one.

#### Scenario: A kind has extra without declaring it

- **GIVEN** a kind `project` whose definition does not mention `extra`
- **WHEN** a project is written with `extra: {k_source: "Projects/114-Planet Express/README.md"}`
- **THEN** it validates without an `undeclared_field` finding

#### Scenario: A base link field is an edge on a kind that does not declare it

- **GIVEN** a kind `person` whose definition does not mention `related`
- **WHEN** a person is written with `related: ["[[project/7]]"]`
- **THEN** `project/7`'s backlinks list the person with `edge_type` `related`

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

### Requirement: A kind may be placed at the root or under a parent

A kind MAY declare both a root file pattern and a nested file pattern. A create with a parent SHALL use the nested pattern; a create without one SHALL use the root pattern. A kind that declares only a nested pattern SHALL keep refusing a create without a parent (`parent_required`).

#### Scenario: Journal at the root
- **GIVEN** `journal` declares `Journals/{yyyy}/{mm}/{date}.md` and `{parent_path}/journal/{yyyy}/{mm}/{date}.md`
- **WHEN** a journal for 2026-10-02 is created with no parent
- **THEN** its file is `Journals/2026/10/2026-10-02.md`

#### Scenario: Journal under a project
- **WHEN** the same journal is created with parent `project/7`
- **THEN** its file is under `Projects/007-<slug>/journal/2026/10/`

### Requirement: Status values outside a kind's enum are refused

A write that sets a field to a value outside that field's declared `enum` SHALL be refused with reason `invalid_status` when the field is `status`, and `invalid_value` otherwise. The finding SHALL name the value and the values the field accepts.

#### Scenario: New write with a stray status
- **WHEN** a claim is created with `status: validated`
- **THEN** the write is refused with reason `invalid_status`

#### Scenario: A field other than status
- **WHEN** an artifact is created with `strength: authoritative`
- **THEN** the write is refused with reason `invalid_value` naming the accepted strengths

### Requirement: A kind may require a field when another field has a value

A kind MAY declare conditions: when one or more fields hold given values, it requires fields (`require`), at least one of several fields (`require_one_of`), a body section (`require_section`), or forbids values (`disallow`). A field counts only when it has content. A violation SHALL be refused with reason `required_field`, `missing_section`, or `invalid_status` / `invalid_value`, naming the condition that fired. `ontology.describe` SHALL list a kind's conditions.

#### Scenario: Refuted needs counter-evidence
- **GIVEN** `claim` declares "when status is refuted, counter_evidence is required"
- **WHEN** a claim is set to `status: refuted` without `counter_evidence`
- **THEN** the write is refused with reason `required_field`

### Requirement: A kind may declare unique fields

A kind MAY declare `unique:` fields. A create or save that gives such a field a value another entity of the same kind already holds SHALL be refused with reason `duplicate_value`, naming the field and the existing entity. Both entity stores SHALL answer the same way.

#### Scenario: Same URL twice
- **GIVEN** `source` declares `unique: [url]` and a source with `url: https://example.com/a`
- **WHEN** another source is created with that `url`
- **THEN** the write is refused with reason `duplicate_value` naming the first source

### Requirement: A kind may declare its domain time

A kind MAY declare `time:`, a field name or an ordered list of field names, naming the
`datetime` field(s) that say when an entity of that kind happened. Each name SHALL be a field
the kind declares with type `datetime`; any other SHALL fail the meta-schema with the reason.
`when` SHALL be reserved: a kind SHALL NOT declare a field named `when`, because `when` is
every kind's domain time in a query. The bundled call, capture, decision, journal, signal,
register_item and source kinds SHALL declare `time:`.

#### Scenario: time names a datetime field

- **GIVEN** a kind whose `time:` is `arrived_at` and whose `arrived_at` is a `datetime`
- **WHEN** it is validated
- **THEN** it is accepted

#### Scenario: time naming a non-datetime or undeclared field is refused

- **WHEN** a kind's `time:` names a `string` field, or a field it does not declare
- **THEN** validation fails naming the field

#### Scenario: a field named when is refused

- **WHEN** a kind declares a field named `when`
- **THEN** validation fails saying `when` is reserved and to list the field under `time:`

### Requirement: A kind may declare the fields that summarize it

A kind MAY declare `summary:`, a list of at most four of its field names, each a top-level
scalar field or a single-link field. Any other entry — a list, an object, an inline kind, an
undeclared name, or a fifth entry — SHALL fail the meta-schema naming the entry. `summary`
SHALL be read by the graph query to build a row's `summary` (graph-index) and shown by
`intro(kind=…)`. The bundled project, research, call, decision, signal and capture kinds SHALL
declare one, its domain-time field first where the kind has `time:`.

#### Scenario: a summary of scalar and link fields is accepted

- **GIVEN** a kind whose `summary` is `[status, horizon, part_of]`, where `part_of` is a `link[project]`
- **WHEN** it is validated
- **THEN** it is accepted

#### Scenario: a list field in a summary is refused

- **WHEN** a kind's `summary` names a `list[link[person]]` field
- **THEN** validation fails naming the field

### Requirement: An enum may group its values into lifecycle classes

An enum field MAY declare `classes:`, a mapping from a class name to a list of its values.
Each value SHALL belong to at most one class, and each listed value SHALL be one of the field's
enum values; anything else SHALL fail the meta-schema naming the value. Class names are free;
`live`, `open` and `done` are the conventional ones, and `intro`'s `map` counts the class named
`live`. A query `where` value `@<class>` on the field SHALL match the class's values
(graph-index). The bundled kinds with a status enum SHALL declare classes.

#### Scenario: classes over enum values are accepted

- **GIVEN** `capture.status` with enum `[new, parked, triaged, absorbed, dropped]` and `classes: {open: [new, parked], done: [triaged, absorbed, dropped]}`
- **WHEN** it is validated
- **THEN** it is accepted

#### Scenario: a value outside the enum or in two classes is refused

- **WHEN** a class lists `archived`, which is not in the enum, or `new` appears in both `open` and `done`
- **THEN** validation fails naming the value

### Requirement: A kind's description drops no part of a field

The operator's `a2kay ontology describe <kind>` SHALL describe each field with the same
definition `intro(kind=…)` returns (discovery-handshake), so neither drops a declared
`one_of`, lifecycle `classes`, an inline kind's nested fields or where an inherited field
comes from, and SHALL carry the kind's `time`, `summary` and `unique`.

#### Scenario: describe keeps one_of and the nested fields

- **WHEN** `ontology.describe("person")` is called on the kernel pack
- **THEN** its `employment` field carries the inline kind's `fields`
- **AND** `ontology.describe("ask")`'s `answer` field carries `one_of` `options`

### Requirement: A file kind declares its shape

Every file-stored `EntityType` SHALL declare a `shape` of either `leaf` (a flat file that owns no folder and holds no children) or `container` (a per-node folder holding a `README.md` plus any children). `shape` is round-tripped through the ontology store (YAML load/dump) alongside the existing type metadata. An ontology file that declares a `file_pattern` and no `shape` SHALL be refused when it loads, with a reason naming the kind; the system SHALL NOT infer a shape. A kind with `storage: inline` has no file and declares no `shape`. The declared `shape` MUST equal the shape implied by the `file_pattern`: `container` when one of the node's own identity placeholders (`{id}` or `{slug}`) appears in a directory (non-final) segment of the pattern, otherwise `leaf`; `{parent_path}` is the parent's path and never makes a container. A declared-vs-pattern disagreement is reported by `validate_vault` as a `schema_shape_mismatch` finding (warn-class).

#### Scenario: Declared shape round-trips through the ontology store

- **GIVEN** a type registers with `file_pattern="Areas/{id}-{slug}/README.md"` and `shape: container`
- **WHEN** the type is persisted and reloaded, then `ontology.describe` is called
- **THEN** the type reports `shape: container` unchanged

#### Scenario: A file kind with no shape is refused

- **GIVEN** an ontology file `decision.yml` with `file_pattern: "{parent_path}/decisions/{n:04}-{slug}.md"` and no `shape`
- **WHEN** the ontology loads
- **THEN** it is refused with a reason naming `decision` and the missing `shape`

#### Scenario: Declared shape disagreeing with the pattern is reported

- **GIVEN** a type declares `shape: leaf` but `file_pattern="Areas/{id}-{slug}/README.md"` (a container pattern)
- **WHEN** `validate_vault` runs
- **THEN** a `schema_shape_mismatch` finding is reported for that type (warn-class)

### Requirement: A link inside an object is a link

A link field declared among an `object` field's sub-fields (`person.relationship.influences`) SHALL
be read, resolved, checked and anchored exactly like a top-level link field: a bracketed link to no
entity, or to a kind the field does not take, refuses the write; a name that binds is stored
anchored; a read shows it as `{ref, title}`. It SHALL NOT be an edge: an object's sub-field may be
withheld from a read (field sensitivity), and an edge would show it in the target's backlinks.

#### Scenario: A link to nothing inside an object is refused

- **WHEN** a person is updated with `add={"relationship": {"influences": ["[[person/nobody]]"]}}`
- **THEN** the update fails with `link_not_found` and nothing is written

#### Scenario: A name inside an object binds and reads as a link

- **GIVEN** a person "Robin Vale"
- **WHEN** another person is updated with `add={"relationship": {"influences": ["Robin Vale"]}}`
- **THEN** the file holds `[[person/robin-vale|Robin Vale]]` and a read shows `{ref: "person/robin-vale", title: "Robin Vale"}`

#### Scenario: A link inside an object is no backlink

- **WHEN** the same update is written
- **THEN** `person/robin-vale` has no backlink named `influences`
