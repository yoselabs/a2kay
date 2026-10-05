## Why

sqlite-graph-and-logs left two things behind for one release: a `duckdb` dependency kept only to
move old `audit.duckdb` and `runs.duckdb` rows into SQLite (`services/legacy_duckdb.py`, bead
a2kay-qmt), and an audit log in a SQLite file. Alex decided, for a cleaner codebase:

- The old DuckDB rows are not worth a migration. Drop the module and the dependency now.
- The audit log is a log: one line per call, appended, read back by two small readers. A
  database with a schema, indexes and a WAL buys nothing a JSON-lines file does not.
- Run history stays in SQLite: `job_status` and the scheduler query it by job name.

## What Changes

- **BREAKING** No DuckDB migration. `services/legacy_duckdb.py`, its tests, the `legacy=`
  parameters, the `layout.legacy_*_db` paths, the import-linter DuckDB contract and the `duckdb`
  dependency are removed. Old audit and run rows in `*.duckdb` files are not carried over.
- On start the owner deletes every DuckDB leftover in the instance's derived-data directory —
  `*.duckdb`, `*.duckdb.wal`, `*.duckdb.migrated`, `*.duckdb.rebuild`, `*.duckdb.corrupt-*` — and
  the old `audit.sqlite` with its `-wal`/`-shm`. Nothing can read them any more.
- **BREAKING** The audit log is `audit.jsonl` in the instance's derived-data directory: one JSON
  object per line per verb call, with the same fields as today's row. It rotates by size: at
  5 MiB the file becomes `audit.jsonl.1`, older ones shift up, and `audit.jsonl.4` is the oldest
  kept (five files, at most about 25 MiB). The `AuditStore` SQLite schema is removed.
- Only the owner process appends. A CLI read verb that runs beside an owner reads the log but
  writes no line for its own call.
- The two readers keep working over the retained files: `feedback`'s recent-activity trail and
  `a2kay admin audit-log`, which gains `--since`/`--until`.
- `runs.sqlite` stays SQLite through the local sqlite sidecar module.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `audit-log`: storage is rotated JSON lines; owner-only writer; unreadable lines are skipped;
  the DuckDB migration and the version-1 rows are gone; the CLI read takes a time window.
- `store-lifecycle`: the audit log is no longer a SQLite sidecar; the owner deletes DuckDB and
  `audit.sqlite` leftovers on start.
- `graph-index`, `vault-search`: their per-store "old DuckDB file is removed" requirements are
  folded into the one store-lifecycle sweep, which also deletes `*.corrupt-*` copies.
- `job-runtime`: no `runs.duckdb` migration.
- `vault-layout`: the derived-data list names `audit.jsonl`.
- `feedback-loop`: the trail reads the tail of the audit file.
- `serve-single-owner`: a CLI read verb beside an owner appends no audit line.

## Impact

- Code: `services/audit_store.py` (rewritten), `services/legacy_duckdb.py` (deleted),
  `services/jobs/history.py`, `services/derived_store.py`, `core/layout.py`, `app.py`,
  `routers/admin.py`, `services/feedback_store.py`, the jobs runner and scheduler.
- Dependencies: `duckdb` removed (`uv.lock`), the import-linter DuckDB contract removed.
- Data: an existing `audit.sqlite`, `audit.duckdb`, `runs.duckdb` and every other DuckDB file in
  the derived-data directory are deleted on the first owner start. Audit history starts empty.
