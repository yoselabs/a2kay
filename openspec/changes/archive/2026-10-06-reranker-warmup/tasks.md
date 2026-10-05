## 1. Repoint to anyembed v0.2.0

- [x] 1.1 `anyembed[llamacpp]` at `anyembed-v0.2.0`; drop `llama-cpp-python` / `huggingface-hub` as direct deps (the lock still resolves 0.3.36)
- [x] 1.2 Import `LlamaCppEmbedder` / `EmbeddingCache` from `anyembed`; delete `gguf.py`, `embed_cache.py` and their copied tests; keep the real-model checks of a2kay's choice against `embed.py`

## 2. Reranker warm-up (tests first)

- [x] 2.1 Tests: the warm service loads the reranker once, after the first embed batch; it is claimed from the start and released on shutdown; a missing reranker does not stop the service and hands the load back; a find during the claim keeps the fused order without calling the model; once warmed, the reranker orders the tier
- [x] 2.2 `rerank.load` / `expect` / `warming` / `warm` / `release`; `fuzzy.rerank` skips while warming; `search_warm` claims, warms, releases
- [x] 2.3 Suite stub: `rerank.load` is a no-op and the claim set is per test
