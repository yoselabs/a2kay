## 1. Tests first

- [x] 1.1 Cold `search(mode="lex")` returns hits with the embedder patched to raise
- [x] 1.2 A file on disk and an entity created before the first search are both found
- [x] 1.3 Cold `search` calls `ensure` on search only; the graph is never rebuilt
- [x] 1.4 Two searches on an empty vault build once
- [x] 1.5 A different `built` marker forces a rebuild on the next `ensure`
- [x] 1.6 With an index built, `entity.create` never embeds; the row has `emb IS NULL`; `embed_pending` fills it
- [x] 1.7 Unembedded rows are excluded from `vec`; the lexical leg still returns them
- [x] 1.8 The warm service: the lifespan yields before the build ends; afterwards the marker is set and the backlog drained
- [x] 1.9 A concurrent cheap verb completes while a cold `search` builds

## 2. Implementation

- [x] 2.1 `SearchStore`: lexical `build` on a cursor in one transaction, `is_built` marker, `pending`/`fill`/`embed_pending`, `vec` skips `emb IS NULL`, `update_file` inserts `emb = NULL`
- [x] 2.2 `Index.ensure` on `GraphIndex`/`SearchIndex`/`IndexSet`; `SearchIndex.rebuild` embeds to completion
- [x] 2.3 `Retrieval.search` ensures, and takes a precomputed query vector
- [x] 2.4 `SearchRouter.search`: cold build and query embedding off the loop, build under the write guard
- [x] 2.5 `search-warm` service in `serve.py`, teardown waits for its thread
- [x] 2.6 `make check` green; `openspec validate search-cold-start --strict`
