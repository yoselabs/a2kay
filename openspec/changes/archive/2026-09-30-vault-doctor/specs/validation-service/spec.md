## ADDED Requirements

### Requirement: The doctor lints every file with the write rules

The system SHALL provide a CLI verb `graph.doctor`, also run as `a2kay doctor`, that reads every
indexable file from disk and reports, in one `ValidateVaultReport`:

- everything `graph.validate_vault` reports;
- for each file that is an entity, every finding `validate_entity` gives it, with the severity a
  write would apply and a reason naming the entity;
- a `frontmatter_parse` finding, at block severity, for each file whose frontmatter does not parse.

It SHALL write nothing. `a2kay doctor` SHALL exit 1 when the report holds a broken link or any
finding at `warn` or `block`, and 0 otherwise; `info` findings do not fail it.

#### Scenario: A hand edit that breaks a write rule is found

- **GIVEN** a project file edited on disk so that a required field is missing
- **WHEN** `a2kay doctor` runs
- **THEN** the report holds a `required_field` finding naming that project
- **AND** the command exits 1

#### Scenario: An unparseable file is found

- **GIVEN** a file under `Projects/` whose frontmatter is not valid YAML
- **WHEN** `a2kay doctor` runs
- **THEN** the report holds a `frontmatter_parse` finding at block severity naming the path

#### Scenario: A clean vault passes

- **GIVEN** a vault whose files all satisfy the write rules
- **WHEN** `a2kay doctor` runs
- **THEN** it exits 0
