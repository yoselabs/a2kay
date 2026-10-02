## ADDED Requirements

### Requirement: A journal may sit at the root

`journal` SHALL be placeable at the root (`Journals/{yyyy}/{mm}/{date}.md`) or under a container, one per date per place, with `date_precision` (enum `day | month`, default `day`).

#### Scenario: A personal day
- **WHEN** a journal for 2026-10-02 is created with no parent
- **THEN** its file is `Journals/2026/10/2026-10-02.md`

#### Scenario: Same date twice at the root
- **GIVEN** a root journal for 2026-10-02
- **WHEN** another root journal for 2026-10-02 is created
- **THEN** the existing journal is returned and no second file is written
