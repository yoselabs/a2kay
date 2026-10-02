## Why

The graph sidecar broke twice (2026-07-17 search, 2026-10-02 graph) with "Failed to delete all rows from index": duckdb/duckdb#26106 — a WAL replayed after an unclean exit is checkpointed by the next normal close with ART indexes missing the replayed rows. The shelf's `duckdb-sidecar` v0.3.0 now checkpoints on open, which stops new damage; a store already damaged still crashed a2kay instead of healing.

## What Changes

- Upgrade to `duckdb-sidecar` v0.3.0 (checkpoint on open, `is_index_drift`).
- A derived store (graph, search) whose indexes drifted is set aside (`<file>.corrupt-<stamp>`) and rebuilt from the vault: on start when indexing hits drift, and on the next start when drift was found while serving (the store is marked; the caller gets `DerivedStoreDamagedError`, reason `index_drift`, telling it to restart).

## Capabilities

### New Capabilities

### Modified Capabilities
- `graph-index`: a drifted derived store is rebuilt, not fatal.

## Impact

`src/a2kay/services/derived_store.py` (new), `services/indexes.py`, `app.py`, `services/graph_store.py` and `search/index.py` (stores know their file), `core/typed_errors.py`. Root cause recorded on bead a2kay-sdx.
