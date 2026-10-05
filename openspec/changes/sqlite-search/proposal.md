## Why

The search index lives in `search.duckdb`. DuckDB's `fts` index is static: every write marks it
dirty and the next keyword search rebuilds it from every chunk, on the event loop, under no guard.
On a 6k-file vault that is 1.8 s per write-then-search, and it grows with the vault. DuckDB's
process-exclusive lock also means no second process can read the index, and main's `update_file`
runs the `DELETE` and the `INSERT` of a file's chunks as two autocommit statements, so a crash
between them leaves the file out of the index until it is written again.

The spike (`spike/sqlite-search`, `docs/research/sqlite-search-spike.md` there) moved the store to
SQLite behind the same `SearchStore` surface: identical results on every benchmark query, the first
keyword search after a write at 0.5 ms instead of 1.8 s, a second process reading during builds
and writes, and 13 kill -9 trials clean. Alex approved shipping it.

## What Changes

- The search index is `search.sqlite`: stdlib `sqlite3`, WAL, an FTS5 external-content index kept
  current by insert and delete triggers inside the transaction that writes the chunk rows. A write
  re-indexes only its own file; there is no dirty flag and no rebuild on read.
- A file's delete and insert run in one transaction; a failed write rolls back whole.
- The tokenizer keeps digits and ids (`porter unicode61 remove_diacritics 2`); stopwords are kept
  in the index and dropped from a query. Exact terms (ids, dates, quoted phrases) are FTS5 phrase
  queries narrowed by the same word-boundary filter as before. Tiers `name | text | related`, one
  hit per entity and `total` are unchanged.
- Vectors are float32 blobs ranked by `sqlite-vec`'s scalar `vec_distance_cosine` in a full scan
  (no `vec0`, no ANN index). `sqlite-vec` is pinned.
- `mode="lex"` (the evidence matcher's "more like this") queries with the 25 rarest terms of its
  text, by document frequency in the index.
- The derived-store damage handler also recognizes SQLite corruption (`sqlite3.DatabaseError`
  that is a corrupt or not-a-database error, never a busy/locked one). An integrity check always
  runs on a fresh connection.
- On first boot, the old `search.duckdb` (and its `.wal`, `.rebuild` mark) is removed from the
  derived dir; the SQLite index is built cold, as any cold index is.
- `scripts/prefetch_assets.py` checks `sqlite-vec` loads instead of baking DuckDB `fts`.

## Capabilities

### New Capabilities

### Modified Capabilities

- `vault-search`: the index store, the incremental update's atomicity, the vector scan, the
  tokenizer-change rule, readers during writes, the capped `lex` query, the old file's removal.
- `store-lifecycle`: the single DuckDB connection factory is scoped to DuckDB stores; the search
  store opens SQLite with the same parent-dir and in-memory guarantees.
- `graph-index`: a damaged derived store includes a corrupt SQLite search file.
- `offline-deployment`: the search assets are the embedding model and `sqlite-vec`; DuckDB `fts`
  is no longer one.

## Impact

- Code: `services/search/index.py` (rewritten), `services/search/match.py` (tokenizer), new
  `services/search/stopwords_en.txt`, `services/indexes.py`, `services/derived_store.py`,
  `core/layout.py`, `app.py`, `scripts/prefetch_assets.py`, docstrings naming `search.duckdb`.
- Dependency: `sqlite-vec==0.1.9` (pre-1.0; only `vec_distance_cosine` and `serialize_float32`
  are used). Python's `sqlite3` must allow loadable extensions; a build that does not raises
  `SearchAssetMissingError` at open.
- Data: every instance rebuilds its search index once (derived data; the warm service builds it
  in the background under `serve`).
- Not in scope: `graph.duckdb`, `audit.duckdb`, runs history (their own change); a `vec0` KNN
  table; promoting a `sqlite-sidecar` shelf piece.
