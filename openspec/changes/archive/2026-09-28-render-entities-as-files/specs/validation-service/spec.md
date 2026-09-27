## ADDED Requirements

### Requirement: Two files in one folder may not share a position

`validate_vault` SHALL report two entity files in the same folder whose `{n}` captures
are equal as `duplicate_position`, at warn severity. It SHALL NOT block a write or a sync:
it is a naming problem, and both entities remain readable by their ids.

#### Scenario: A hand-made clash is reported

- **GIVEN** `decisions/0003-a.md` and `decisions/0003-b.md` in one project
- **WHEN** the vault is validated
- **THEN** both files are reported as `duplicate_position`, and neither is blocked
