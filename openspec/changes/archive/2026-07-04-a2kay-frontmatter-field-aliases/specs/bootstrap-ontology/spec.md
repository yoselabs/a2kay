# bootstrap-ontology

## ADDED Requirements

### Requirement: Shipped kinds alias the legacy `name` key onto their label field

The bootstrap kinds SHALL declare `aliases: [name]` on their human-label field so an existing knowledge base authored with `name:` imports with titles intact and without spurious required-field findings. The alias goes on each kind's actual label field: `title` for the title-bearing kinds and `display_name` for the kinds that carry one.

#### Scenario: Title-bearing kinds alias title ← name

- **WHEN** the bootstrap ontology is installed
- **THEN** the `note`, `artifact`, `raw_signal`, `timeline`, `scoping_doc`, `adr`, `research`, and `project` kinds each declare `aliases: [name]` on their `title` field

#### Scenario: display_name-bearing kinds alias display_name ← name

- **WHEN** the bootstrap ontology is installed
- **THEN** the `person` and `profile` kinds each declare `aliases: [name]` on their `display_name` field

#### Scenario: An existing KB imports cleanly

- **GIVEN** a bootstrap-configured vault
- **WHEN** an entity authored with `name:` as its label is indexed and validated
- **THEN** it indexes with a non-null title and raises no `missing:` required-field finding for its label
