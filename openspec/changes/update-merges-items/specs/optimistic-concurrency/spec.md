## ADDED Requirements

### Requirement: An update carries the version it read

`update` SHALL require `version`, the token `read` returned. When the entity's current version
differs, the system SHALL refuse the write and the error SHALL carry the current entity and its
version.

#### Scenario: A stale update is refused with the current content

- **GIVEN** an agent read person/42 at version `a1b2`, and the entity has since changed
- **WHEN** it updates with `version: a1b2`
- **THEN** the write is refused, and the error carries the current fields and the new version

#### Scenario: An update without a version is refused

- **WHEN** `update` is called without `version`
- **THEN** it fails with `invalid_argument` naming `version`
