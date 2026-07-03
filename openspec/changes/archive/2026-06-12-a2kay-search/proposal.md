## Why

a2kay has a graph and ontology but no search. The original plan (qmd sidecar) cannot run inside the isolated Docker image a2kay deploys as — no host qmd, no external MCP, no `~/.config/qmd`. Per ADR 0023 (spike-validated), a2kay instead grows a **native, in-process search service over DuckDB**, reusing the stack it already ships (duckdb + torch + transformers). This delivers the original P136 goal — graph-aware discovery/search — and is self-contained, BYOAI-friendly, and never index-drifts because a2kay owns the index.

## What Changes

- **New `search` agent verb** (on MCP/API/CLI): hybrid retrieval over the vault returning ranked chunks with `node_uri`, file, line, snippet, and score, so an agent can find-then-read.
- **New search index** co-located in the derived-data DuckDB (same DB as the graph): a chunks table with a local-embedding `FLOAT[384]` column + **HNSW(cosine)** index and a **FTS(BM25)** index. Built/refreshed by a reindex pass that shares the graph indexer's file walk.
- **Local embedding service**: heading-aware markdown chunking → `bge-small-en-v1.5` embeddings via the already-present `transformers` (CLS-pool + L2-norm, query instruction prefix). No embedding API, no network at query time.
- **Hybrid fusion**: `lex(BM25) + vec(HNSW)` combined via Reciprocal-Rank Fusion. Validated by the ADR 0023 spike to surface the canonical doc as top-1 without rerank.
- **Reindex wiring**: `admin.reindex` (CLI-only operator verb) also (re)builds the search index; chunks carry `(node_uri, line)` for graph-join.
- Out of scope (ADR 0023 v0.1+): graph-boost ranking, HyDE, cross-encoder rerank, per-vault model selection.

## Capabilities

### New Capabilities
- `vault-search`: native hybrid (BM25 + dense) search over the vault, backed by a DuckDB-co-located embedding index, exposed as an agent-facing `search` verb; results carry graph-joinable identifiers. Includes the reindex behavior (`admin.reindex` rebuilds the search index alongside the graph, sharing one vault walk).

### Modified Capabilities
<!-- none: the reindex co-build is specified as part of the new vault-search capability -->

## Impact

- **Code (new):** `src/a2kay/services/search/` (chunker, embedder, index build, hybrid query + RRF), a `SearchRouter` (slug `search`) with the `search` verb, response models in `routers/responses.py`, registration in `build_components`/`build_app`.
- **Code (touched):** `services/graph_indexer.py` (share the walk / co-trigger search reindex), `routers/admin.py` (`reindex` also builds search), `core/layout.py` (search index lives in the derived DuckDB).
- **Dependencies:** add the `bge-small-en-v1.5` model weights as a baked image asset; pin/bundle the `vss` + `fts` `.duckdb_extension` files for offline load. No new Python runtime dep beyond what is present (transformers/torch/duckdb/numpy).
- **Performance:** full reindex ~45 chunks/s on CPU (≈15 min for a 3000-doc vault, one-time); incremental per-file is cheap. MPS/GPU or a smaller model is the optimization lever (noted, not v0.1).
- **Surfaces:** `search` is agent-facing (MCP/API/CLI). Index build runs under a2kay's existing DuckDB single-writer discipline.
- **Verification:** unit tests for chunking, embedding shape/determinism, BM25 + HNSW retrieval, RRF fusion, and an end-to-end build+query on a fixture vault; full suite + a2lint + ty + strict-validate green.
