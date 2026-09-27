## ADDED Requirements

### Requirement: A dropped file is quarantined as a dropped_file

A file adopted from the drop folder SHALL become a `dropped_file` entity (`status: unlinked`)
placed by that kind's `file_pattern` (`Drops/{slug}.md` in the kernel pack). The surfaces
that report unlinked drops SHALL read the folder from the kind's pattern and SHALL report
nothing when `dropped_file` is not registered.

#### Scenario: Adoption lands where the kind says

- **GIVEN** the kernel pack and a settled `report.pdf` in the drop folder
- **WHEN** the adopt sweep runs
- **THEN** `Drops/report.md` exists as a `dropped_file` with `status: unlinked`, carrying `report.pdf`

#### Scenario: No kind, no nag

- **GIVEN** a vault whose ontology has no `dropped_file`
- **WHEN** `intro` runs and the vault is validated
- **THEN** neither reports unlinked drops
