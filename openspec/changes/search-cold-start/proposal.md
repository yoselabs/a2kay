## Why

The first `search` after a start builds the whole search index inside the verb, and the build
embeds every chunk, so even `mode="lex"` imports torch + transformers: 12–40 s
(`docs/design/web-ui/search-cold-start.md`). The same call re-derives the whole graph, blocks the
event loop, and writes both DuckDB sidecars without the write guard. Writes made before the first
search are dropped from the index; an empty vault rebuilds on every search; and the first create
after a restart loads the model while holding the write guard.

## What Changes

- The search build is **lexical**: walk, chunk, insert rows with `emb = NULL`, create the BM25
  index. It loads no model. Embeddings are filled afterwards by `embed_pending`, resumable and
  idempotent.
- The vector leg ranks only embedded rows; hybrid on a partly embedded index degrades to mostly
  lexical instead of waiting.
- An incremental update inserts rows with `emb = NULL`; no write embeds inline.
- "Built" is a marker in `search_meta` keyed by model, dimension and schema version, not a row
  count. A missing or different marker means cold. An empty vault builds once.
- `search` ensures the **search** index only (`IndexSet.ensure`); the graph is never rebuilt from a
  read verb. A cold build runs off the event loop, under the write guard, on its own DuckDB cursor
  in one transaction, so readers see the old index or the new one.
- A `search-warm` service in the serve lifespan builds the lexical index and then fills embeddings
  in the background, in small batches, without holding the write guard during the model load.
- `admin.reindex` still rebuilds to completion: lexical build, then every embedding.

## Capabilities

### New Capabilities

### Modified Capabilities
- `vault-search`: cold start, lexical-first build, background embedding, built marker.

## Impact

- `services/search/index.py`, `services/search/query.py`, `services/indexes.py`,
  `services/retrieval.py`, `routers/search.py`, `app.py`, `serve.py`; new
  `services/search_warm.py`.
- Revises design D6 of the archived `a2kay-search` change: lexical is eager and cheap, embeddings
  eager but backgrounded (see `design.md`).
- An index built before this change has no marker, so it is rebuilt once and re-embedded in the
  background on the first serve.
