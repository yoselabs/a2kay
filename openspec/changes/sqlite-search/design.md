## Context

Current state (main at a8dadec): `services/search/index.py` owns `search.duckdb` — a chunk table
with a `FLOAT[EMBED_DIM]` column ranked by `array_cosine_similarity`, and a DuckDB `fts` index that
`update_file` marks dirty (`fts_dirty`) and the next keyword read rebuilds (`_ensure_fts`).
`update_file` runs `DELETE` and `INSERT` as two autocommit statements. `query.py`, `Retrieval`,
`indexes.SearchIndex`, the warm service and `find` call `SearchStore` and do not know the engine.
`indexes._rebuilt_on_drift` turns DuckDB's index-drift fatal into a mark-and-restart;
`derived_store.set_aside` moves a marked file aside at the next start.

The spike branch `spike/sqlite-search` (1db7ec7, based on bc1e6b4) rewrote `index.py` on SQLite
and measured it. Main moved the search verb under mcp-wire-v2 since, but `index.py` changed by
one line (`SearchAssetMissingError` details), so the store ports whole; the surrounding files are
merged by hand.

## Goals / Non-Goals

**Goals:**
- A write re-indexes only its own file, inside its own transaction; the next read pays nothing.
- A crash mid-write never leaves a file half-indexed.
- Another connection or process reads the last committed index while a write is in flight.
- Same results: tiers, totals, exact/phrase/date matching, the benchmark contract set.

**Non-Goals:**
- Moving `graph.duckdb`, `audit.duckdb` or run history (their own change).
- An ANN or `vec0` index for the dense leg.
- Promoting a `sqlite-sidecar` shelf piece now (see D9).

## Decisions

### D1. Stdlib `sqlite3`, WAL, a writer and a reader connection

`SearchStore.open(path)` opens two connections in autocommit mode with explicit transactions:
the writer (build, `update_file`, `remove_file`, `fill`; serialized by an `RLock` on top of the
caller's write guard, each write a `BEGIN IMMEDIATE … COMMIT`, `ROLLBACK` on error) and the reader
(every query). WAL means the reader sees the last commit and never waits for the writer.
`synchronous=NORMAL`: survives process death, may lose the last commits on power loss —
acceptable for derived data. `":memory:"` opens one connection (a private in-memory database is
per connection) and creates no file. Rejected: `aiosqlite`/the shelf's `sqlite-resource` — async,
one connection, no extension load.

### D2. FTS5 external-content index maintained by triggers

`search_fts` is an FTS5 table with `content='search_chunks'`. An `AFTER INSERT` and an
`AFTER DELETE` trigger keep it current, so the FTS rows of a file change in the same transaction
as its chunk rows. The bulk build inserts every row, runs one `'rebuild'`, then creates the
triggers, all in one transaction, then `wal_checkpoint(TRUNCATE)`. `fill` updates only `emb`
and does no FTS work. No `fts_dirty`, no `_ensure_fts`.

### D3. Tokenizer and stopwords

`porter unicode61 remove_diacritics 2`: a run of letters and digits is one term, so `r189`,
`2026` and `rs1805009` index whole; porter leaves a term ending in a digit alone.
`match.fts_terms` cuts text the same way (folding diacritics), so the Python side and the index
agree. FTS5 has no stopword list: the index keeps stopwords and a query drops them (DuckDB's
571-word English list, shipped as `search/stopwords_en.txt`). Raw query text never reaches
`MATCH`: every term is quoted. Exact terms (ids, dates, quoted phrases) are FTS5 phrase queries
with stopwords kept, then the same `boundary_pattern` regex as main over the candidates only.

### D4. A tokenizer change is a cold index (replaces the keyword-only rebuild)

The old requirement rebuilt only the keyword index, on a read, when the tokenizer changed, and
kept the embeddings. Rebuilding on a read is the very thing this change removes. Instead the
tokenizer string is part of `BUILT_MARKER` (`model:dim:schema:tokenizer`): an index built under
another tokenizer is cold and the normal cold path (warm service, or the first `search`) rebuilds
it, embeddings included. Cost: one background re-embed per tokenizer change, which is a code
change and rare. Rejected: a keyword-only rebuild at open — cheap with external content, but a
second rebuild path for a once-a-year event.

### D5. Vectors: float32 blobs, scalar cosine scan

`emb BLOB` holds `sqlite_vec.serialize_float32(v)`; `vec`, `cosine_by_key` rank with
`1 - vec_distance_cosine(emb, ?)` over every embedded row — the same shape as main's
`array_cosine_similarity` scan, ~2x slower (36 ms for 21k vectors). `sqlite-vec==0.1.9` is
pinned; only `vec_distance_cosine` and `serialize_float32` are used, small enough to replace
with numpy if the package breaks. A Python whose `sqlite3` cannot load extensions raises
`SearchAssetMissingError(details={"asset": "sqlite_vec"})` at open.

### D6. `mode="lex"` queries with the 25 rarest terms

FTS5 computes BM25 for every matching row; a 98-term OR query from a 4k-char document matched
19.8k of 21.4k chunks and took 364 ms (DuckDB: 36 ms). The any-word query (`lex`, `lex_groups`)
keeps at most `LEX_TERMS = 25` terms, the rarest by document frequency, as Lucene's
MoreLikeThis does. Document frequency is per *stem* (`fts5vocab(search_fts, 'row')`) while query
terms are unstemmed, so the reader keeps a private in-memory FTS5 table with the same tokenizer:
one row per query term, its `fts5vocab(…, 'instance')` maps each term to its stem, and the stems'
`doc` counts rank the terms. A term absent from the index is dropped (it matches nothing).
Queries of 25 terms or fewer skip all of this. Rejected: per-term `count(*)` queries (costs as
much as the query it is trimming); a Python stemmer (a second stemmer that can disagree).

### D7. Corruption is damage; busy is not. Integrity checks use a fresh connection

`index.is_corruption(exc)` is true for a `sqlite3.DatabaseError` whose extended code is
`SQLITE_CORRUPT*` or `SQLITE_NOTADB` — never `SQLITE_BUSY`/`SQLITE_LOCKED`, which are
`OperationalError`s, a subclass of `DatabaseError`. `indexes._rebuilt_on_drift` treats it as it
treats DuckDB's index drift: mark for rebuild, raise `DerivedStoreDamagedError`. At start,
`index.unreadable(path)` probes the file on a fresh read-only connection (header and schema
only, cheap on every start); a file it cannot read as a database is set aside and the store
opens empty (cold), as a drifted graph is. The probe sits beside the `needs_rebuild` check, not
inside an open, so `build_components` stays the only place a sidecar is opened.
A deeper check, `index.integrity_ok(path)`, runs `PRAGMA integrity_check` and FTS5
`'integrity-check'` on a **fresh** connection (tests and diagnosis, not every start: it reads
every page): the spike saw the pragma report a malformed FTS5 index on a long-lived
reader in 10 of 40 cycles while a fresh connection and the writer said `ok` (stale structure
cached on the connection; its `MATCH` results were correct). `set_aside` also moves `-wal`/`-shm`.

### D8. Migration: remove `search.duckdb` on start

`layout.search_db` becomes `search.sqlite`. `derived_store.remove_legacy_search(derived_root)`
deletes `search.duckdb`, `search.duckdb.wal` and `search.duckdb.rebuild` if present (never a
`.corrupt-*` kept for a post-mortem); `build_components` calls it before opening the stores. The
new file starts cold and is built by the existing cold path. No data moves: it is derived.

### D9. No shelf piece now

`sqlite-resource` does not fit (D1). The parts a second SQLite sidecar would share — WAL open
with an extension load, the writer transaction, `is_corruption`, the fresh-connection integrity
check — are a `sqlite-sidecar` candidate beside `duckdb-sidecar`. Shape-proven by one consumer
only, and the graph's move (the second consumer) would reshape it; promoted with that change.

## Risks / Trade-offs

- `mode="lex"` ranks differently with 25 terms → evidence matcher tests pin its behavior; the
  cap only trims long texts.
- Dense leg ~2x slower → acceptable at 36 ms; `vec0` is the fix if agent timings show it.
- FTS5 porter is not DuckDB's snowball porter → same totals on every benchmark query; stems may
  differ on edge words.
- Freed pages are not returned after a rebuild → file grows to ~3x the lexical size with
  vectors; `VACUUM` deferred.
- `update_file` is a synchronous WAL commit plus an FTS5 segment write (2-14 ms) → a batch path
  can wrap many files in one transaction if write rates ever need it.

## Migration Plan

Ship; the first start removes `search.duckdb` and the warm service (or first `search`) builds
`search.sqlite`. Rollback: an older binary finds no `search.duckdb` and builds its own cold.
