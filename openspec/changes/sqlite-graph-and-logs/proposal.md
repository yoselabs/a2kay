## Why

The search index moved to SQLite (sqlite-search) and three DuckDB files remain: `graph.duckdb`,
`audit.duckdb` and `runs.duckdb`. They carry the costs sqlite-search removed for search:

- DuckDB's lock is process-exclusive, so no second process can read the graph. `a2kay graph
  doctor` or `a2kay admin locate` refuse while a server runs, although they only read.
- The one-owner rule is a side effect of that lock, not a stated mechanism: the vault is "owned"
  by whoever opened `graph.duckdb` first.
- The graph needs workarounds for DuckDB's ART indexes: the WAL-replay drift
  (duckdb/duckdb#26106) that forces a checkpoint on every open and a set-aside path, and the
  `rename_column` dance a migration needs because DuckDB refuses `ALTER` on an indexed table.
- Two storage engines ship for one product, and the DuckDB wheel is the largest native
  dependency a2kay has.

Alex approved dropping DuckDB once search had shipped (bead a2kay-atr).

## What Changes

- The graph is `graph.sqlite`: stdlib `sqlite3`, WAL, one connection, the same schema with
  SQLite types (`REAL` for `num`, fixed-width ISO text for `t_lo`, `t_hi`, `when_lo`,
  `when_hi`). Datetimes are formatted on the way in and parsed on the way out in one place.
  Every query keeps its results: typed `where`, `sort` with NULLs last, the keyset cursor,
  facets, child counts, binding.
- No migration ladder. The graph is derived: a file with another `SCHEMA_VERSION` is emptied and
  re-derived from the vault. On first start the old `graph.duckdb` (with `.wal`, `.rebuild`) is
  deleted; `*.corrupt-*` copies are kept.
- Graph damage is SQLite corruption (corrupt or not-a-database, never busy or locked), handled as
  search's is: a file that cannot be read on start is set aside and rebuilt; damage found while
  serving marks it and raises `DerivedStoreDamagedError`.
- The one-owner rule is an explicit lock: `owner.lock` in the instance's derived-data dir,
  held with `flock` for the owner's lifetime. A second owner refuses with `OwnerConflictError`
  (code `owner_conflict`), as today. The kernel releases it when the process dies, so `kill -9`
  leaves no stale lock.
- A CLI read verb runs while another process owns the vault: it opens the graph read-only, skips
  the boot index pass, and reads the last committed state. A CLI write verb still refuses.
- The audit log and run history are `audit.sqlite` and `runs.sqlite`. They are not derived, so
  their rows are migrated: the first open copies every row of an existing `.duckdb` file in one
  transaction, checks the counts, and renames the old file to `*.duckdb.migrated` (never
  deleted). Timestamps are stored as UTC ISO text and read back as UTC-aware datetimes.
- That migration is the only code that still imports `duckdb`, in one module, enforced by an
  import-linter contract. The `duckdb-sidecar` shelf dependency is dropped; `duckdb` stays only
  for the migration and is removed in a later release.
- The SQLite plumbing the four stores share (open with WAL, the writer transaction, the
  corruption test, the fresh-connection integrity check, set-aside with `-wal`/`-shm`, the
  timestamp codec) is one module, the candidate for a shelf `sqlite-sidecar` package.

## Capabilities

### New Capabilities

### Modified Capabilities

- `graph-index`: the store file and engine, the schema-version rule (rebuild, no ladder), damage
  handling, the old file's removal.
- `store-lifecycle`: one SQLite open helper for every sidecar; DuckDB is no longer opened.
- `audit-log`: the store file and engine, UTC timestamps, the one-time row migration.
- `job-runtime`: run history is `runs.sqlite`, migrated the same way.
- `serve-single-owner`: the one-owner rule is a lock file; read verbs from the CLI run beside
  the owner.
- `vault-layout`: the derived files listed.
- `job-spoke`: writes serialize at the store handles, not "the DuckDB handle".

## Impact

- Code: `services/graph_store.py`, `graph_store_schema.py`, `audit_store.py`,
  `jobs/history.py`, `derived_store.py`, `indexes.py`, `schema_suggestions.py`,
  `search/index.py` (moves its plumbing out), new `services/sqlite_sidecar.py` and
  `services/legacy_duckdb.py`, `core/owner_lock.py`, `core/layout.py`, `app.py`,
  `cli/verbs.py`, docstrings naming DuckDB.
- Dependencies: `duckdb-sidecar` removed; `duckdb` kept for the migration only.
- Data: every instance rebuilds its graph once on first start (derived). Audit and run rows are
  copied, and the old files stay beside the new ones as `*.duckdb.migrated`.
- Not in scope: removing `duckdb` (follow-up release), promoting the owner lock to the shelf, a
  read-only search open.
