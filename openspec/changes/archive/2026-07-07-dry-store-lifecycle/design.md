# Design — dry-store-lifecycle

## The helper

```python
# src/a2kay/core/duckdb_sidecar.py
def connect(path: Path | str) -> duckdb.DuckDBPyConnection:
    target = str(path)
    if target != ":memory:":
        target = str(Path(path))
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(target)
```

That is the whole of it — the exact three lines every store's `open()` repeats today, lifted once.

## Decisions

**Function, not class.** The design record calls it a "thin `DuckDBSidecar` connection helper", and a
class would imply owned state / lifecycle. There is none: connect is a pure factory. A module-level
`connect(path)` is the deep-enough shape. (If a store-close or health helper ever earns a second
sighting, the primitive shelf catches it — not pre-built here.)

**Lives in `core/`, next to `atomic_io`.** `core/` already holds substrate wrappers that hide an
awkward library behind a neutral call (`atomic_io` over tempfile+os.replace, `frontmatter_io` over
ruamel). `duckdb_sidecar` is the same archetype for DuckDB's connect+mkdir boilerplate. It imports
`duckdb`, which is correct: this module's whole job is to be the one place that does.

**Behavior-preserving.** The helper reproduces each store's current logic exactly, including the
`":memory:"` passthrough (so in-memory test stores never touch the filesystem) and the parent-dir
`mkdir(parents=True, exist_ok=True)`. `SearchStore` today writes `target = str(path)` then guards on
`!= ":memory:"`; `GraphStore`/`RunHistoryStore` write `":memory:" if str(path) == ":memory:" else
str(Path(path))`. Both collapse to the helper's single form with identical results — the existing
store test suites are the regression guard.

**Not in scope: the derived-index base.** The strategy design pressure-tested and rejected a
`DerivedIndex` lifecycle base — the materialized-view reconcile/content-hash lifecycle holds for
exactly one store (graph); audit and history are append-only, search has no source-of-truth to
reconcile against. Three independent axes of change → keep three (four) modules. This change takes
**only** the connection helper, the one genuinely shared ~5% surface.

## Migration

Each store's `open()` loses its target/mkdir/connect trio and calls `connect(path)`:

```python
@classmethod
def open(cls, path: Path | str) -> GraphStore:
    store = cls(connect(path))
    store._migrate()
    return store
```

`RunHistoryStore` keeps its inline `_conn.execute(_SCHEMA_SQL)` post-connect; `SearchStore` keeps its
`_load_extensions(conn)` step. Only the connection acquisition is shared.
