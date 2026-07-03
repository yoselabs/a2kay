## 1. Embedding service (local, bundled-asset-guarded)

- [x] 1.1 `src/a2kay/services/search/embed.py`: load `bge-small-en-v1.5` via `transformers` (lazy/singleton), CLS-pool + L2-normalize, batched; `embed_documents(texts)` and `embed_query(text)` (query gets the BGE instruction prefix). Module constant `EMBED_DIM = 384`.
- [x] 1.2 Bundled-asset guard: if the model weights or the `vss`/`fts` DuckDB extensions cannot be loaded offline, raise a typed `SearchAssetMissingError` (a2effect `kind="infra"`) naming the asset — never attempt a network fetch in the request path.

## 2. Chunking (shared walk)

- [x] 2.1 `src/a2kay/services/search/chunk.py`: heading-aware splitter with ~1100-char windows / ~150-char overlap fallback; yields `(line, text)` per chunk.
- [x] 2.2 Factor a shared `iter_indexable(vault)` (reusing graph_indexer `_iter_md_files`, skipping `*.distilled.md`) so the graph and search builds walk the vault once.

## 3. Index build + query (DuckDB)

- [x] 3.1 `src/a2kay/services/search/index.py`: create `search_chunks(cid, node_uri, file, line, body, emb FLOAT[384])` in the derived DuckDB; `SET hnsw_enable_experimental_persistence=true`; build HNSW(cosine) on `emb` and FTS(BM25) on `body`. `build_index(layout, ontology, graph)` resolves each chunk's `node_uri` via the indexer's classify. Idempotent (drop+rebuild table in v0.1).
- [x] 3.2 `src/a2kay/services/search/query.py`: `lex(con, q, n)` (match_bm25), `vec(con, qemb, n)` (array_cosine_similarity), `rrf(*rankings, k=60)`; `search(layout, query, limit)` returns fused hits with file/line/snippet/node_uri/score.

## 4. Router + wiring

- [x] 4.1 `src/a2kay/routers/search.py`: `SearchRouter` (slug `search`) with `search(query, limit=8, scope?) -> Page[SearchHit]`, agent-facing (omit `surfaces=`). Add `SearchHit` to `routers/responses.py`. Self-orienting docstring. If the doubled canonical name `search_search` reads poorly, set `canonical_name_override="search"` (a2kit 0.43).
- [x] 4.2 Register the SearchRouter + its store/service in `build_components` (extend `Components`) and the dynamic App subclass in `build_app`. Keep ≤6 top-level routers (this is the 6th).
- [x] 4.3 Wire `admin.reindex` to build graph AND search in one `iter_indexable` walk; lazy-build-if-empty on first `search`.

## 5. Tests

- [x] 5.1 `tests/services/search/`: chunking boundaries + distilled-skip; embed output shape `(n, 384)` + determinism + query-prefix difference; BM25 retrieval; HNSW round-trip across a DB reopen; RRF fusion ordering.
- [x] 5.2 End-to-end on a fixture vault: build index, `search()` returns the canonical doc as top hit with a graph-joinable `node_uri`; reindex makes a newly-added doc searchable; idempotent rebuild.
- [x] 5.3 Surface test: `search` is on the MCP agent surface (`"mcp" in t.expose`); SearchRouter is the 6th top-level router (cap respected).

## 6. Verify

- [x] 6.1 Full suite green (`uv run pytest`); `make a2lint`, `make typecheck`, `openspec validate a2kay-search --strict` all clean.
- [x] 6.2 Build the MCP server in-process and confirm the `search` tool lists and returns structured hits on the sandbox vault (`~/Documents/a2kay-vault/`).
- [x] 6.3 Update `~/Documents/Knowledge/Agents/Claude/project_136_a2kay.md`: a2kay-search implemented (native DuckDB hybrid per ADR 0023); note the baked-asset deploy follow-up.
