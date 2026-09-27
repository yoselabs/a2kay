## ADDED Requirements

### Requirement: A link is written as a wikilink

A value of a link field (top-level or inside an inline item) that is not written `[[target]]`
SHALL produce a `link_format` finding. `link_format` SHALL block a write.

#### Scenario: A bare evidence value is refused

- **GIVEN** a person whose `statements` item has `evidence: ["acme-contract"]`
- **WHEN** the person is written
- **THEN** the write is refused with a `link_format` finding naming `[[acme-contract]]`

### Requirement: A link points at a kind its field accepts

A link field value that resolves to an entity whose kind the field does not accept SHALL produce
a `link_target` finding, which SHALL block a write. A value that resolves to nothing SHALL NOT
produce one: a forward reference is allowed.

#### Scenario: A link to the wrong kind is refused

- **GIVEN** `person.employer: list[link[company]]` and an existing call `intro-call`
- **WHEN** a person is written with `employer: ["[[intro-call]]"]`
- **THEN** the write is refused with a `link_target` finding

#### Scenario: A link to a missing entity is allowed

- **WHEN** a person is written with `employer: ["[[future-co]]"]` and no such entity exists
- **THEN** no `link_target` finding is produced
