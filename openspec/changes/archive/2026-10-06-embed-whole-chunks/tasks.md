## 1. Shelf

- [x] 1.1 `anyembed` v0.3.0: `LlamaCppEmbedder.count_tokens` (vocabulary-only load) and `max_tokens`

## 2. a2kay

- [x] 2.1 Test: a chunk over the limit is embedded by the long embedder and cached under its name
- [x] 2.2 Test (real model): a long text is counted over the limit; its whole vector differs from the cut one
- [x] 2.3 `embed.over_limit`, `embed_long_documents`, routing in `SearchStore.vectors`; `SCHEMA_VERSION` 6
- [x] 2.4 Reranker `max_tokens` 2,048; test that it covers the long embedder
- [x] 2.5 Pin `anyembed` at `anyembed-v0.3.0`; `make check` green
