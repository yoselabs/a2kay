# validation-service

## ADDED Requirements

### Requirement: Required-field presence honors field aliases

A required field's presence check SHALL be satisfied when the canonical key OR any of the field's declared aliases is present in the entity frontmatter. An entity authored with an aliased key therefore does not raise a spurious `required_field` finding on import.

#### Scenario: Alias-present required field does not flag

- **GIVEN** a kind with a required label field declaring `aliases: [name]`
- **WHEN** an entity carrying `name:` (and no canonical key) is validated
- **THEN** no `missing:` `required_field` finding is raised for that field

#### Scenario: Absent under both canonical and alias still flags

- **GIVEN** a kind with a required label field declaring `aliases: [name]`
- **WHEN** an entity carrying neither the canonical key nor `name:` is validated
- **THEN** a `missing:` `required_field` finding is raised for that field

#### Scenario: Canonical-only vaults are unaffected

- **GIVEN** a kind with a required field that declares no aliases
- **WHEN** an entity is validated
- **THEN** the required-field check behaves exactly as before (presence is canonical-key existence)
