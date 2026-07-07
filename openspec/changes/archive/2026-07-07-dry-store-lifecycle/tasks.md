## 1. The helper (TDD)

- [x] 1.1 Write `tests/core/test_duckdb_sidecar.py` first (RED): parent-dir creation under a missing
  subtree, `":memory:"` returns a working connection and creates no file, a reopened file target
  keeps its data. Watch it fail (no module yet).
- [x] 1.2 Add `src/a2kay/core/duckdb_sidecar.py` with `connect(path: Path | str) ->
  duckdb.DuckDBPyConnection` (normalize target · mkdir parent for file target · `":memory:"`
  passthrough · connect). Watch the test go green.

## 2. Route the four stores through it

- [x] 2.1 `GraphStore.open` → `cls(connect(path))` then `_migrate()`; drop the target/mkdir/connect
  trio. Remove now-unused imports if any.
- [x] 2.2 `AuditStore.open` → same shape.
- [x] 2.3 `SearchStore.open` → `connect(path)` then keep `_load_extensions(conn)`.
- [x] 2.4 `RunHistoryStore.open` → `connect(path)` then keep the inline `_SCHEMA_SQL` exec.

## 3. Verify

- [x] 3.1 `make check` green (the existing four store suites are the behavior-preserving regression
  guard; the new helper test covers the contract).
- [x] 3.2 `openspec validate dry-store-lifecycle --strict`.
- [x] 3.3 Update the primitive-shelf ledger: move `DuckDBSidecar` into a PROMOTED row (module
  `a2kay.core.duckdb_sidecar.connect`, the four store `open` methods as call sites).
