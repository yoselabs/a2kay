## 1. Shared SQLite plumbing (tests first)

- [x] 1.1 Tests: `connect` creates the parent dir, `:memory:` creates nothing, WAL is on, an extension loader failure raises naming it, `read_only` refuses a write; `to_text`/`from_text` round-trip naive and aware values, pad year < 1000 and microseconds, and sort as time; `is_corruption`, `unreadable`, `integrity_ok`, `set_aside` (moves `-wal`/`-shm`)
- [x] 1.2 `services/sqlite_sidecar.py`; `search/index.py` opens through it (its tests unchanged and green)

## 2. Graph on SQLite (tests first)

- [x] 2.1 Port the graph store tests off `duckdb.connect`: another schema version is emptied and re-derived; `max_numeric_id` ignores `P095`; `nodes_named`/`nodes_prefixed` fold non-ASCII case; `within` with 2,000 uris; a `time` sort value is a `datetime`; keyset resume on a time sort
- [x] 2.2 Port `graph_store.py` and `graph_store_schema.py` (D2-D4); `GraphStore.open(path, read_only=…)`; `SchemaSuggestions` on `sqlite3.Connection`
- [x] 2.3 Tests: start removes `graph.duckdb`/`.wal`/`.rebuild` and keeps `.corrupt-*`; a non-database `graph.sqlite` is set aside on start; corruption while indexing on start rebuilds; corruption while serving marks and raises `DerivedStoreDamagedError`
- [x] 2.4 `layout.graph_db = graph.sqlite`, `legacy_graph_db`; `app.build_components` and `indexes._rebuilt_on_drift` on `is_corruption`; drop `activity_db`

## 3. The owner lock (tests first)

- [x] 3.1 Tests: a child process holding the lock makes `build_components` refuse with `owner_conflict`; a killed child's lock is free; one process may build twice; `close` releases; a job subprocess does not inherit the descriptor
- [x] 3.2 Tests: with an owner running, `a2kay graph doctor` and `a2kay admin locate` succeed from the CLI, `a2kay entity create` refuses and writes nothing
- [x] 3.3 `core/owner_lock.OwnerLock`; `build_components(reader=…)`, reader `Components`; `cli/verbs.main` gate

## 4. Audit and run history (tests first)

- [x] 4.1 Tests on fictional rows: DuckDB → SQLite copy with counts, `ts` instants and JSON args preserved, `*.duckdb.migrated` kept; equal counts finish the rename; unequal counts refuse and change nothing; a non-DuckDB file refuses naming it; a `.wal` left over migrates
- [x] 4.2 Test: `since`/`until` compare in time order; `ts` and run times read back UTC-aware
- [x] 4.3 `services/legacy_duckdb.py`; `AuditStore`, `RunHistoryStore` on SQLite with `legacy=`; layout `audit_db`/`runs_db` → `.sqlite`

## 5. DuckDB out

- [x] 5.1 import-linter: only `a2kay.services.legacy_duckdb` imports `duckdb`
- [x] 5.2 Remove `duckdb-sidecar` from dependencies and sources; docstrings and comments naming DuckDB stores
- [x] 5.3 `tests/contracts`: same passed/xfail set (xfail q09, p06)
- [x] 5.4 `make check` green over the whole tree; `openspec validate sqlite-graph-and-logs --strict`

## 6. Measure and promote

- [x] 6.1 Scale vault (6,057 files), DuckDB main vs this change: boot to bind (cold, warm), `find` (order + filters + total), `create`, file sizes, a CLI read while the server runs, `kill -9` during writes
- [x] 6.2 Shelf worktree `work/sqlite-sidecar`: package `sqlite-sidecar` from 1.2, shelf `make check` green; a2kay `make check` green through an uncommitted path override (the repoint waits for the tag `sqlite-sidecar-v0.1.0`; a2kay keeps its local module until then)

### Measured (6.1)

Scale vault, 6,057 files (6,000 nodes, 1,800 edges), one machine, same script
(`bench_graph.py`); DuckDB is main at 99904ec. Find is the median of 20 after a warm-up.

| | DuckDB | SQLite |
|---|---|---|
| cold boot (no graph file) | 45.96 s | 8.79 s |
| warm boot (graph current) | 8.83 s | 6.14 s |
| find `type` + `order -when` + total | 3.07 ms | 1.57 ms |
| find 2 types + `created>=` + `order title` + total | 7.91 ms | 5.37 ms |
| find `parent` (transitive) + `order title` | 7.78 ms | 2.86 ms |
| find 2 types + `order title` + facet | 5.77 ms | 2.77 ms |
| find keyset page 2 | 3.16 ms | 1.39 ms |
| `create` (median / p95) | 500 / 537 ms | 259 / 329 ms |
| graph file after cold build / after 20 creates | 9.19 / 15.74 MB | 11.19 / 11.24 MB |
| audit file after 20 creates | 1.06 MB | 0.05 MB |
| CLI `admin locate` while a server owns the vault | refused (owner conflict) | rc 0, 2.9 s |
| `kill -9` mid-create, 10 trials | 10 recovered, scan clean | 10 recovered, scan clean, nothing set aside |
