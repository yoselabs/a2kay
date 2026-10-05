## ADDED Requirements

### Requirement: The owner deletes files no store can read

On start, the owner SHALL delete, in the instance's derived-data directory, every DuckDB file
the previous stores left — any file whose name contains `.duckdb`, including `.wal`,
`.migrated`, `.rebuild` and `.corrupt-*` copies — and the previous audit database
`audit.sqlite` with its `-wal` and `-shm` files. A CLI reader running beside an owner SHALL NOT
delete any of them. Files set aside from the current SQLite stores (`*.sqlite.corrupt-*`) SHALL
NOT be deleted.

#### Scenario: First start after the upgrade

- **GIVEN** a derived-data directory holding `graph.duckdb`, `graph.duckdb.wal`, `search.duckdb.rebuild`, `audit.duckdb.migrated`, `runs.duckdb`, `graph.duckdb.corrupt-20260101T000000Z`, `audit.sqlite`, `audit.sqlite-wal` and `graph.sqlite.corrupt-20260101T000000Z`
- **WHEN** a2kay starts as the owner
- **THEN** every one of them is gone except `graph.sqlite.corrupt-20260101T000000Z`
- **AND** every entity is in `graph.sqlite`

#### Scenario: A reader deletes nothing

- **GIVEN** a server owns the vault and the derived-data directory holds `audit.duckdb`
- **WHEN** a CLI read verb runs beside it
- **THEN** `audit.duckdb` is still there

## MODIFIED Requirements

### Requirement: the open helper is the single connection factory for sidecar stores

Every SQLite sidecar store (graph, search, run history) SHALL acquire its SQLite connections
through one shared open helper rather than hand-rolling target normalization, parent-directory
creation, pragmas and `sqlite3.connect`. The helper SHALL open in autocommit mode with explicit
transactions, in WAL mode with `synchronous=NORMAL`, with a busy timeout, and SHALL load any
extension the store names, failing with an error that names the extension. Each store retains
its own schema and query surface; only connection acquisition and the shared failure tests
(corruption, integrity, set-aside) are common. No store opens DuckDB, and no module imports it.
The audit log is a file, not a SQLite store (audit-log).

#### Scenario: a store opens through the shared helper

- **WHEN** any sidecar store's `open` classmethod runs
- **THEN** it obtains its connections from the shared SQLite helper, in WAL mode
- **AND** it applies its own schema afterward

#### Scenario: the search store opens under a missing directory

- **WHEN** the search store is opened at a path whose parent directory does not yet exist
- **THEN** the parent directory is created and the store opens

#### Scenario: a read-only open never writes

- **WHEN** a store file is opened read-only through the helper
- **THEN** reads return the last committed state and a write fails without changing the file
