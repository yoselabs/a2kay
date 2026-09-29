## ADDED Requirements

### Requirement: A type may declare what to keep per attachment role

The system SHALL allow an `EntityType` to declare optional attachment roles, each of which may
carry `keep` (`all_versions` or `latest`), e.g.
`attachment_roles: {source: {keep: all_versions}}`. The declaration SHALL round-trip through
the ontology YAML exactly as other optional type properties do, and the meta-schema SHALL
reject a `keep` value other than `all_versions` or `latest`. A role the type does not declare,
a declared role without `keep`, and a type with no roles SHALL resolve to the file-type
default (entity-attachments): text files `all_versions`, every other file `latest`. The
declaration applies to attachments written after it; it never moves bytes already stored
(entity-attachments).

#### Scenario: A keep declaration round-trips

- **GIVEN** a type definition carrying `attachment_roles: {source: {keep: all_versions}}`
- **WHEN** it is dumped to YAML and re-loaded
- **THEN** the loaded `EntityType` resolves role `source` to `all_versions`
- **AND** an undeclared role `supporting` resolves to the file-type default

#### Scenario: An unknown keep value is rejected

- **WHEN** a type definition carries `attachment_roles: {source: {keep: cloud}}`
- **THEN** meta-schema validation fails
