## 1. The audit log as JSON lines (tests first)

- [x] 1.1 Tests: an append writes one line with every field; `ts` reads back UTC-aware; `since`/`until` compare in time order; verb, principal and result-prefix filters; newest first and `limit`; rotation at the size limit shifts `.1`–`.4` and drops the oldest; a read spans rotated files; a torn line and a missing file are skipped; a read-only store appends nothing; reopening keeps the size count
- [x] 1.2 `services/audit_store.py`: pydantic `AuditEntry` as the codec, `AuditStore.open(path, read_only=)`, append + flush, rotation, `query`; `layout.audit_log`; `app` opens it read-only for a reader
- [x] 1.3 `admin.audit_log` gains `since`/`until`; `feedback_store` reads the tail through `query`
- [x] 1.4 Port the tests that opened `AuditStore(":memory:")` or `audit.sqlite` to a file under `tmp_path`

## 2. DuckDB out (tests first)

- [x] 2.1 Test: the owner's start deletes every `*.duckdb*` file and `audit.sqlite{,-wal,-shm}`, keeps `*.sqlite.corrupt-*`; a reader deletes nothing
- [x] 2.2 `derived_store.remove_leftovers`; drop `remove`, `layout.legacy_*_db`, `legacy=` on `AuditStore`/`RunHistoryStore`
- [x] 2.3 Delete `services/legacy_duckdb.py` and its tests; drop the import-linter DuckDB contract and `duckdb` from dependencies (`uv lock`); comments naming the migration
- [x] 2.4 Bead a2kay-qmt closed

## 3. Gate

- [x] 3.1 `tests/contracts`: same passed/xfail set (xfail q09, p06)
- [x] 3.2 `make check` green over the whole tree; `openspec validate lean-logs --strict`

## 4. Measurements

- [x] 4.1 Append latency, JSON line vs the SQLite insert it replaces (10,000 appends of 350 bytes, two runs): JSON line p50 4.7-5.1 µs, p99 10.6-13.3 µs; SQLite insert p50 22.0 µs, p99 61 µs. `query(limit=100)` over 10,000 lines: 62-68 ms
