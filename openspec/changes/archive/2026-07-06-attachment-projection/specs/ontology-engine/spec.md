## ADDED Requirements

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
