# validation-service

## ADDED Requirements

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
