## ADDED Requirements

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
