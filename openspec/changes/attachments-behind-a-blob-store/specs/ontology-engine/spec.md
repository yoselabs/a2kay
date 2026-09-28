## ADDED Requirements

### Requirement: A type may declare a storage class per attachment role

The system SHALL allow an `EntityType` to declare an optional `attachment_storage` mapping
from an attachment role to a storage class (`history` or `backup`), e.g.
`attachment_storage: {source: history}`. The declaration SHALL round-trip through the
ontology YAML exactly as other optional type properties do, and the meta-schema SHALL reject
a value other than `history` or `backup`. A role the mapping does not name, and a type with no
mapping, SHALL resolve to `backup`. The declaration applies to attachments written after it;
it never moves bytes already stored (entity-attachments).

#### Scenario: A storage declaration round-trips

- **GIVEN** a type definition carrying `attachment_storage: {source: history}`
- **WHEN** it is dumped to YAML and re-loaded
- **THEN** the loaded `EntityType` resolves role `source` to `history` and role `supporting` to `backup`

#### Scenario: An unknown storage class is rejected

- **WHEN** a type definition carries `attachment_storage: {source: cloud}`
- **THEN** meta-schema validation fails
