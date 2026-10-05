## Why

The first `find(text=…)` after a start paid the reranker's cold load — about 45 s on a cold disk
(`torch` + `transformers` import and `BAAI/bge-reranker-v2-m3` weights), 20-60 s on a small fixture
vault. The embedder was already loaded ahead of it by the search-warm service; the reranker was
loaded only by the first `find` that had a `related` tier.

Separately, anyembed v0.2.0 is tagged: a2kay no longer holds its copy of `LlamaCppEmbedder` and
`EmbeddingCache`, and the spec's "until tagged" clause is spent.

## What Changes

- **The warm service loads the reranker.** Right after its first embedding batch (the embedder is
  up), off the event loop, once. A missing reranker is logged and does not stop the service; the
  load is handed back to `find`, which fails loud as before.
- **A `find` does not wait for that load.** The warm service claims the reranker from its start
  (so the `settle` window is covered too) until the load finishes; a `find` arriving in that window
  keeps the `related` tier in fused order rather than block. Without a warm service (CLI, one-shot)
  the first `find` loads the reranker inline, as before.
- **The anyembed requirement** drops the local-copy clause: a2kay depends on `anyembed[llamacpp]`
  at the tag.

## Capabilities

### Modified Capabilities

- `vault-search`: the related tier's rerank skips while serve's warm-up loads the model; the
  warm service gains the reranker step; the anyembed requirement names the tagged package.

## Impact

- `src/a2kay/services/search/rerank.py` (`load`, `expect`, `warming`, `warm`, `release`),
  `fuzzy.rerank`, `services/search_warm.py`; tests in `test_cold_start.py`,
  `test_find_fuzzy_tier.py`, the suite stub in `tests/conftest.py`.
- First `find` after boot on a 20-note fixture: 24-30 s before, under 0.1 s after (fused order);
  once warm-up is done (~10 s after boot) a reranked `find` takes 0.3 s.
