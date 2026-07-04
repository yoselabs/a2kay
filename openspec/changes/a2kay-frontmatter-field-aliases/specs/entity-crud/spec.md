# entity-crud

## ADDED Requirements

### Requirement: List summary title resolves through the kind's label field

The `list_` verb's `EntitySummary.title` SHALL be resolved through the kind's label field and its declared aliases, consistent with graph indexing, so listings of a foreign-vocabulary vault show titles rather than nulls.

#### Scenario: Aliased label appears in the summary

- **GIVEN** a kind whose label field declares `aliases: [name]`
- **WHEN** `list_` returns a summary for an entity carrying `name:` (and no canonical key)
- **THEN** the summary's title is the value of `name:`

#### Scenario: Missing under all keys yields a null title

- **GIVEN** a kind whose label field declares `aliases: [name]`
- **WHEN** `list_` returns a summary for an entity carrying neither the canonical key nor `name:`
- **THEN** the summary's title is null
