## Why

a2kay has four DuckDB sidecar stores — `GraphStore`, `AuditStore`, `SearchStore`, `RunHistoryStore`
— and every one opens its connection with the same hand-rolled dance: normalize the target (special-
casing `":memory:"`), create the parent directory if the target is a file, then `duckdb.connect`.
The four copies have already drifted in small ways (`SearchStore` writes the target line differently;
`RunHistoryStore` inlines its schema exec instead of a `_migrate` method), and a fifth store would
copy the boilerplate a fifth time.

This is the `dry-store-lifecycle` item from the micro-software strategy (`add-micro-software-strategy`
design §3): a **thin `DuckDBSidecar` connection helper**, not a lifecycle base class. The rejected
`derived-index` base is explicitly out of scope — the stores keep their own schemas, migrations, and
query surfaces; only the connect-and-mkdir boilerplate is shared.

## What Changes

- **Add `a2kay.core.duckdb_sidecar.connect(path)`** — one deep-enough helper that normalizes the
  target, creates the parent directory for a file target, supports `":memory:"`, and returns an open
  `duckdb.DuckDBPyConnection`. Substrate glue a store should stop caring about.
- **Route all four stores' `open()` through it** — replace the duplicated target/mkdir/connect lines
  in `GraphStore`, `AuditStore`, `SearchStore`, and `RunHistoryStore` with a single `connect(path)`
  call. Behavior is unchanged; each store keeps its own `_migrate`/schema and query methods.
- **Pin the shared contract** as a new `store-lifecycle` capability: parent-dir creation, in-memory
  support, and a single owned connection per store — invariants that were implicit and duplicated.

## Capabilities

### New Capabilities
- `store-lifecycle`: the shared open-lifecycle contract for a2kay's DuckDB sidecar stores — parent
  directory creation on a file target, `":memory:"` support, and one owned single-writer connection
  per store, provided by the `duckdb_sidecar.connect` helper.

## Impact

- **Code**: new `src/a2kay/core/duckdb_sidecar.py`; edits to the four stores' `open()` classmethods.
  No change to schemas, migrations, query methods, or wire behavior.
- **Tests**: a focused `tests/core/test_duckdb_sidecar.py` (parent-dir creation, in-memory, reopen);
  the existing store suites keep passing unchanged (behavior-preserving refactor).
- **Primitive shelf**: `DuckDBSidecar` graduates from the design's "thin helper" slot to a shipped
  T0 helper. The shelved `eventlog` / `json-coerce` candidates are **not** promoted here — they stay
  at count 2 on the shelf; this change is scoped to the connection lifecycle only.
- **Dependencies**: none.
- **Out of scope (non-goals)**: a `DerivedIndex` / lifecycle base class (rejected in the strategy
  design); unifying the four schemas or migrations; promoting `eventlog`/`json-coerce`.
