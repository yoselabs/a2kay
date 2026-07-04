## ADDED Requirements

### Requirement: Path and frontmatter id mismatch is a finding

The system SHALL report a finding when an entity's frontmatter `id` disagrees with the id captured from its file path (e.g. frontmatter `id: 42` in a folder that the file_pattern parses as `052`). The comparison is on the **canonical** id form, so a padding-only difference (`85` vs `085`) is **not** a mismatch — only a genuine number drift (`42` vs `52`) or a non-standard format (a letter-prefixed `P095` vs a numeric folder `095`) is reported. The finding is surfaced by `validate_vault` with a reason naming both ids, at warn severity by default (ratchet posture; historical drift is not blocking), escalatable per kind via `validation_overrides`. The **folder/path id is authoritative** for identity (per graph-index); this check makes a disagreeing frontmatter id visible for cleanup rather than silently resolving it.

#### Scenario: Genuine number drift surfaces in validate_vault

- **GIVEN** a file with frontmatter `id: 42` whose path parses to id `052`
- **WHEN** `graph.validate_vault()` runs
- **THEN** the report includes a finding naming the frontmatter id and the path id
- **AND** the node's identity is `52` (the folder wins; the frontmatter id is flagged for cleanup)

#### Scenario: Padding-only difference produces no finding

- **GIVEN** a file with frontmatter `id: 85` in a folder parsed as `085`
- **WHEN** `validate_vault` runs
- **THEN** no id-mismatch finding is reported for it (the canonical ids are equal)
