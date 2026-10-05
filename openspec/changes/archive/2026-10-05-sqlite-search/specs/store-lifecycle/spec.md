## MODIFIED Requirements

### Requirement: sidecar stores support an in-memory target

Opening a sidecar store with the target `":memory:"` SHALL open an in-memory connection (DuckDB for
the DuckDB stores, SQLite for the search store) and SHALL NOT touch the filesystem, so tests and
ephemeral uses never create files.

#### Scenario: in-memory target touches no filesystem path

- **WHEN** a sidecar store is opened with `":memory:"`
- **THEN** an in-memory connection is returned
- **AND** no directory is created for it

### Requirement: the open helper is the single connection factory for sidecar stores

Every DuckDB sidecar store SHALL acquire its connection through the shared
`a2kay.core.duckdb_sidecar.connect` helper rather than hand-rolling target normalization, parent-
directory creation, and `duckdb.connect`. Each store retains its own schema, migrations, and query
surface; only connection acquisition is shared. The search store is SQLite, not DuckDB: it opens its
own writer and reader connections (WAL, `sqlite-vec` loaded) and SHALL give the same guarantees —
the parent directory created, `":memory:"` touching no file.

#### Scenario: a store opens through the shared helper

- **WHEN** any DuckDB sidecar store's `open` classmethod runs
- **THEN** it obtains its connection from `duckdb_sidecar.connect`
- **AND** it applies its own schema/migration afterward

#### Scenario: the search store opens under a missing directory

- **WHEN** the search store is opened at a path whose parent directory does not yet exist
- **THEN** the parent directory is created and the store opens
