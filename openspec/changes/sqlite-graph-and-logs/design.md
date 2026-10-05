## Context

Main at 99904ec: `search.sqlite` shipped (sqlite-search) with the patterns this change reuses —
WAL, autocommit connections with explicit `BEGIN IMMEDIATE` transactions, `is_corruption`
(corrupt or not-a-database, never busy), a fresh-connection integrity check, `set_aside` moving
`-wal`/`-shm`, and a start-time removal of the old DuckDB file.

Still on DuckDB through the shelf's `duckdb-sidecar`: `GraphStore` (`graph.duckdb`, schema 19,
a migration ladder with two `rename_column` calls, typed `node_prop` with `num` and
`t_lo`/`t_hi` from typed-index-and-order), `AuditStore` (`audit.duckdb`) and
`RunHistoryStore` (`runs.duckdb`). `owner_lock.open_stores_or_conflict` turns DuckDB's lock
error into `OwnerConflictError`; that error is the only one-owner mechanism. `cli/verbs.main`
calls `build_components` before it knows the verb, so every CLI verb needs the lock.

## Goals / Non-Goals

**Goals:**
- No `duckdb` import outside one migration module.
- Same answers from every graph query, the same contract set (xfail q09, p06).
- An explicit one-owner lock with today's error, and CLI reads beside a running server.
- No audit or run row lost; the old files kept.

**Non-Goals:**
- Removing the `duckdb` dependency (the migration needs it for one release).
- A reader connection for the graph inside the server (its reads run on the event loop).
- Changing what the graph stores or how the indexer walks.

## Decisions

### D1. One SQLite plumbing module, `services/sqlite_sidecar.py`

`connect(target, *, extensions=(), read_only=False, timeout=10.0)` opens autocommit
(`isolation_level=None`), `check_same_thread=False`, creates the parent dir, passes `":memory:"`
through, runs each extension loader, sets `journal_mode=WAL` and `synchronous=NORMAL`.
`read_only` opens `file:…?mode=ro`. `transaction(conn, lock=)` is `BEGIN IMMEDIATE` … `COMMIT`,
`ROLLBACK` on error, and a savepoint inside an open transaction. `is_corruption`, `unreadable(path)` and `integrity_ok(path, extra=())`
move from `search/index.py`; `set_aside` moves the file with `-wal`/`-shm`. `to_text(dt)` /
`from_text(s)` are the timestamp codec (D3). Search, graph, audit and runs all open through it.
It is shaped to be lifted to a shelf package `sqlite-sidecar` beside `duckdb-sidecar` (D9).

### D2. Graph SQL: what changes

| DuckDB | SQLite |
|---|---|
| `DOUBLE`, `TIMESTAMP` | `REAL`, `TEXT` (D3) |
| `list_contains(?, col)` with a list | `col IN (SELECT value FROM json_each(?))` with a JSON array: one parameter, no placeholder ceiling |
| `starts_with(x, ?)`, `path LIKE 'p/%'` | `substr(x, 1, length(?)) = ?` (LIKE ignores ASCII case in SQLite) |
| `strpos` | `instr` |
| `TRY_CAST(id AS BIGINT)` | `CASE WHEN id GLOB '[0-9]*' AND id NOT GLOB '*[^0-9]*' THEN CAST(id AS INTEGER) END` (a bare `CAST` turns `P095` into 0) |
| `IS DISTINCT FROM` | `IS NOT` |
| `UPDATE … FROM (VALUES …) AS v(cols)` + `fetchone()` count | `WITH v AS (SELECT … FROM json_each(?)) UPDATE … FROM v, node n` + `rowcount` |
| `lower(key)` (Unicode) | a `fold` column on `node_key`, filled with Python's `str.lower` at insert and indexed; the query folds its text the same way |

Row values, `NULLS LAST`, `WITH RECURSIVE`, upserts and `UPDATE … FROM` exist in SQLite 3.33+
(Python 3.12 ships 3.45+). `transaction()` becomes a `SAVEPOINT` so an outer transaction can
wrap a whole index pass later without changing the indexer's per-entity units.

### D3. Timestamps are fixed-width ISO text, coded in one place

`to_text` writes `YYYY-MM-DD HH:MM:SS.ffffff`: aware values are converted to UTC first, naive
ones are taken as UTC already (the graph's spans are naive UTC). Fixed width makes text order
time order, so range predicates and sorts compare text. `from_text` parses it back (naive for
the graph, `tzinfo=UTC` for audit and runs). Every bound parameter goes through one
`_params` mapper in each store; every datetime read goes through `from_text`: the graph's
`when_lo`/`when_hi` columns and a `time`/`when` sort value. No reliance on `sqlite3`'s default
datetime adapter (deprecated in 3.12).

Audit timestamps were stored by DuckDB in a `TIMESTAMP` column, which converted an aware UTC
value to naive *local* time. SQLite stores UTC; the migration (D7) reads a naive DuckDB value as
local time and converts it.

### D4. No migration ladder: another schema version is a rebuild

`graph_store_schema` keeps the DDL and `SCHEMA_VERSION` (20). `migrate(conn)` creates the
schema on an empty file; on a file whose `schema_meta` names another version it drops every
table and creates the schema again. The next `changed_only` index pass finds an empty graph and
derives every entity. This replaces 19 steps of guarded `ALTER`s and both `rename_column` calls.
Cost: a full index on any schema change (seconds at 6k files, D10).

### D5. Old file removal and damage

On start, before opening, the owner deletes `graph.duckdb`, `graph.duckdb.wal` and
`graph.duckdb.rebuild` (`derived_store.remove`, which spares `*.corrupt-*`), as sqlite-search
did for search. `unreadable(graph.sqlite)` sets the file aside. `index_vault` raising
`is_corruption` at boot sets the graph aside and indexes into a fresh file; while serving,
`_rebuilt_on_drift` marks it and raises `DerivedStoreDamagedError`. DuckDB's index drift
(`is_index_drift`) and the checkpoint-on-open are gone with DuckDB.

### D6. The one-owner lock

`core/owner_lock.OwnerLock.acquire(derived_root, vault=…)` opens `owner.lock` and takes
`fcntl.flock(LOCK_EX | LOCK_NB)`; the holder writes its pid into the file (diagnostics only).
`EWOULDBLOCK` raises `OwnerConflictError` (code `owner_conflict`, the same message and hint;
`owner/daemon._classify_exit` greps for it). The kernel drops a `flock` when its holder dies, so
there is no stale-lock cleanup.

Within one process the lock is re-entrant: a registry keyed by the lock path counts holders and
releases the descriptor at zero. DuckDB behaved this way (a second open in one process
succeeded), and tests build two `Components` over one vault in one process. The descriptor is
opened close-on-exec, so a job subprocess does not inherit it.

`build_components(…)` takes the lock before touching any derived file (set-aside, old-file
removal, the audit/run migration, the index pass) and `Components.close` releases it.
`build_components(…, reader=True)` takes no lock: the graph opens read-only (`mode=ro`) and is not
migrated, the boot index pass is skipped, and `Components.owner` is `None`. `cli/verbs.main`
tries to own the vault; on `OwnerConflictError` it builds a reader, runs a read or list verb, and
refuses any other with the conflict's text. The search and audit files are
opened normally: SQLite serializes their writers, and a read verb only appends an audit row.
`serve`, `admin run_job`'s in-process job context, `migrate`, `delta` and `convert_v2` always
own (no reader path).

Rejected: a lock per store file (three locks, one rule); `fcntl.lockf` (per process, released
when *any* descriptor on the file closes — a stray `open().close()` would drop it).

### D7. Audit and run history: copy once, keep the old file

`services/legacy_duckdb.py` is the only module that imports `duckdb`, lazily, inside its one
function: `adopt(conn, legacy, table, columns, decode)`. `AuditStore.open(path, legacy=…)` and
`RunHistoryStore.open(path, legacy=…)` call it after creating their schema, when `legacy`
exists:

1. Open the DuckDB file `read_only=True` (a leftover WAL replays in memory) and count its rows.
2. If the SQLite table already holds rows: equal counts mean a previous start copied them and
   died before the rename — rename now. Unequal counts raise `LegacyMigrationError` and change
   nothing: never merge, never guess.
3. Otherwise copy every row in one `BEGIN IMMEDIATE` transaction, decoding each value
   (JSON columns to text, timestamps through D3), and compare the inserted count with the DuckDB
   count before `COMMIT`.
4. Rename `<name>.duckdb` (and `.wal`) to `<name>.duckdb.migrated` / `.duckdb.wal.migrated`.

A file DuckDB cannot open raises `LegacyMigrationError` naming the file. The scheduler, the
standalone runner and `job_status` open `runs.sqlite` and may run the copy; two processes
racing it serialize on `BEGIN IMMEDIATE` and the second finds equal counts. The import-linter
contract `only the legacy migration imports duckdb` forbids `duckdb` and `duckdb_sidecar`
everywhere else (`include_external_packages = true`).

### D8. Graph connection and threads

One connection, as before: the indexer reads back what it just wrote inside a transaction, and
`SchemaSuggestions` shares it (`GraphStore.connection()` returns the `sqlite3.Connection`).
`check_same_thread=False`; SQLite's serialized mode makes concurrent calls on one connection
safe, and the write guard keeps writes to one at a time.

### D9. Shelf: promote `sqlite-sidecar`

Four consumers now use the same pieces with the same shapes — two derived stores (search, graph)
that set aside and rebuild, two logs (audit, runs) that never do, one with two connections and an
extension. That is shape-proven, not shape-guessed (AGENTS.md §3), so D1's module becomes a shelf
package `sqlite-sidecar` beside `duckdb-sidecar`, developed in a shelf worktree on
`work/sqlite-sidecar`. a2kay keeps the local module committed until the shelf tag exists; the
repoint is the step after the tag. The owner lock is not SQLite substrate and stays local (a
primitive-shelf sighting).

### D10. Measured

On the 6,057-file scale vault, DuckDB (main) against SQLite (this change): boot to bind (cold and
warm), `find` with order and filters and total, `create`, file sizes, a CLI read while the server
runs, and `kill -9` during writes. Numbers are in tasks.md §6.

## Risks / Trade-offs

- Autocommit per statement on a cold index (~100k statements on 6k files) → measured; a
  per-pass transaction is the fix if boot regresses.
- Text timestamps compare as text → correct only at fixed width; `to_text` is the only writer
  and a test pins year < 1000 and microsecond padding.
- `json_each` in a hot `IN` → the `within` list of a text search is ≤ a few hundred uris; measured
  in `find`.
- A reader `Components` sees the owner's last commit, not its open transaction → that is the
  point; a read during a long index pass sees the graph before the pass.
- The audit copy runs once on a large log → one transaction, measured on fictional rows; the old
  file stays, so a failure loses nothing.

## Migration Plan

Ship. First start as owner: delete `graph.duckdb`, index the vault into `graph.sqlite`, copy
`audit.duckdb` and `runs.duckdb` rows and rename both to `*.duckdb.migrated`. Rollback: an older
binary finds no `graph.duckdb` and builds its own; its audit and run history start empty unless
the `*.duckdb.migrated` files are renamed back by hand.
