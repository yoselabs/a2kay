## MODIFIED Requirements

### Requirement: Dates come out of extra and created from the K history

Step `dates` SHALL read a K value from the K file's own frontmatter first, then from
`extra.k_frontmatter`. It SHALL propose `created` as the earlier of the first commit that added
the entity's `k_source` in the K repository (following renames; a folder takes its earliest
file) and the K `created`, when that moves `created` by more than a day. It SHALL never propose
a `created` later than the entity's `updated`, and SHALL propose `updated` for an entity whose
`created` is later. It SHALL fill an empty declared date: decision `date` from `decided`,
`date`, `created` or a body `Date:` line; signal `date` from `observed`, `date_observed`,
`date`; capture `arrived_at` from `created`, `date`, else the K add date, else, for a K file
with no history, the file's birth time; call `recorded_at` from `recorded_at`, `date`, else
the date its id starts with; journal `date` from the id. A capture whose `arrived_at` is the day
of its K add commit SHALL take a K `created` or `date` more than a day earlier.

#### Scenario: created comes from the K add commit

- **GIVEN** a K file first committed on 2026-03-14 and an entity from it created 2026-09-30
- **THEN** the lift proposes `created = 2026-03-14`

#### Scenario: A decision's date comes from decided

- **GIVEN** a decision with no `date` and `k_frontmatter.decided: 2026-07-02`
- **THEN** the lift proposes `date: 2026-07-02`

#### Scenario: created comes from the K file when extra lost it

- **GIVEN** a K file whose frontmatter says `created: 2026-05-09`, added in a bulk commit on
  2026-07-14, and an entity from it whose `extra.k_frontmatter` has no `created`
- **THEN** the lift proposes `created = 2026-05-09` and decision `date: 2026-05-09`

#### Scenario: An arrival at a bulk commit's day takes the earlier K date

- **GIVEN** a capture with `arrived_at: 2026-07-14`, its K file added on 2026-07-14 and saying
  `created: 2026-05-24`
- **THEN** the lift proposes `arrived_at: 2026-05-24`

#### Scenario: A capture with no K history arrives when its file was born

- **GIVEN** a capture from the ignored K file `Untitled 15.md`, born 2026-04-28
- **THEN** the lift proposes `arrived_at: 2026-04-28`

#### Scenario: A call takes the date its id starts with

- **GIVEN** call `2026-03-10_11-57-39_transcript` with no `recorded_at` and no K date
- **THEN** the lift proposes `recorded_at: 2026-03-10`

#### Scenario: created is never after updated

- **GIVEN** an entity with no K source, `created` later than its `updated`
- **THEN** the lift proposes `created` equal to its `updated`
