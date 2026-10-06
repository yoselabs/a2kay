## Why

The model scan (docs/research/embedder-scan-2026-10.md) measured nine embedders on the retrieval
eval with the shipped stack (context header and reranker on). `embeddinggemma-300m` as GGUF Q8_0
scores what `bge-m3` scores (EN 0.866 vs 0.867, overall 0.879 vs 0.880, RU 0.957 vs 0.960), has the
best first-pass recall (EN Recall@20 0.918 vs 0.880, reranker off), and indexes 2.1x faster
(51.7 vs 24.2 chunks/s: a full rebuild of the real vault in about 25 min instead of 53), in less
memory. The owner chose it, accepting the Gemma Terms of Use in place of MIT.

## What Changes

- **The embedder is `embeddinggemma-300m`** (`ggml-org/embeddinggemma-300M-GGUF`,
  `embeddinggemma-300M-Q8_0.gguf`), 768-d, mean pooling, with the model card's prompts: queries
  `task: search result | query: `, documents `title: none | text: `. A query and a passage of the same
  text are no longer the same vector.
- **One cache name for both instances.** The long embedder (2,048 tokens, the model's whole context)
  caches under `MODEL_NAME` like the short one: a text both read whole gets the same vector, and the
  model change already retires every bge-m3 vector, so the `@2048` name has nothing left to guard.
- The built marker names the new model and dimension, so the next start rebuilds the index and
  embeds every chunk once (about 25 min on the real vault).
- The image bakes the new GGUF.

## Capabilities

### Modified Capabilities

- `vault-search`: the embedding model, its pooling and prompts; the long embedder's cache name.
- `offline-deployment`: the baked embedding model.

## Impact

- `src/a2kay/services/search/embed.py`, `index.py` (`vectors`); tests of the model choice; Dockerfile
  and script comments. The reranker is unchanged.
