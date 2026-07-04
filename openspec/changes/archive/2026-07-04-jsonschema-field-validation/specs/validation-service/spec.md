## MODIFIED Requirements

### Requirement: validate_entity returns ValidationResult

The system SHALL expose `ValidationService.validate_entity(kind, frontmatter, body) -> ValidationResult`. The result contains: `severity` (`ok` | `warn` | `block`), `warnings: list[Warning]`, and `errors: list[Error]`. Only `block` severity prevents writes. In addition to required-field presence, the service SHALL validate field **values** against the kind's compiled JSON Schema (types, enums, arrays, and the `date-time` format), emitting `type_coerce` findings for violations through the existing severity model (`DEFAULT_SEVERITY`/`validation_overrides`, warn by default). `frontmatter_parse` remains the only always-block check.

#### Scenario: Missing required field warns by default

- **GIVEN** kind `project` declares required field `title` and validation_overrides do NOT override `required_field` to `block`
- **WHEN** `validate_entity(kind="project", frontmatter={"id": "137"}, body="")` is called
- **THEN** the result has `severity=warn`, `warnings=[{check: required_field, reason: "missing:title"}]`
- **AND** no `errors` entries

#### Scenario: Wrong field type warns via type_coerce

- **GIVEN** kind `project` declares a `datetime` field `created` and validation_overrides do NOT override `type_coerce`
- **WHEN** `validate_entity(kind="project", frontmatter={"id": "137", "title": "X", "created": "banana"}, body="")` is called
- **THEN** the result has `severity=warn` and `warnings` contains a `type_coerce` finding naming `created`

#### Scenario: List field given a scalar warns

- **GIVEN** a kind declares a `list[string]` field `tags`
- **WHEN** `validate_entity` is called with `tags` set to a plain string instead of a list
- **THEN** the result contains a `type_coerce` finding naming `tags`

#### Scenario: Valid frontmatter passes field validation

- **GIVEN** kind `project` with all required fields present and correctly typed (`created` a valid ISO-8601 date-time)
- **WHEN** `validate_entity` is called
- **THEN** the result has `severity=ok` with no `type_coerce` findings

#### Scenario: Frontmatter parse error always blocks

- **WHEN** `validate_entity(kind="project", frontmatter=<malformed>, body="")` is called with unparseable YAML in the source file
- **THEN** the result has `severity=block`, `errors=[{check: frontmatter_parse, …}]`
- **AND** this severity cannot be overridden to warn (frontmatter_parse is the only always-block check)

## ADDED Requirements

### Requirement: Kind fields compile to a JSON Schema

The system SHALL compile a kind's `FieldSpec` list to a JSON Schema object (`{type: object, properties, required}`) using a fixed type mapping: `string`→`{type:string}`, `int`→`{type:integer}`, `bool`→`{type:boolean}`, `datetime`→`{type:string, anyOf:[{format:date},{format:date-time}]}`, `list[string]`→`{type:array, items:{type:string}}`. A field with `required=True` is added to the schema's `required` array. A field declaring `enum` compiles that to the JSON Schema `enum` constraint. Validation uses the `jsonschema` library with a shared `FormatChecker`. The `datetime` type accepts **either** a bare ISO date (`2026-04-27`) **or** a full ISO date-time (`2026-04-27T10:00:00Z`) — the real KB stores bare dates (e.g. adr `date:`), so a strict date-time-only mapping would false-warn on every ADR. Because `jsonschema`'s built-in `date-time` format check requires an optional dependency and is otherwise a silent no-op, the system registers its **own** `date-time` checker (via `datetime.fromisoformat`) so the format is actually enforced and never silently absent.

#### Scenario: Required and typed properties compile

- **GIVEN** kind `project` declares required `title: string` and optional `created: datetime`
- **WHEN** its field JSON Schema is compiled
- **THEN** the schema has `properties.title.type = "string"`, `required` includes `title` but not `created`
- **AND** `properties.created` accepts both a bare ISO date and a full ISO date-time (via `anyOf` of the `date` and `date-time` formats), while rejecting a non-date string

#### Scenario: Enum compiles to a value constraint

- **GIVEN** a field `status` declares `enum: ["active", "parked", "done"]`
- **WHEN** frontmatter sets `status` to a value outside that set
- **THEN** `validate_entity` emits a `type_coerce` finding naming `status`

### Requirement: Meta-schema validates kind definitions

The system SHALL ship a JSON Schema (the meta-schema) in the package that validates a kind definition's own structure: `fields` is a list of objects each with a `name` and a `type` from the allowed token set, an optional `enum` that is a non-empty array, and cardinality tokens (where present) drawn from the allowed vocabulary. A kind definition that violates the meta-schema MUST be reported as a malformed schema. The meta-schema is packaged (not vault-resident) so a vault cannot weaken it. The 10 bootstrap kinds MUST all pass the meta-schema.

#### Scenario: Invalid type token rejected by meta-schema

- **WHEN** a kind definition declares a field with `type: "flurb"` (not an allowed token)
- **THEN** meta-schema validation fails for that kind with a reason naming the bad type

#### Scenario: All bootstrap kinds pass the meta-schema

- **WHEN** each of the 10 bootstrap kinds is validated against the meta-schema
- **THEN** all pass
