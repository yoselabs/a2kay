# validation-service Specification

## Purpose
The single DI-provided singleton that decides whether the vault is well-formed: entity validation against the type's compiled JSON Schema, reference validation with pending refs that resolve when their target is created, and whole-vault aggregation. Per-type overrides escalate a check to blocking; unknown types are accepted and flagged rather than rejected; ambiguous refs are surfaced rather than auto-resolved. A ratchet baseline grandfathers known drift so the gate can block *new* violations on dirty nodes without demanding the whole vault be clean first.

## Requirements

### Requirement: ValidationService is DI-provided as singleton

The system SHALL provide exactly one instance of `ValidationService` per `a2kit.App` via `app.provide(ValidationService)`. `EntityRouter` and `GraphRouter` MUST receive the same instance through their constructors. No router may instantiate a private validator.

#### Scenario: Both routers share validator

- **WHEN** the a2kit App is constructed
- **THEN** `EntityRouter.validation_service` is the same Python object as `GraphRouter.validation_service`

### Requirement: validate_entity returns ValidationResult

The system SHALL expose `ValidationService.validate_entity(type, frontmatter, body) -> ValidationResult`. The result contains: `severity` (`ok` | `warn` | `block`), `warnings: list[Warning]`, and `errors: list[Error]`. Only `block` severity prevents writes. In addition to required-field presence, the service SHALL validate field **values** against the type's compiled JSON Schema (types, enums, arrays, and the `date-time` format), emitting `type_coerce` findings for violations through the existing severity model (`DEFAULT_SEVERITY`/`validation_overrides`, warn by default). `frontmatter_parse` remains the only always-block check.

#### Scenario: Missing required field warns by default

- **GIVEN** type `project` declares required field `title` and validation_overrides do NOT override `required_field` to `block`
- **WHEN** `validate_entity(type="project", frontmatter={"id": "137"}, body="")` is called
- **THEN** the result has `severity=warn`, `warnings=[{check: required_field, reason: "missing:title"}]`
- **AND** no `errors` entries

#### Scenario: Wrong field type warns via type_coerce

- **GIVEN** type `project` declares a `datetime` field `created` and validation_overrides do NOT override `type_coerce`
- **WHEN** `validate_entity(type="project", frontmatter={"id": "137", "title": "X", "created": "banana"}, body="")` is called
- **THEN** the result has `severity=warn` and `warnings` contains a `type_coerce` finding naming `created`

#### Scenario: List field given a scalar warns

- **GIVEN** a type declares a `list[string]` field `tags`
- **WHEN** `validate_entity` is called with `tags` set to a plain string instead of a list
- **THEN** the result contains a `type_coerce` finding naming `tags`

#### Scenario: Valid frontmatter passes field validation

- **GIVEN** type `project` with all required fields present and correctly typed (`created` a valid ISO-8601 date-time)
- **WHEN** `validate_entity` is called
- **THEN** the result has `severity=ok` with no `type_coerce` findings

#### Scenario: Frontmatter parse error always blocks

- **WHEN** `validate_entity(type="project", frontmatter=<malformed>, body="")` is called with unparseable YAML in the source file
- **THEN** the result has `severity=block`, `errors=[{check: frontmatter_parse, …}]`
- **AND** this severity cannot be overridden to warn (frontmatter_parse is the only always-block check)

### Requirement: Per-type overrides escalate checks to block

The system SHALL respect `validation_overrides` per type. When a type declares `validation_overrides={"required_field": "block"}`, missing required fields on entities of that type MUST produce `severity=block`. Defaults are warn for all checks (except frontmatter_parse, which is always block).

#### Scenario: Estimate type escalates required field to block

- **GIVEN** `estimate` type has `validation_overrides={"required_field": "block"}`
- **WHEN** `validate_entity(type="estimate", frontmatter={"id": "e1"}, body="")` is called and `client` is required
- **THEN** the result has `severity=block`, `errors` contains `required_field:client`

### Requirement: validate_refs returns broken ref list

The system SHALL expose `ValidationService.validate_refs(entity) -> list[BrokenRef]`. Each `BrokenRef` has `source_uri`, `link_text`, `position`, `reason` (`not_found` | `scope_denied` | `wrong_type`), and `suggested_targets`. Calling against an entity with all resolved refs returns `[]`.

#### Scenario: validate_refs finds unresolved wikilink

- **GIVEN** entity body contains `[[Globex]]` and no entity `globex` exists
- **WHEN** `validate_refs(entity)` is called
- **THEN** the response contains one BrokenRef with `link_text="Globex"`, `reason="not_found"`

#### Scenario: not_found vs scope_denied distinct

- **GIVEN** entity body contains `[[private/foo]]` and entity `private/foo` exists in a different instance
- **WHEN** `validate_refs(entity)` is called
- **THEN** the response contains one BrokenRef with `reason="scope_denied"` (not `not_found`)

### Requirement: resolve_pending fires on target creation

The system SHALL invoke `ValidationService.resolve_pending(target_id)` when any entity is created. Pending edges whose `target_name_text` matches the new entity (per resolver rules) MUST be promoted: `target_node` set, `origin` changed from `pending` to `wikilink` (or `frontmatter_ref`), and an audit log entry emitted per resolved edge.

#### Scenario: Pending ref resolves on target create

- **GIVEN** ADR-0001 has a pending edge with `target_name_text="Globex"`
- **WHEN** `entity.create(type="company", id="globex", …)` is called
- **THEN** the pending edge is updated to `target_node="company:globex"`, `origin="wikilink"`
- **AND** the audit log records one `pending_resolved` entry

### Requirement: validate_vault aggregates over all entities

The system SHALL expose `ValidationService.validate_vault(filter?) -> VaultReport` that runs `validate_entity` + `validate_refs` over every entity (or those matching the filter). The report groups warnings by entity and includes a summary count by check type.

#### Scenario: Vault report includes summary counts

- **GIVEN** the vault has 3 missing required fields and 2 broken refs across 5 entities
- **WHEN** `validate_vault()` is called
- **THEN** the report's summary shows `{required_field: 3, broken_ref: 2}`

### Requirement: Ambiguous refs do not auto-resolve in v0.1

The system SHALL NOT auto-resolve a wikilink to multiple candidate targets. Ambiguous matches MUST be surfaced in `suggested_targets` with their scores; only an exact-id match resolves automatically. Roam-style semantics, not Obsidian shortest-path.

#### Scenario: Ambiguous ref left pending

- **GIVEN** body contains `[[globex]]` and both `companies/globex` and `tools/globex-cli` exist
- **WHEN** the vault is indexed
- **THEN** the edge remains `origin=pending`, `target_node=null`
- **AND** `suggested_targets` contains both candidates with relevance scores

### Requirement: Unknown types accept and flag

The system SHALL accept entities whose `type` field references an unregistered ontology type. Such entities MUST be readable, listable via `entity.list(type="<unknown>")`, and surfaced by `validate_vault` as a `schema_drift:unknown_type` warning.

#### Scenario: File with unknown type is not rejected

- **GIVEN** a file exists with frontmatter `type: super_secret` and `super_secret` is not registered
- **WHEN** `entity.read(type="super_secret", id="x")` is called
- **THEN** the response succeeds with the file's frontmatter + body
- **AND** `validate_vault` reports a `schema_drift:unknown_type` warning for this entity

### Requirement: Composition references a known type

The system SHALL, via `validate_vault`, verify that every child type named in a parent's composition resolves to a registered type, and SHALL report a composition entry naming an unknown type as a **warning**. This check MUST NOT block `ontology.register`/`ontology.update`: a parent may be registered before the child types it composes (incremental authoring), so an unresolved composition target is a warning surfaced by `validate_vault`, never a write-time block. (The write-time block on the ontology path is reserved for the self-contained `file_pattern`↔cardinality mismatch below.)

#### Scenario: Composition referencing an unknown type is flagged

- **GIVEN** a parent type whose composition includes a child type that is not registered
- **WHEN** `graph.validate_vault()` runs
- **THEN** the report includes a warning that names the parent, the unknown child type, and the relation name

#### Scenario: Parent may be registered before its child types

- **WHEN** `ontology.register` is called for a parent whose composition names a child type not yet registered
- **THEN** the registration succeeds (no block)
- **AND** the unresolved target later surfaces as a `validate_vault` warning until the child type is registered

### Requirement: Child creation is permitted by parent composition

The system SHALL, when creating a child entity under a parent, verify that the parent's composition permits the child: the child type MUST appear in the parent's composition, and for a card-1 child the parent MUST NOT already contain one. A child type not present in the parent's composition MUST be rejected with code `child_type_not_permitted`, `details` naming the `parent_type`, the `child_type` and the `permitted` child types; a second card-1 child MUST be rejected with code `cardinality_exceeded`, `details.scope == "per_parent"` and `details.parent_type`. Severity follows the existing per-type override model.

#### Scenario: Child type not in parent composition rejected

- **GIVEN** `project` composition permits `adr`, `timeline`, `artifact`, `scoping_doc`
- **WHEN** `entity.create` attempts to create a child type not in that set under a project
- **THEN** the call fails with code `child_type_not_permitted` and `details.permitted` listing the four types

#### Scenario: Second card-1 child rejected

- **GIVEN** a project that already contains its required card-1 `timeline`
- **WHEN** a second `timeline` is created under the same project
- **THEN** the call fails with code `cardinality_exceeded` and `details.scope == "per_parent"`

### Requirement: file_pattern and cardinality consistency is validated

The system SHALL surface any `file_pattern`↔cardinality/shape mismatch (per the ontology-engine schema-load check) through the validation service so it appears in `validate_vault` output with the same severity model as other checks: block for newly registered or updated types, warn-and-baseline for existing bootstrapped types.

#### Scenario: Pattern mismatch appears in validate_vault

- **GIVEN** a bootstrapped type whose `file_pattern` does not match its composition cardinality
- **WHEN** `graph.validate_vault()` runs
- **THEN** the mismatch is reported as a warning (baselined, non-blocking)

### Requirement: Type fields compile to a JSON Schema

The system SHALL compile a type's `FieldSpec` list to a JSON Schema object (`{type: object, properties, required}`) using a fixed type mapping: `string`→`{type:string}`, `int`→`{type:integer}`, `bool`→`{type:boolean}`, `datetime`→`{type:string, format:kay-time}`, `list[string]`→`{type:array, items:{type:string}}`. A field with `required=True` is added to the schema's `required` array. A field declaring `enum` compiles that to the JSON Schema `enum` constraint. Validation uses the `jsonschema` library with a shared `FormatChecker`. The `kay-time` format accepts every form the read side reads as a time (`core.time_interval.interval`): `YYYY`, `YYYY-MM`, `YYYY-MM-DD`, or an ISO instant with or without a zone. The real KB stores bare dates (adr `date:`) and month-precision dates, and a stricter mapping would warn on values every reader accepts. The system registers its **own** `kay-time` checker, so the format is actually enforced and never silently absent.

#### Scenario: Required and typed properties compile

- **GIVEN** type `project` declares required `title: string` and optional `created: datetime`
- **WHEN** its field JSON Schema is compiled
- **THEN** the schema has `properties.title.type = "string"`, `required` includes `title` but not `created`
- **AND** `properties.created` accepts `2026`, `2026-04`, a bare ISO date and a full ISO date-time, while rejecting a non-date string

#### Scenario: Enum compiles to a value constraint

- **GIVEN** a field `status` declares `enum: ["active", "parked", "done"]`
- **WHEN** frontmatter sets `status` to a value outside that set
- **THEN** `validate_entity` emits an `invalid_status` finding naming `status`, whose facts carry `allowed`

### Requirement: Meta-schema validates type definitions

The system SHALL ship a JSON Schema (the meta-schema) in the package that validates a type definition's own structure: `fields` is a list of objects each with a `name` and a `type` from the allowed token set (which includes `object` and `list[object]`), an optional `enum` that is a non-empty array, an optional nested `fields` array (whose items are themselves field definitions, validated recursively), and cardinality tokens (where present) drawn from the allowed vocabulary. A type definition that violates the meta-schema MUST be reported as a malformed schema. The meta-schema is packaged (not vault-resident) so a vault cannot weaken it. The 10 bootstrap types MUST all pass the meta-schema.

#### Scenario: Invalid type token rejected by meta-schema

- **WHEN** a type definition declares a field with `type: "flurb"` (not an allowed token)
- **THEN** meta-schema validation fails for that type with a reason naming the bad type

#### Scenario: All bootstrap types pass the meta-schema

- **WHEN** each of the 10 bootstrap types is validated against the meta-schema
- **THEN** all pass

#### Scenario: Nested fields accepted by the meta-schema

- **WHEN** a type definition declares a field `statements: list[object]` whose `fields` is `[{name: content, type: string, required: true}, {name: link, type: string}]`
- **THEN** meta-schema validation passes for that type

### Requirement: A ratchet baseline grandfathers known drift

The system SHALL persist a ratchet baseline in the vault at `.a2kay/validation-baseline.yml`, a mapping of `relative/path.md -> [check_name, ...]` recording accepted, pre-existing block-severity violations. The baseline is git-versioned and travels with the vault. A block-severity violation on a node is considered **grandfathered** iff the pair `(relative_path, check_name)` appears in the baseline; otherwise it is **new**. The system SHALL evaluate the baseline read-only during gating and SHALL NOT mutate it as a side effect of validation or sync. When the baseline file is absent, every block-severity violation is treated as new.

#### Scenario: A baselined violation is not new

- **GIVEN** `.a2kay/validation-baseline.yml` lists `Projects/9-x/README.md: [required_field]`
- **AND** that node still has a block-severity `required_field` violation
- **WHEN** the gate evaluates that node
- **THEN** the `required_field` violation is grandfathered and reported as not-new

#### Scenario: An unbaselined violation is new

- **GIVEN** a node with a block-severity violation whose `(path, check)` is not in the baseline
- **WHEN** the gate evaluates that node
- **THEN** the violation is reported as new

### Requirement: The gate evaluates dirty nodes for new block violations

The system SHALL expose gate evaluation that, given a set of relative entity paths, reads each node from disk, runs `validate_entity`, keeps only block-severity results, and returns those whose `(path, check)` is not grandfathered by the baseline. Warn-severity results SHALL NOT be returned by the gate. The evaluation SHALL read the on-disk file (not a cached index) so an out-of-band edit is seen.

An unresolved `[[wikilink]]` in a document **body** SHALL NOT be a gate violation. A body link is a mention — prose naming something — not a declared relation, and the store does not constrain a free-text column. Such a link SHALL still be reported as a warn-severity `broken_ref` by `validate_vault` and returned by `graph.broken_refs()`, with its position and suggested targets, so it remains visible without being a commit failure. This also makes an imported vault usable: a migrated Obsidian vault carries body links to notes that were never migrated, and each of those is a report line, not a blocker.

#### Scenario: Only block-severity, non-baselined violations are returned

- **GIVEN** a dirty node with one warn-severity finding and one new block-severity finding
- **WHEN** the gate evaluates it
- **THEN** only the block-severity finding is returned as a new violation

#### Scenario: A dangling body mention does not block

- **GIVEN** a node whose body contains `[[nothing-by-this-name]]`, resolving to no entity
- **AND** no baseline entry for that node
- **WHEN** the gate evaluates it
- **THEN** no violation is returned

#### Scenario: The same dangling mention is still reported

- **GIVEN** that same node
- **WHEN** `validate_vault` runs
- **THEN** the report contains a warn-severity `broken_ref` naming the link, its position, and any suggested targets

### Requirement: Operator can seed and re-tighten the baseline

The system SHALL provide a CLI-only `admin.baseline_validation` operation that scans the whole vault, computes every current block-severity violation, and writes the full `(path -> checks)` map to `.a2kay/validation-baseline.yml`, replacing any prior content. This accepts the current state of a messy vault and, re-run after a cleanup, drops entries that no longer apply.

#### Scenario: Seeding records current block violations

- **GIVEN** a vault with two nodes each carrying a block-severity violation and no baseline file
- **WHEN** `admin.baseline_validation` runs
- **THEN** `.a2kay/validation-baseline.yml` lists both nodes with their block checks
- **AND** a subsequent gate over those nodes reports no new violations

### Requirement: Declared type is checked against the path-inferred type

Validation SHALL raise a `type_mismatch` finding when an entity's frontmatter `type:` is present and disagrees with the type inferred from its path (`file_pattern`). This mirrors the existing `id_mismatch` check: the path-inferred type wins, and the declared `type:` is flagged as inconsistent. An **absent** `type:` is not a finding — path inference is authoritative and a file that hasn't declared its type is valid.

#### Scenario: Disagreeing declared type is flagged

- **GIVEN** an entity whose path infers type `project` but whose frontmatter declares `type: research`
- **WHEN** the entity is validated
- **THEN** a `type_mismatch` finding is raised
- **AND** the authoritative type remains the path-inferred `project`

#### Scenario: Absent declared type is not a finding

- **GIVEN** an entity with no `type:` in frontmatter
- **WHEN** the entity is validated
- **THEN** no `type_mismatch` finding is raised

#### Scenario: Agreeing declared type passes

- **GIVEN** an entity whose path infers `project` and whose frontmatter declares `type: project`
- **WHEN** the entity is validated
- **THEN** no `type_mismatch` finding is raised

### Requirement: Nested object fields compile and validate recursively

The system SHALL support two additional field type tokens — `object` and `list[object]` — that compile to nested JSON Schema. A field of type `object` compiles to a JSON Schema object built from its child `fields` (`{type: object, properties, required}`); a field of type `list[object]` compiles to `{type: array, items: <that object schema>}`. Required child fields land in the nested object's own `required` array and are enforced by the same `jsonschema` validator, so a missing or mistyped sub-value surfaces as a `type_coerce` finding identifying the offending sub-field. Consistent with flat fields, nested objects do NOT set `additionalProperties: false` — declared sub-fields are typed and required-checked while undeclared sub-keys pass. A field declaring `object`/`list[object]` with no `fields` compiles to an open (unconstrained) object rather than erroring.

#### Scenario: Nested object enforces a required sub-field

- **GIVEN** a type declares `contact: object` with child fields `email: string (required)` and `phone: string`
- **WHEN** an entity sets `contact` to `{phone: "123"}` (no `email`)
- **THEN** `validate_entity` emits a `type_coerce` finding identifying the missing required `email`

#### Scenario: list[object] validates every element

- **GIVEN** a type declares `statements: list[object]` with child `content: string (required)`
- **WHEN** an entity sets `statements` to `[{content: "a"}, {link: "[[x]]"}]` (second element missing `content`)
- **THEN** `validate_entity` emits a `type_coerce` finding for the element missing `content`

#### Scenario: A well-formed nested value validates clean

- **GIVEN** the same `statements: list[object]` (child `content` required, `link`/`evidence` optional)
- **WHEN** an entity sets `statements` to `[{content: "Robin's employer", link: "[[Robin Vale]]", evidence: ["[[scan]]"]}]`
- **THEN** no finding is raised

#### Scenario: Undeclared sub-keys pass (permissive, like flat)

- **GIVEN** `contact: object` declaring only `email: string`
- **WHEN** an entity sets `contact` to `{email: "a@b.c", note: "extra"}`
- **THEN** no finding is raised for the undeclared `note`

### Requirement: A body that contradicts its type's policy is a finding

The system SHALL emit a `body_policy` finding from `validate_entity` when an entity's body contradicts its type's effective body policy: a non-empty body on a `none` type, or an empty body on an `expected` type. A body consisting only of whitespace SHALL count as empty.

`body_policy` SHALL default to warn severity and SHALL be escalatable per type through `validation_overrides`, like any other check. It SHALL NOT block at the gate.

An `optional` policy SHALL produce no finding in either direction. A `derived` policy SHALL likewise produce none: the body is written by the projection converter, so its content is not the author's to answer for.

#### Scenario: A body on a type that declares none

- **GIVEN** a type declaring `body: none` and an entity of that type whose body is `Some prose.`
- **WHEN** the entity is validated
- **THEN** the result carries a warn-severity `body_policy` finding

#### Scenario: A whitespace body on a type that expects one

- **GIVEN** a type declaring `body: expected` and an entity whose body is `"\n   \n"`
- **WHEN** the entity is validated
- **THEN** the result carries a warn-severity `body_policy` finding

#### Scenario: An optional type asserts nothing

- **GIVEN** a type with no declared `body` policy
- **WHEN** an entity of that type is validated with a body, and again without one
- **THEN** neither result carries a `body_policy` finding

#### Scenario: A projected type asserts nothing

- **GIVEN** a type declaring `projection` and an entity of that type with an empty body
- **WHEN** the entity is validated
- **THEN** the result carries no `body_policy` finding

#### Scenario: A type escalates the check to block

- **GIVEN** a type declaring `body: none` and `validation_overrides={"body_policy": "block"}`
- **WHEN** an entity of that type is validated with a body
- **THEN** the result has `severity=block`

### Requirement: One named unit is what gets validated

The system SHALL validate a single named unit carrying `type`, `frontmatter`, `body` and an optional `uri`, and `validate_entity`, `validate_refs` and `validate_vault` SHALL all take it. A markdown file and an MCP payload SHALL produce the same unit: the file is one way to obtain it, never a separate path.

`uri` SHALL be optional, because an entity is validated on the write path *before* it has been written and therefore before it has an address. `validate_refs` SHALL refuse a unit with no `uri`, since a broken-reference finding names the source it was found in.

The markdown parse result SHALL NOT carry a type. Which type a frontmatter+body pair belongs to is answerable only from the path and the registered schemas, so naming the type is a separate step taken by whoever knows it.

#### Scenario: A payload is validated before it is written

- **GIVEN** a frontmatter+body payload arriving over MCP for a type, with no uri
- **WHEN** it is validated
- **THEN** the schema checks run and no uri is required

#### Scenario: A parsed file becomes the same unit

- **GIVEN** a markdown file parsed into frontmatter and body, and the type inferred from its path
- **WHEN** the two are combined into the validated unit
- **THEN** it is the same shape the MCP payload produced, and the same checks apply

#### Scenario: Reference checks need a written entity

- **GIVEN** a unit with a body containing an unresolved `[[link]]` and no uri
- **WHEN** reference validation is attempted
- **THEN** it is refused with an error naming the missing uri

#### Scenario: Whole-vault validation walks one iterable

- **GIVEN** a vault walk producing units, some with uris and some without
- **WHEN** `validate_vault` runs
- **THEN** every unit gets the schema checks, and only those with a uri get the reference checks

### Requirement: Two files in one folder may not share a position

`validate_vault` SHALL report two entity files in the same folder whose `{n}` captures
are equal as `duplicate_position`, at warn severity. It SHALL NOT block a write or a sync:
it is a naming problem, and both entities remain readable by their ids.

#### Scenario: A hand-made clash is reported

- **GIVEN** `decisions/0003-a.md` and `decisions/0003-b.md` in one project
- **WHEN** the vault is validated
- **THEN** both files are reported as `duplicate_position`, and neither is blocked

### Requirement: A link points at a kind its field accepts

A link field value whose target is an entity of a kind the field does not accept SHALL produce a
`link_target` finding, which SHALL block a write with code `link_target_kind`. The target is the
link's `type/id` anchor when it has one; a name with no match among the accepted kinds and exactly
one match outside them SHALL be judged by that match. A value that resolves to nothing SHALL NOT
produce one: a forward reference is allowed. A name with several matches among the accepted kinds
is `ambiguous_ref` (id-links), not `link_target`.

#### Scenario: A link to the wrong kind is refused

- **GIVEN** `person.employer: list[link[company]]` and an existing call `intro-call`
- **WHEN** a person is written with `employer: ["intro-call"]`
- **THEN** the write is refused with code `link_target_kind`, `details.field == "employer"`, `details.actual_kind == "call"` and `details.accepted_kinds == ["company"]`

#### Scenario: An anchor at the wrong kind is refused

- **GIVEN** `person.employer: list[link[company]]` and an existing person `person/12`
- **WHEN** a person is written with `employer: ["person/12"]`
- **THEN** the write is refused with code `link_target_kind` and `details.ref == "person/12"`

#### Scenario: A link to a missing entity is allowed

- **WHEN** a person is written with `employer: ["Fabrikam"]` and no such entity exists
- **THEN** no `link_target` finding is produced

### Requirement: Validation reads the ontology live

The validation service SHALL read kinds from the ontology store it is given on every
check, so a kind registered, changed, reloaded or deleted after the service was built is
validated as it is now. There SHALL be no separate registration step.

#### Scenario: A kind registered later is validated

- **GIVEN** a validation service built over the ontology store
- **WHEN** a kind `note` with a required `title` is registered in the store
- **AND** a `note` without `title` is validated
- **THEN** a `required_field` finding is reported

### Requirement: An id written twice is a finding

`validate_vault` SHALL report `id_written_twice` for every entity whose kind's `file_pattern`
carries `{id}` and whose frontmatter also has an `id`, whether or not the two agree. The reason
SHALL name both values and SHALL say when they disagree on the canonical form. The id in the
name is authoritative for identity (per graph-index). The finding is at warn severity by default,
escalatable per type via `validation_overrides`.

#### Scenario: A matching copy is reported

- **GIVEN** `Projects/085-x/README.md` with frontmatter `id: 85`
- **WHEN** `graph.validate_vault()` runs
- **THEN** the report includes `id_written_twice` for `project/85`

#### Scenario: A disagreeing copy says so

- **GIVEN** `Projects/052-x/README.md` with frontmatter `id: 42`
- **WHEN** `graph.validate_vault()` runs
- **THEN** the `id_written_twice` reason names `42` and `52` and says they disagree
- **AND** the entity's identity is `52`

#### Scenario: An id written only in frontmatter is not reported

- **GIVEN** a decision whose pattern has no `{id}` and whose frontmatter has `id: '0151'`
- **WHEN** `graph.validate_vault()` runs
- **THEN** no `id_written_twice` is reported for it

### Requirement: A file whose name fits no pattern of its kind is a finding

`validate_vault` SHALL report `unplaced_file` for every indexable file that declares `type:`
naming a registered kind stored as files, and that is not an entity because its path fits none
of that kind's `file_pattern`. The reason SHALL name the path, the kind and the pattern. The
finding is at warn severity by default. A file that declares no `type:`, or an unregistered one,
is not reported.

#### Scenario: An unpadded folder is reported

- **GIVEN** a kind `company` with pattern `Companies/{id:03}-{slug}/README.md`
- **AND** `Companies/94-vestaboard/README.md` declaring `type: company`
- **WHEN** `graph.validate_vault()` runs
- **THEN** the report includes `unplaced_file` naming that path, `company` and the pattern

#### Scenario: A letter-suffixed id is reported

- **GIVEN** `Projects/146c-Pied Piper Hotels/README.md` declaring `type: project` under `{id:03}`
- **WHEN** `graph.validate_vault()` runs
- **THEN** the report includes `unplaced_file` for it

#### Scenario: A plain note is not reported

- **GIVEN** `backlog.md` with no `type:`
- **WHEN** `graph.validate_vault()` runs
- **THEN** no `unplaced_file` is reported for it

### Requirement: The doctor lints every file with the write rules

The system SHALL provide a CLI verb `graph.doctor`, also run as `a2kay doctor`, that reads every
indexable file from disk and reports, in one `ValidateVaultReport`:

- everything `graph.validate_vault` reports;
- for each file that is an entity, every finding `validate_entity` gives it, with the severity a
  write would apply and a reason naming the entity;
- a `frontmatter_parse` finding, at block severity, for each file whose frontmatter does not parse.

It SHALL write nothing. `a2kay doctor` SHALL exit 1 when the report holds a broken link or any
finding at `warn` or `block`, and 0 otherwise; `info` findings do not fail it.

#### Scenario: A hand edit that breaks a write rule is found

- **GIVEN** a project file edited on disk so that a required field is missing
- **WHEN** `a2kay doctor` runs
- **THEN** the report holds a `required_field` finding naming that project
- **AND** the command exits 1

#### Scenario: An unparseable file is found

- **GIVEN** a file under `Projects/` whose frontmatter is not valid YAML
- **WHEN** `a2kay doctor` runs
- **THEN** the report holds a `frontmatter_parse` finding at block severity naming the path

#### Scenario: A clean vault passes

- **GIVEN** a vault whose files all satisfy the write rules
- **WHEN** `a2kay doctor` runs
- **THEN** it exits 0

### Requirement: A required relation is a child the entity must contain

A kind declares its children in `children:` (child kind → cardinality token); a child is a file
stored inside the parent's folder (ADR 0027). A relation to an entity that is not a child is a
link field. For a `children:` entry whose minimum is at least 1, `validate_vault` SHALL report
`required_relation` for every entity that contains, directly, fewer entities of that kind than
the minimum, reading containment from the index; the reason SHALL name the entity, the child
entry and the child kind. `validate_entity` SHALL NOT check a child entry, since one entity's
frontmatter does not show its children. A required link field SHALL be checked by
`validate_entity` as a frontmatter key. The finding is at warn severity by default.

#### Scenario: A project with its timeline passes

- **GIVEN** `Projects/007-acme/README.md` and `Projects/007-acme/timeline.md`, and no `timeline:` key
- **WHEN** `graph.validate_vault()` runs
- **THEN** no `required_relation` is reported for `project/7`

#### Scenario: A project without its timeline is reported

- **GIVEN** `Projects/007-acme/README.md` and no timeline file inside its folder
- **WHEN** `graph.validate_vault()` runs
- **THEN** a `required_relation` finding names `project/7`, `timeline` and the kind `timeline`

#### Scenario: A write does not check children

- **GIVEN** a project whose frontmatter has no `timeline:` key
- **WHEN** `validate_entity` runs on it
- **THEN** it reports no `required_relation`

#### Scenario: A required link relation is a frontmatter key

- **GIVEN** a kind with a required link field `employer: link[company]`
- **WHEN** `validate_entity` runs on an entity with no `employer:` key
- **THEN** it reports `required_field` `missing:employer`

### Requirement: A child is stored only as a file in its parent's folder

`validate_entity` SHALL report `relation_as_field` for a frontmatter key named after one of the
kind's child relations, at block severity by default, so a write that stores a child as a field is
refused. The reason SHALL name the key and where the child is stored instead. The doctor reports it
for files already on disk.

#### Scenario: A timeline written as a field is refused

- **GIVEN** a project
- **WHEN** it is written with `timeline: "[[timeline/7]]"` in its frontmatter
- **THEN** the write fails with `relation_as_field` naming `timeline`

### Requirement: A key the kind does not declare is refused

`validate_entity` SHALL report `undeclared_field` for every frontmatter key that is neither a
field of the entity's kind (declared or inherited from `base`) nor a server-owned key (`type`,
`id`, `created`, `updated`, `parent`, `attachments`, `projection`, `projection_status`). The finding
is at block severity by default, so a write carrying one is refused, and the doctor reports files
already on disk. The reason SHALL name the key and say to declare it in the kind or leave it out;
it SHALL NOT point at `extra`, which holds what the K migration carried and is not a place for new
data.

#### Scenario: An unknown key is refused on write

- **GIVEN** a kind `project` that declares no field `mood`
- **WHEN** a project is written with `mood: cautious`
- **THEN** the write fails with `undeclared_field` naming `mood`
- **AND** the reason does not mention `extra`

#### Scenario: A key under extra is accepted

- **WHEN** a project is written with `extra: {mood: cautious}`
- **THEN** there is no `undeclared_field` finding

#### Scenario: A server-owned key is not reported

- **GIVEN** a project file on disk carrying `created` and `updated`
- **WHEN** `a2kay doctor` runs
- **THEN** neither key is reported as `undeclared_field`

### Requirement: A required field has content

A field a kind declares `required` SHALL count as missing, and `required_field` SHALL fire,
when the field is absent, `null`, a string that is empty or only whitespace, an empty list or
an empty mapping. `0` and `false` are values and SHALL count as present.

#### Scenario: An empty title is a missing title

- **GIVEN** `project` declares `title` required
- **WHEN** a project is validated with `title: ""`
- **THEN** the result has a `required_field` finding `missing:title`

#### Scenario: Whitespace, null, an empty list and an empty mapping are missing

- **GIVEN** a kind declares required fields `a`, `b`, `c`, `d`
- **WHEN** it is validated with `a: "  "`, `b: null`, `c: []`, `d: {}`
- **THEN** each of the four is a `required_field` finding

#### Scenario: Zero and false are values

- **GIVEN** a kind declares required fields `count` (integer) and `done` (boolean)
- **WHEN** it is validated with `count: 0` and `done: false`
- **THEN** neither is a `required_field` finding

#### Scenario: A create with no title is refused

- **GIVEN** `project` declares `title` required
- **WHEN** `entity.create(type="project")` is called with no title
- **THEN** it fails with `required_field` and nothing is written

### Requirement: A link field value must be readable as a link

A value of a link field (top level or inside an inline item) that cannot be read as a link SHALL
produce a `link_format` finding, which SHALL block a write. A value is readable as a link when it
is a non-empty `type/id`, a non-empty name, a well-formed `[[…]]`, or a `{ref, title}` mapping
whose `ref` is a `type/id` or whose `title` is non-empty. A bare name or `type/id` SHALL NOT
produce a finding.

#### Scenario: A bare name is accepted

- **GIVEN** a person whose `statements` item has `evidence: ["Acme contract"]`
- **WHEN** the person is written
- **THEN** no `link_format` finding is produced

#### Scenario: An empty or malformed value is refused

- **WHEN** a person is written with `employer: ["", "[[Acme"]`
- **THEN** the write is refused with a `link_format` finding for each value

#### Scenario: A mapping with neither ref nor title is refused

- **WHEN** a person is written with `employer: [{"ref": null, "title": ""}]`
- **THEN** the write is refused with a `link_format` finding

### Requirement: A blocked write is refused with its findings

When validation of a write returns `block` severity, the write SHALL be refused with
`validation_failed`, whose `details.findings` lists every blocking finding as
`{check, field, reason}` (`field` null when the finding is not about one field), plus the
facts the finding carries: `expected` for `wrong_type`, `allowed` for `invalid_value` and
`invalid_status`, `text` and `candidates` for `link_not_found`. When every blocking finding is
a `link_target` finding, the write SHALL instead be refused with `link_target_kind`, whose
`details` name the `field`, the `ref` written, the kind it resolved to (`actual_kind`) and the
kinds the field accepts (`accepted_kinds`). Nothing is written in either case.

#### Scenario: Two blocking findings come back together

- **GIVEN** `person` declares `birthday: datetime` and `role: string`
- **WHEN** a person is created with `birthday: "banana"` and `role: 7`
- **THEN** the call fails with `validation_failed`
- **AND** `details.findings` holds a `wrong_type` finding for `birthday` and one for `role`

#### Scenario: A wrong enum value lists the allowed values

- **WHEN** a capture is updated with `status: "maybe"`
- **THEN** the call fails with `validation_failed`
- **AND** its `invalid_status` finding carries `allowed == ["new", "parked", "triaged", "absorbed", "dropped"]`

### Requirement: The doctor reports content the write rules let through

`graph.doctor` SHALL add, over every entity it reads, these findings at `warn` severity unless
the kind overrides it, each counted in the report's `summary` under its check name:

- `title_missing`: the entity's title is absent or blank.
- `title_markup`: the title contains `[[`, `](` or `|`.
- `path_link`: the body has, outside code, a markdown link whose target is a `.md` path (with
  or without a `#` anchor) rather than a URL.
- `link_label_mismatch`: a `[[type/id|label]]` link, in the body or a link field, whose label
  shares no word with the target's title, aliases or id.
- `duplicate_entity`: another entity of the same kind has the same normalized title under the
  same parent, or the same body of at least 200 characters anywhere; one finding per group.
- `known_key_in_extra`: `extra` or `extra.k_frontmatter` holds a key that is a declared field
  of the kind, and the declared field is empty or holds a different value.

The checks SHALL name no kind; a code span or fenced block is never read as a link.

#### Scenario: A missing title is found

- **GIVEN** a journal file with no title
- **WHEN** `a2kay doctor` runs
- **THEN** the report holds a `title_missing` finding naming the journal
- **AND** `summary["title_missing"]` is 1

#### Scenario: Link markup in a title is found

- **WHEN** a company's title is `[[Acme]]`
- **THEN** the doctor reports `title_markup` for it

#### Scenario: A relative markdown link is found, a code example is not

- **GIVEN** a body with `[spec](../acme/readme.md)` in prose and the same text in backticks
- **WHEN** the doctor runs
- **THEN** it reports one `path_link`

#### Scenario: A label naming another entity is found

- **GIVEN** projects `Acme rollout` and `Zephyr pilot`, and a body linking `[[project/1|Zephyr pilot]]`
- **WHEN** the doctor runs
- **THEN** it reports `link_label_mismatch` for that link
- **AND** `[[project/1|Acme]]` is not reported

#### Scenario: Two entities with one title under one parent are found

- **GIVEN** two companies titled `Fabrikam` and `fabrikam `
- **WHEN** the doctor runs
- **THEN** it reports `duplicate_entity` naming both

#### Scenario: A declared key hiding in extra is found

- **GIVEN** a research with no `horizon` whose `extra.k_frontmatter.horizon` holds `ongoing`
- **WHEN** the doctor runs
- **THEN** it reports `known_key_in_extra` naming the key
- **AND** `extra.k_source` is never reported

### Requirement: A value a write sends fits its field's declared type

Before it writes, a `create` or `update` SHALL check every field value it sends against the
field's declared type. A value that does not fit SHALL produce a `wrong_type` finding, which
SHALL block the write with `validation_failed` and nothing written. Each finding SHALL name the
field (`field`), say why (`reason`) and give the form the field takes (`expected`). The check
covers:

- `datetime`: a string in one of the forms the read side and `find` accept, which are `YYYY`,
  `YYYY-MM`, `YYYY-MM-DD` or an ISO instant (`2026-07-09T10:00:00Z`). A number is not a time.
- `int`: an integer, and `true`/`false` are not integers. `bool`: `true` or `false`.
  `string`: text.
- a list field (`list[…]`) takes a list. A scalar sent for a list field SHALL be refused, not
  wrapped into one item. Reading stays lenient: a file that already holds a scalar in a list
  field still reads as one item.
- the items of a list, and the sub-fields of an `object` or inline-kind item, by the same rules.

A link field's value is judged by the link rules (id-links, `link_format`), not by this check.
An enum value outside its set is the existing `invalid_value`/`invalid_status` finding. A value
of `null` is not checked here. The check SHALL apply only to the values a verb write sends.
`validate_entity` over a whole file (store, doctor, reindex, watcher, sync gate) keeps its
severities, so a file written before this rule still reads, indexes and passes the gate, and
an update of its other fields is not refused for the values it already holds.

#### Scenario: An int for a datetime field is refused

- **GIVEN** `capture` declares `arrived_at: datetime`
- **WHEN** `update(ref="capture/1", fields={"arrived_at": 12345})` is called
- **THEN** the call fails with `validation_failed`
- **AND** `details.findings` holds a `wrong_type` finding with `field == "arrived_at"` whose `expected` names `YYYY, YYYY-MM, YYYY-MM-DD or an ISO instant`
- **AND** the file is unchanged

#### Scenario: Partial dates are accepted

- **WHEN** a capture is written with `arrived_at` set to `"2026"`, `"2026-07"`, `"2026-07-09"` or `"2026-07-09T10:00:00Z"`
- **THEN** no `wrong_type` finding is produced

#### Scenario: A scalar for a list field is refused

- **GIVEN** `capture` declares `about: list[link[any]]`
- **WHEN** `update(ref="capture/1", fields={"about": "not-a-list"})` is called
- **THEN** the call fails with `validation_failed` and a `wrong_type` finding for `about` expecting a list

#### Scenario: Ints, bools and text are held to their type

- **WHEN** a write sends `"5"` for an `int` field, `"yes"` for a `bool` field, or `7` for a `string` field
- **THEN** each is a `wrong_type` finding naming its field and its expected form

#### Scenario: A file's old value does not block an unrelated update

- **GIVEN** a capture file edited by hand to hold `arrived_at: 12345`
- **WHEN** it is updated with only `status: "parked"`
- **THEN** the write succeeds
- **AND** the doctor still reports the old value as a `type_coerce` warning

### Requirement: A set holds each member once

Validation SHALL report `duplicate_member` (severity block) when a `set[...]` field, at any depth
(inside an object or an inline item too), holds two members that name the same thing: two links
naming the same entity in any spelling, two equal strings, or two inline items with the same `id`,
else the same key value. The finding SHALL name the field by its path and the repeated member. It
SHALL apply to a write (a `create` sending a duplicate is refused) and to `a2kay doctor`, which
lints files a hand edit wrote.

#### Scenario: A create with one link twice is refused

- **WHEN** a claim is created with `depends_on: ["claim/1", "[[claim/1]]"]`
- **THEN** the create fails with a `duplicate_member` finding naming `depends_on` and `claim/1`

#### Scenario: A hand-edited duplicate is reported

- **GIVEN** a person file whose `tags` holds `founder` twice
- **WHEN** `a2kay doctor` runs
- **THEN** it lists a `duplicate_member` finding for that person's `tags`

#### Scenario: Two inline items with one key are duplicates

- **WHEN** a note is created with two `statements` items whose `content` is the same
- **THEN** the create fails with a `duplicate_member` finding naming `statements`
