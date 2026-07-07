## ADDED Requirements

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

## MODIFIED Requirements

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
