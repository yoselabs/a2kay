## Context

Per ADR 0023, search is native and in-process: chunk → embed (local) → DuckDB (HNSW dense + FTS lex) → RRF, co-located with the graph in the derived-data DuckDB. The spike (`/tmp/a2kay_search_spike`, since deleted) validated the pipeline, throughput (~45 chunks/s CPU), index size (153 MB / 38k chunks @ 384-dim), and quality (canonical doc top-1, on-par-or-better vs qmd). This change productionizes that spike inside a2kay's layering (`core / services / routers`).

## Goals / Non-Goals

**Goals:**
- One agent-facing `search` verb that returns ranked, graph-joinable hits.
- Self-contained: no external process, no host config, works in the isolated container.
- Index lives in the derived DuckDB beside the graph; reindex shares the graph walk.
- On-par-or-better than qmd on retrieval (hybrid BM25 + dense + RRF), per ADR 0023.

**Non-Goals (ADR 0023 v0.1+):**
- graph-boost ranking, HyDE, cross-encoder rerank, per-vault/selectable model.
- Real-time incremental index on every write (v0.1 rebuilds on `admin.reindex`; per-file incremental is a fast-follow).
- Cross-vault / multi-collection search (one vault per instance).

## Decisions

### D1 — Storage: one chunks table in the derived DuckDB

`search_chunks(cid INTEGER, node_uri VARCHAR, file VARCHAR, line INTEGER, body VARCHAR, emb FLOAT[384])` in the same DuckDB the graph uses (`$A2KIT_CONFIG_HOME/a2kay/<instance>/`). HNSW(cosine) index on `emb`; FTS(BM25) index on `body`. `node_uri` FKs the graph node so a hit joins to backlinks/containment.

- *Why same DB:* the graph-join is the ADR 0023 differentiator and the single-writer discipline already exists. `SET hnsw_enable_experimental_persistence=true` for the on-disk HNSW (DuckDB 1.5).

### D2 — Embedding: `bge-small-en-v1.5` via `transformers`, no new heavy dep

CLS-token pooling + L2-normalize; documents embedded raw, queries prefixed with the BGE instruction (`"Represent this sentence for searching relevant passages: "`). Batched. 384-dim. Model weights are a **baked image asset** (build-time download); the `vss`/`fts` `.duckdb_extension` files are bundled for offline `LOAD`.

- *Why bge-small not base:* spike showed top-1 canonical recall at 384-dim; base (768-dim) doubles size/compute for marginal gain. Keep the dim a module constant so a later swap is one change.
- *Why transformers not sentence-transformers:* `transformers` is already installed (docling); avoids a new dep. Embedding recipe (CLS + norm) is small and explicit.

### D3 — Chunking: heading-aware overlapping windows

Split on markdown headings where possible, else ~1100-char windows with ~150-char overlap (spike values). Each chunk records its starting line for `file:line` hits and graph-join. Skip `*.distilled.md` (ADR 0016) exactly as the graph indexer does — reuse `_iter_md_files`.

### D4 — Retrieval: lex + vec → RRF

`lex`: `fts_main_search_chunks.match_bm25`. `vec`: `array_cosine_similarity` over the HNSW index. Each returns top-N (default 20); fuse with Reciprocal-Rank Fusion (`k=60`), return top-`limit` (default ~8). No rerank in v0.1 (spike: top-1 canonical without it). The query embedding uses the instruction prefix.

### D5 — Verb shape and surface

`SearchRouter` slug `search`, one read verb:
`search(query: str, limit: int = 8, scope: str | None = None) -> Page[SearchHit]`
`SearchHit = {node_uri, kind, file, line, snippet, score}`. Agent-facing on MCP/API/CLI (omit `surfaces=`). `scope` is accepted now but only graph-filters by containment in a thin way (full graph-boost is v0.1+); document it as best-effort.

- *Why `Page[T]`:* matches a2kay's existing list-return convention (entity.list_, graph.*). Canonical name `search_search` is acceptable; if it reads awkwardly, `canonical_name_override="search"` (a2kit 0.43) gives a bare `search` MCP name — decide at build.

### D6 — Reindex wiring

`admin.reindex` (CLI-only) rebuilds graph **and** search in one walk. Factor a shared `iter_indexable(vault)` so the file list is walked once. Search index build is idempotent (drop+rebuild table in v0.1; incremental upsert is a fast-follow). First-light build in `build_components` stays graph-only for cold-start speed; search builds on first `admin.reindex` or lazily on first `search` if empty (decide: lazy-build-if-empty keeps cold start fast).

## Risks / Trade-offs

- **[CPU reindex latency ~15 min/3k docs] → ** acceptable one-time; lazy-build-if-empty avoids blocking cold start; MPS/GPU or smaller model is the lever. Log progress.
- **[Model + extension baking; offline container] → ** bake at image build (model weights + `.duckdb_extension`); add a runtime guard that fails loud with a clear message if either asset is missing rather than attempting a network fetch.
- **[HNSW experimental persistence flag] → ** DuckDB 1.5 needs `hnsw_enable_experimental_persistence`; pin DuckDB and add a smoke test that the index round-trips across a reopen.
- **[`search_search` canonical name] → ** resolve at build via `canonical_name_override` if the doubled slug reads poorly; covered by D5.
- **[Single-writer DuckDB during reindex] → ** reuse the graph store's existing close-before-subprocess discipline; search build runs in-process under the same handle.

## Migration Plan

1. `services/search/`: chunker (reuse `_iter_md_files`), embedder (bge-small via transformers, baked-asset guard), index builder (HNSW + FTS), query (lex+vec+RRF).
2. `SearchRouter` + `SearchHit`/`Page[SearchHit]` models; register in `build_components` + dynamic App subclass.
3. Factor `iter_indexable(vault)`; wire `admin.reindex` to build both; lazy-build-if-empty on first `search`.
4. Tests: chunking, embed shape/determinism, BM25, HNSW round-trip across reopen, RRF, end-to-end build+query on a fixture vault.
5. Image: bake model weights + vss/fts extensions; document in the deploy notes.
6. Verify: full suite, a2lint, ty, strict-validate.

**Rollback:** revert the branch; the search table is derived and rebuilt on reindex — no vault mutation, no migration.

## Open Questions

- Lazy-build-if-empty vs explicit-reindex-only for first search — leaning lazy (keeps cold start fast, first search pays once). Confirm during apply.
- Exact baked embedding-model packaging (HF cache dir vs vendored files) — an image-build detail, resolved when the Dockerfile lands (a later deployment change).
