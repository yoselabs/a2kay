# bootstrap-ontology

## ADDED Requirements

### Requirement: Every shipped kind declares a when_to_use trigger

Each of the 10 bootstrap kinds SHALL declare a non-empty `when_to_use` trigger — a one-line description of when an agent should reach for that kind — so the shipped ontology passes the meta-schema's `when_to_use` requirement and `intro` can present a kind menu.

#### Scenario: All shipped kinds carry a when_to_use trigger

- **WHEN** a fresh a2kay instance is initialized
- **THEN** every one of the 10 shipped kinds has a non-empty `when_to_use` string
- **AND** the shipped ontology loads clean (no missing-`when_to_use` finding)

## MODIFIED Requirements

### Requirement: Person kind sits in People

The system SHALL register the `person` kind with: `file_pattern="People/{slug}.md"`, optional `allowed_relations` to `profile` (1:0..1).

#### Scenario: Person creation lands under People

- **WHEN** `entity.create(kind="person", slug="morgan", frontmatter={"title": "Morgan"})` is called
- **THEN** the file is created at `People/morgan.md`

## REMOVED Requirements

### Requirement: Shipped kinds alias the legacy `name` key onto their label field

**Reason**: The `name` alias existed to import the legacy K corpus, a premise A2K rejects. Every kind now uses the single canonical label field `title` (`person`/`profile` rename `display_name`→`title`); no `name` alias is shipped.

**Migration**: None — A2K authors entities with `title`.
