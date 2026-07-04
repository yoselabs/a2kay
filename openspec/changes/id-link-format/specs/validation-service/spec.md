## ADDED Requirements

### Requirement: Path and frontmatter id mismatch is a finding

The system SHALL report a finding when an entity's frontmatter `id` disagrees with the id captured from its file path (e.g. frontmatter `id: 152` in a folder that the file_pattern parses as `153`). The finding is surfaced by `validate_vault` with a reason naming both ids, at warn severity by default (ratchet posture; historical drift is not blocking), escalatable per kind via `validation_overrides`. The frontmatter id remains authoritative for identity (per graph-index); this check makes the disagreement visible rather than silently resolving it.

#### Scenario: Mismatch surfaces in validate_vault

- **GIVEN** a file with frontmatter `id: 152` whose path parses to id `153`
- **WHEN** `graph.validate_vault()` runs
- **THEN** the report includes a finding naming the frontmatter id and the path id
- **AND** the node's identity is `152` (frontmatter wins)

#### Scenario: Matching ids produce no finding

- **GIVEN** a file whose frontmatter `id` equals its path-captured id
- **WHEN** `validate_vault` runs
- **THEN** no id-mismatch finding is reported for it
