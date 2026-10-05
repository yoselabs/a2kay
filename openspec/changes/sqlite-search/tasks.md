## 1. Port the store (tests first)

- [ ] 1.1 Tests from the spike, adapted to main: a write is searchable at once with no flag, another handle sees each commit, a failed write rolls back (the file's previous chunks stay), FTS5 `integrity-check` passes on a fresh connection, `fts_terms` matches the FTS5 tokenizer on ids, dates and accented text; DuckDB-internals tests removed
- [ ] 1.2 Test: a second connection reads the last commit while a write transaction is open; a separate process does too
- [ ] 1.3 Test: the built marker names the tokenizer; a marker with another tokenizer is cold and `ensure` rebuilds it
- [ ] 1.4 Test: no virtual table but the FTS5 index exists after a build; stored vectors are `EMBED_DIM` float32
- [ ] 1.5 Port `index.py`, `match.py`, `stopwords_en.txt` from `spike/sqlite-search`; `_connect` raises `SearchAssetMissingError(details={"asset": "sqlite_vec"})`; `BUILT_MARKER` includes `FTS_TOKENIZE`; pin `sqlite-vec==0.1.9`; 1.1-1.4 green

## 2. The capped any-word query (tests first)

- [ ] 2.1 Test: a 90-term text queries with at most 25 terms, the rarest included, and finds the rare chunk; a short text is queried whole; terms absent from the index are dropped
- [ ] 2.2 Implement `LEX_TERMS = 25` via a private in-memory FTS5 tokenizer table and `fts5vocab` document counts, in `lex` and `lex_groups`; 2.1 and the evidence matcher tests green

## 3. Damage and migration (tests first)

- [ ] 3.1 Tests: `is_corruption` is true for a not-a-database/corrupt error, false for `database is locked`; `SearchIndex.apply` on corruption marks the file and raises `DerivedStoreDamagedError`; a locked error propagates unmarked; `set_aside` moves `-wal`/`-shm`
- [ ] 3.2 Test: start with a `search.sqlite` that is not a database sets it aside and opens cold
- [ ] 3.3 Test: start with `search.duckdb`, `.wal`, `.rebuild` and a `.corrupt-*` removes the first three only; the first `search` builds `search.sqlite`
- [ ] 3.4 Implement `is_corruption`, `integrity_ok` (fresh connection), the `_rebuilt_on_drift` branch, the start-time set-aside, `derived_store.remove_legacy_search`, `layout.search_db = search.sqlite`; 3.1-3.3 green

## 4. Surroundings

- [ ] 4.1 `scripts/prefetch_assets.py` and `Dockerfile`: check `sqlite-vec` loads; no DuckDB `fts`
- [ ] 4.2 Docstrings and docs naming `search.duckdb`, `FLOAT[EMBED_DIM]`, `array_cosine_similarity` or the DuckDB `fts` extension
- [ ] 4.3 `tests/contracts`: same passed/xfail set as main (xfail q09, p06)
- [ ] 4.4 Re-measure on the scale vault: first keyword search after a write, id query latency, `mode="lex"` with a 4k-char document
- [ ] 4.5 `make check` green over the whole tree; `openspec validate sqlite-search --strict`
