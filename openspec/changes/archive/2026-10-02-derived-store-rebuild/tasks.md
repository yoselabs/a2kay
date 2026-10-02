## 1. Rebuild a drifted derived store

- [x] 1.1 Upgrade `duckdb-sidecar` to v0.3.0 (checkpoint on open). Verify `uv lock` and `make check`.
- [x] 1.2 `derived_store`: mark, check, set aside. Verify `tests/services/test_derived_store_recovery.py`.
- [x] 1.3 Start-up: set aside marked stores; rebuild the graph on drift while indexing. Verify the start-up scenarios.
- [x] 1.4 Serving: index updates turn drift into a marked store and `DerivedStoreDamagedError`. Verify the serving scenario.
