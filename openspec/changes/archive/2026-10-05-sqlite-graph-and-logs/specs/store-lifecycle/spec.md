## MODIFIED Requirements

### Requirement: sidecar stores support an in-memory target

Opening a sidecar store with the target `":memory:"` SHALL open an in-memory SQLite connection
and SHALL NOT touch the filesystem, so tests and ephemeral uses never create files.

#### Scenario: in-memory target touches no filesystem path

- **WHEN** a sidecar store is opened with `":memory:"`
- **THEN** an in-memory connection is returned
- **AND** no directory is created for it

### Requirement: the open helper is the single connection factory for sidecar stores

Every sidecar store (graph, search, audit, run history) SHALL acquire its SQLite connections
through one shared open helper rather than hand-rolling target normalization, parent-directory
creation, pragmas and `sqlite3.connect`. The helper SHALL open in autocommit mode with explicit
transactions, in WAL mode with `synchronous=NORMAL`, with a busy timeout, and SHALL load any
extension the store names, failing with an error that names the extension. Each store retains
its own schema and query surface; only connection acquisition and the shared failure tests
(corruption, integrity, set-aside) are common. No sidecar store opens DuckDB.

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
