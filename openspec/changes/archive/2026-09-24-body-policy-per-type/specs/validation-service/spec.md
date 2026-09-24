## ADDED Requirements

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
