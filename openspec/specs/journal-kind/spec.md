# journal-kind Specification

## Purpose
The `journal` leaf type: one dated entry, id by date, filed under a year/month path. Creation is idempotent per date, so an agent writing to today's journal repeatedly appends to one entry rather than minting duplicates.

## Requirements

### Requirement: journal leaf type with date id and year/month path

The system SHALL register the kernel `journal` type (`shape: leaf`, `supports_statements: true`)
with `file_pattern="{parent_path}/journal/{yyyy}/{mm}/{slug}.md"`, where the entity id and
`{slug}` are the UTC date `YYYY-MM-DD`, and `{yyyy}`/`{mm}` are derived from that date at
creation and threaded as pattern args. One append-only journal stream exists per container.
Valid parents are derived from the parents whose composition includes `journal`. This deviates
from the flat `signal`/calls pattern deliberately (D4): journals get a year/month hierarchy.

#### Scenario: journal entry created for a date

- **GIVEN** project P136 exists at `Projects/136-a2kay/`
- **WHEN** `entity.create(type="journal", parent="P136", id="2026-07-14")` is called
- **THEN** the file is created at `Projects/136-a2kay/journal/2026/07/2026-07-14.md`

#### Scenario: path round-trips through reverse_match

- **GIVEN** a journal file at `Projects/136-a2kay/journal/2026/07/2026-07-14.md`
- **WHEN** the reconciler reverse-matches its path against the `journal` `file_pattern`
- **THEN** `parent_path`, `yyyy`, `mm`, and `slug` are recaptured consistently and the entity is identified as a `journal`

### Requirement: journal creation is idempotent per date

Because a journal's id is its date, creating a second journal for the same date under the same
parent SHALL fail with an id-collision error (the existing `entity_create` id-uniqueness guard).
The engine SHALL NOT silently overwrite or create a duplicate entry for a date.

#### Scenario: duplicate date rejected

- **GIVEN** a journal exists at `.../journal/2026/07/2026-07-14.md`
- **WHEN** `entity.create(type="journal", parent="P136", id="2026-07-14")` is called again
- **THEN** it fails with an id-collision error and the existing entry is left untouched

### Requirement: A journal may sit at the root

`journal` SHALL be placeable at the root (`Journals/{yyyy}/{mm}/{date}.md`) or under a container, one per date per place, with `date_precision` (enum `day | month`, default `day`).

#### Scenario: A personal day
- **WHEN** a journal for 2026-10-02 is created with no parent
- **THEN** its file is `Journals/2026/10/2026-10-02.md`

#### Scenario: Same date twice at the root
- **GIVEN** a root journal for 2026-10-02
- **WHEN** another root journal for 2026-10-02 is created
- **THEN** the existing journal is returned and no second file is written
