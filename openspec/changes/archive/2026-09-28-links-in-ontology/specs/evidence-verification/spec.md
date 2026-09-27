## MODIFIED Requirements

### Requirement: Only statements with no resolved evidence are candidates

The system SHALL treat a statement as **open** — and therefore a candidate for evidence
matching — only when none of its `evidence` edges is bound to an entity whose `strength` is
above `asserted`. A statement that already carries such evidence SHALL NOT be proposed against:
the strongest evidence decides how well a claim is backed, so more evidence changes nothing the
queue exists for.

#### Scenario: A statement with no evidence is open

- **GIVEN** a statement with no `evidence`
- **WHEN** open statements are collected
- **THEN** it is included

#### Scenario: A statement that already has evidence is not open

- **GIVEN** a statement whose `evidence` is bound to an artifact with strength `documented`
- **WHEN** open statements are collected
- **THEN** it is excluded

### Requirement: A proposal never attaches evidence or changes basis

The system SHALL persist a match as a **proposal** only. It SHALL NOT write the statement's
`evidence` list, at any score. Silently treating a fuzzy match as evidence is what the proposal
queue exists to prevent.

#### Scenario: Matching leaves the vault untouched

- **GIVEN** an open statement and an arriving evidence entity that matches it
- **WHEN** matching runs
- **THEN** a proposal is persisted
- **AND** the subject entity's `statements` frontmatter is unchanged
- **AND** the statement is still open
