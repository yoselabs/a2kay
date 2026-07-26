## MODIFIED Requirements

### Requirement: Unlinked inbox files are surfaced for triage

The system SHALL surface unlinked inbox files on two agent-facing paths, so the drop
directory cannot silently rot into a second forgotten inbox:

- `meta.intro` SHALL offer an `inbox` section listing the unlinked inbox files, so a new
  session can proactively ask the user to classify what arrived. Each listed file SHALL
  carry the `origin_path` it was adopted from, so the section is a receipt the owner can
  cross-reference against the drop folder to know what has been captured and is safe to
  delete. When an adopted file recorded no origin (older adoptions), `origin_path` SHALL
  be null rather than an error.
- `graph.validate_vault` SHALL report one finding per unlinked inbox file, so the condition
  is checkable rather than merely prompted.

#### Scenario: intro surfaces newly arrived files

- **GIVEN** three adopted inbox files with `status: unlinked`
- **WHEN** `meta.intro` is called requesting the `inbox` section
- **THEN** the response lists all three with their names and media types

#### Scenario: intro pairs each file with the path it was adopted from

- **GIVEN** an adopted inbox file recording an `origin_path`
- **WHEN** `meta.intro` is called requesting the `inbox` section
- **THEN** the listed file carries that `origin_path`

#### Scenario: validate_vault reports unlinked inbox files

- **GIVEN** an inbox file with `status: unlinked`
- **WHEN** `graph.validate_vault` runs
- **THEN** the report contains a finding for it
- **AND** the report's summary counts that finding

#### Scenario: A triaged file stops nagging

- **GIVEN** an inbox file whose `status` is no longer `unlinked`
- **WHEN** `meta.intro` and `graph.validate_vault` run
- **THEN** neither surfaces it
