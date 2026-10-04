## ADDED Requirements

### Requirement: A property value has one text spelling whatever YAML loaded it as

The indexer SHALL project a frontmatter scalar into `node_prop` in one text spelling per value,
whatever Python type YAML loaded it as: a boolean as `true`/`false`; an unquoted date as
`YYYY-MM-DD`; a UTC timestamp in the form a2kay writes `created`/`updated`; any other timestamp
as ISO 8601 with its offset; a string or number as its trimmed text. A date or timestamp SHALL
NOT be dropped because it is not a string. The same rule SHALL apply to each element of a list
field and to a declared default recorded for an omitted field.

#### Scenario: An unquoted date is queryable

- **GIVEN** an entity whose frontmatter has `due: 2026-09-01` unquoted
- **WHEN** the vault is indexed
- **THEN** `query(where={"due": "2026-09-01"})` returns it

#### Scenario: A timestamp keeps its offset

- **GIVEN** an entity with `seen: 2026-09-01T10:00:00Z` and `met: 2026-09-01T10:00:00+03:00`
- **WHEN** the vault is indexed
- **THEN** `query(where={"seen": "2026-09-01T10:00:00Z"})` and
  `query(where={"met": "2026-09-01T10:00:00+03:00"})` both return it

#### Scenario: A date inside a list is a member

- **GIVEN** an entity with `happened: [2026-01-02]`
- **WHEN** the vault is indexed
- **THEN** `query(where={"happened": "2026-01-02"})` returns it

#### Scenario: Booleans are spelled as YAML writes them

- **GIVEN** an entity with `done: true` and a kind whose `pinned` field defaults to `false`
- **WHEN** the vault is indexed
- **THEN** `query(where={"done": "true"})` and `query(where={"pinned": "false"})` return it
