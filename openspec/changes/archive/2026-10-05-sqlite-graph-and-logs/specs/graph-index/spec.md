## MODIFIED Requirements

### Requirement: Graph index persists as DuckDB sidecar

The system SHALL maintain a derived graph index in a SQLite sidecar file (WAL mode) at `$A2KIT_CONFIG_HOME/a2kay/<instance>/graph.sqlite`. The index is derived from vault frontmatter and body parse; it is fully rebuildable from files via `admin.reindex`. No graph data is canonical — files always are. Typed values are stored so that their order is kept: a number as `REAL`, a time as fixed-width ISO 8601 text in UTC, and a time read back from the store is a `datetime` again.

#### Scenario: Index rebuilt from vault

- **WHEN** the SQLite sidecar is deleted and `admin.reindex()` is called
- **THEN** the graph index is rebuilt by scanning the vault
- **AND** subsequent `graph.backlinks` calls return the same results as before deletion

#### Scenario: A time sort reads back a datetime

- **GIVEN** tasks with `due` 2026-07-01 and 2026-07-15
- **WHEN** a page is sorted by `due`
- **THEN** each row's sort value is a `datetime`, in time order

### Requirement: Upgrading the graph re-derives every entity once

A graph file written under another schema version SHALL be emptied when the store opens and
re-derived from the vault by the next index pass, so nothing stored under an old shape survives
an upgrade. There is no in-place migration of graph data.

#### Scenario: Old edge names are gone after upgrade

- **GIVEN** a graph file holding `has_statement` and `supported_by` edges under an older schema version
- **WHEN** the store opens at the current schema version and the vault is indexed incrementally
- **THEN** no `has_statement` or `supported_by` edge remains

#### Scenario: Another schema version is rebuilt

- **GIVEN** a graph file whose schema version is not the current one
- **WHEN** a2kay starts
- **THEN** every entity of the vault is in the graph and the schema version is the current one

### Requirement: A derived store with drifted indexes is rebuilt from the vault

When the graph store or the search store raises a SQLite corruption error (a corrupt database or a file that is not a database; never a busy or locked error), a2kay SHALL NOT try to repair the file. On start, a graph or search file that SQLite cannot read SHALL be set aside (`<file>.corrupt-<stamp>`, with its `-wal` and `-shm`) and opened empty, and corruption hit while indexing the graph SHALL set the graph file aside and index the whole vault into a fresh one. While serving, corruption SHALL mark the store for rebuild and fail the call with `DerivedStoreDamagedError`; the next start SHALL set a marked store aside before opening it. An integrity check of a SQLite file SHALL run on a fresh connection, never on a long-lived one.

#### Scenario: Drift on start heals
- **GIVEN** a graph store whose indexing raises a SQLite corruption error
- **WHEN** a2kay starts
- **THEN** the old file is kept as `graph.sqlite.corrupt-<stamp>` and every entity is readable from the rebuilt store

#### Scenario: Drift while serving asks for a restart
- **WHEN** a graph index update raises a SQLite corruption error
- **THEN** the call fails with `DerivedStoreDamagedError`, and the next start rebuilds that store

#### Scenario: A corrupt search file while serving asks for a restart
- **WHEN** a search index update raises a SQLite corruption error
- **THEN** the call fails with `DerivedStoreDamagedError` and the search file is marked for rebuild

#### Scenario: A locked search file is not damage
- **WHEN** a search index update raises `database is locked`
- **THEN** the error propagates as it is and the search file is not marked

#### Scenario: A corrupt search file on start is set aside
- **GIVEN** a `search.sqlite` that is not a database
- **WHEN** a2kay starts
- **THEN** the file is kept as `search.sqlite.corrupt-<stamp>` and a fresh index is opened cold

#### Scenario: A graph file that is not a database is set aside on start
- **GIVEN** a `graph.sqlite` that is not a database
- **WHEN** a2kay starts
- **THEN** the file is kept as `graph.sqlite.corrupt-<stamp>` and every entity is readable from the rebuilt store

## ADDED Requirements

### Requirement: The old DuckDB graph file is removed on start

On start, the owner SHALL remove a `graph.duckdb` left in the derived-data directory by the
previous store, with its `.wal` and `.rebuild` files, and SHALL NOT remove files set aside for a
post-mortem (`*.corrupt-*`). The SQLite graph SHALL then be built from the vault by the normal
start-up index pass.

#### Scenario: First start after the upgrade
- **GIVEN** a derived-data directory holding `graph.duckdb`, `graph.duckdb.wal`, `graph.duckdb.rebuild` and `graph.duckdb.corrupt-20260101T000000Z`
- **WHEN** a2kay starts
- **THEN** the first three are gone, the `.corrupt-*` file remains, and every entity is in `graph.sqlite`
