## Why

The embedder cut every document at 512 tokens (the `anyembed` default a2kay never overrode) and
said nothing. On the real vault that is 2,343 chunks (1.9 %), 85 % of them markdown tables in
artifacts: whatever came after the cut was invisible to the fuzzy tier. The reranker cut at the
same 512 (bead a2kay-g5f6; measured in `docs/research/chunking.md`).

## What Changes

- **A chunk over the short limit is embedded whole.** Before embedding, each text's tokens are
  counted from the model's vocabulary (`anyembed` v0.3.0 `count_tokens`: no weights, no GPU). A text
  over 512 goes to a second `bge-m3` instance with a 2,048-token limit; the rest keep the 512-token
  instance, so the common case keeps its speed (a larger limit slows every decode on Metal).
- **Cached under its own name.** The long instance's vectors are cached as
  `ggml-org/bge-m3-q8_0@2048`, so a vector the short limit truncated is never served for the same
  text. Every other cached vector stays valid.
- **The index re-embeds them once.** `SCHEMA_VERSION` 5 → 6: the next start rebuilds the lexical
  index and takes every vector from the cache except the long ones, which are embedded whole.
- **The reranker reads 2,048 tokens**, at least the long embedder's limit.
- A text over 2,048 tokens is still cut, and logged.
- `anyembed` pinned at `anyembed-v0.3.0`.

## Capabilities

### Modified Capabilities

- `vault-search`: no chunk is truncated silently by the embedder or the reranker.

## Impact

- `src/a2kay/services/search/embed.py`, `index.py` (`vectors`, `SCHEMA_VERSION`), `rerank.py`.
- One-time cost on upgrade: a lexical rebuild plus about 2.3k chunk embeddings on the real vault.
