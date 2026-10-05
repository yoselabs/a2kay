## Why

`find(text=…)` answers exact questions well (ids, names, phrases, keywords: nDCG@10 0.80-0.91 on
the retrieval eval) and fuzzy ones badly. On main, English queries score nDCG@10 0.591; a
paraphrase 0.543, a "what did we decide about X" 0.638, a question about what a named person owns
0.277, an English question whose answer is a Russian note 0.127. The research
(`docs/research/retrieval-beyond-qmd.md`) laid out a pipeline; the spike `spike/retrieval-ladder`
ran it as a ladder on `make eval-retrieval`, keeping a step only when English nDCG@10 rose by two
points with no category down by more than one. Four steps were kept; together they take English
nDCG@10 from 0.591 to 0.854 (overall 0.580 to 0.868).

Alex's decisions (2026-10-05): no new tool and no `recall` name — `find` grows; `text` takes a
string or a list of phrasings; the exact tiers and the exact `total` do not change; the `related`
tier gets the new pipeline; English is the headline metric and Russian must not regress; extra
latency for quality is accepted (reranker on by default).

## What Changes

- **The `related` tier fills the page.** It is offered after the `name` and `text` rows whenever
  the page has room, not only when they are empty; still never for an exact-only text, never with
  `order`, never counted in `total`.
- **`text` accepts a list of phrasings.** The first is the question: it alone decides the `name`
  and `text` tiers and `total`. Every phrasing adds a keyword leg and a dense leg to the `related`
  tier's fusion (the first weighs 2, each other 1). Blank and repeated phrasings are dropped. The
  cursor is bound to the whole list.
- **A graph leg.** Spans of the question that name an entity (exactly, or a capitalised word that
  opens a title) seed a two-hop spread over every edge; when the question names a kind
  ("decisions", "claims", "calls"), the reached entities of the first-named kind are its answers.
  The leg is fused into the related tier, and its answers get a flat boost after the rerank.
- **A cross-encoder reranker** (`BAAI/bge-reranker-v2-m3`, Apache-2.0, EN + RU) reorders the top
  30 related entities by their best two chunks, on by default. Local, non-generative, offline, as
  the embedder is (ADR 0042 §5 unchanged).
- **A multilingual embedder.** `bge-m3` (MIT, 1024-d, CLS pooling) as GGUF Q8_0 on llama.cpp
  (Metal) replaces `bge-small-en-v1.5`; each chunk is embedded under its context header. The
  index rebuilds once (the built marker names the model).
- **Entities first, and vectors that outlive the index.** The warm service embeds entities, then
  calls, then artifacts; an embedding cache beside the index keeps every vector by (model, text),
  so a rebuild re-embeds nothing it embedded before.
- **The reranker runs off the event loop.**
- **Rows carry passages and neighbours.** A row of a text query carries `passages` (at most two,
  from different sections: `{section, text}`, `section` being the id `read(ref, section)` opens)
  in place of `snippet`, and, on the first ten rows, `related` (at most three linked entities:
  `{ref, title, type, edge, dir}`).
- **Chunks know where they sit.** Each chunk records its section id, heading path, its entity's
  title and parent (`SCHEMA_VERSION` 3) — what a passage names and what a context header reads.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `vault-search`: the `related` tier (fills the page; phrasings; graph leg; reranker), the row's
  `passages` and `related`, the embedding model, the chunk's section.
- `graph-index`: `find`'s `text` takes a list; the row shape for a text query.
- `offline-deployment`: the reranker is a baked asset; the embedder is `bge-m3`.

## Impact

- Code: `services/search/{fuzzy,rerank,chunk,index,query,embed}.py`, new `services/search/{gguf,embed_cache}.py`
  (copies of the shelf's `anyembed` v0.2.0 until it is tagged), new `services/graph_leg.py`,
  `services/retrieval.py`, `routers/graph.py` (`find`), `wire/models.py` (`Passage`, `Neighbour`),
  `services/search_warm.py`, `scripts/prefetch_assets.py`.
- Models: `ggml-org/bge-m3-Q8_0-GGUF` (~0.6 GB on disk, ~1.2 GB resident) and
  `BAAI/bge-reranker-v2-m3` (~2.2 GB on disk, ~1.1 GB resident at fp16 on MPS) replace
  `bge-small-en-v1.5` (130 MB). New dependency: `llama-cpp-python` 0.3.36 (pinned; builds
  llama.cpp from source).
- Latency (eval, warm, M3 Max, load 6-12): a `find(text=…)` takes 0.45-0.55 s p50 / 0.58-0.76 s
  p95 against 18 / 21 ms on main; exact-only texts are unchanged (~2 ms, no model). On a
  CPU-only host the reranker is several seconds.
- Shelf: `anyembed` v0.2.0 gains `LlamaCppEmbedder` (the `[llamacpp]` extra) and
  `EmbeddingCache` (branch `work/anyembed-llamacpp`, to be tagged); the reranker seam is shaped to
  be promoted as `anyrerank`.
- Wire: the tool list grows by the `text` list schema; a text-query page grows by the passages
  and neighbours (measured in design.md).
- Data: every instance rebuilds and re-embeds its search index once; `embed-cache.sqlite` is new
  derived data beside it.
- Not in scope: Russian stemming, the corrective widening pass and `coverage` label, learned
  sparse retrieval, recency ("latest X"), a date-aware ranker.
