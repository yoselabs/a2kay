## ADDED Requirements

### Requirement: One named unit is what gets validated

The system SHALL validate a single named unit carrying `type`, `frontmatter`, `body` and an optional `uri`, and `validate_entity`, `validate_refs` and `validate_vault` SHALL all take it. A markdown file and an MCP payload SHALL produce the same unit: the file is one way to obtain it, never a separate path.

`uri` SHALL be optional, because an entity is validated on the write path *before* it has been written and therefore before it has an address. `validate_refs` SHALL refuse a unit with no `uri`, since a broken-reference finding names the source it was found in.

The markdown parse result SHALL NOT carry a type. Which type a frontmatter+body pair belongs to is answerable only from the path and the registered schemas, so naming the type is a separate step taken by whoever knows it.

#### Scenario: A payload is validated before it is written

- **GIVEN** a frontmatter+body payload arriving over MCP for a type, with no uri
- **WHEN** it is validated
- **THEN** the schema checks run and no uri is required

#### Scenario: A parsed file becomes the same unit

- **GIVEN** a markdown file parsed into frontmatter and body, and the type inferred from its path
- **WHEN** the two are combined into the validated unit
- **THEN** it is the same shape the MCP payload produced, and the same checks apply

#### Scenario: Reference checks need a written entity

- **GIVEN** a unit with a body containing an unresolved `[[link]]` and no uri
- **WHEN** reference validation is attempted
- **THEN** it is refused with an error naming the missing uri

#### Scenario: Whole-vault validation walks one iterable

- **GIVEN** a vault walk producing units, some with uris and some without
- **WHEN** `validate_vault` runs
- **THEN** every unit gets the schema checks, and only those with a uri get the reference checks
