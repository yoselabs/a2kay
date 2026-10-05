## MODIFIED Requirements

### Requirement: A derived store with drifted indexes is rebuilt from the vault

When the graph store raises DuckDB's index-drift failure, or the search store raises a SQLite corruption error (a corrupt database or a file that is not a database; never a busy or locked error), a2kay SHALL NOT try to repair the file. On start, a drift hit while indexing SHALL set the graph file aside (`<file>.corrupt-<stamp>`, its WAL too) and index the whole vault into a fresh one, and a search file that fails to open as corrupt SHALL be set aside (with its `-wal` and `-shm`) and opened empty. While serving, a drift or corruption SHALL mark the store for rebuild and fail the call with `DerivedStoreDamagedError`; the next start SHALL set a marked store aside before opening it. An integrity check of the SQLite file SHALL run on a fresh connection, never on a long-lived one.

#### Scenario: Drift on start heals
- **GIVEN** a graph store whose indexing raises the index-drift failure
- **WHEN** a2kay starts
- **THEN** the old file is kept as `graph.duckdb.corrupt-<stamp>` and every entity is readable from the rebuilt store

#### Scenario: Drift while serving asks for a restart
- **WHEN** an index update raises the index-drift failure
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
