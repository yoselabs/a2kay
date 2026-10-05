## 1. The eval, and the ladder (done on `spike/retrieval-ladder`)

- [x] 1.1 Runner: `--lang`, by-language table, English-only per-category table, `--phrasings`, `--set`, `--embedder`, peak RSS in meta
- [x] 1.2 `queries.yml`: fictional `alt_phrasings` for paraphrase, fuzzy_decision, crosslingual
- [x] 1.3 Ladder E0-E6 recorded in design.md

## 2. Chunks know where they sit (tests first)

- [x] 2.1 Test: a chunk's section is the id `read` opens (heading slug, deduped; `lines:A-B` outside headings; fenced `#` opens nothing) and its heading path
- [x] 2.2 `chunk.py` section + headings from `sections.outline`; `search_chunks` gains `title`, `parent`, `heading`, `section`; `SCHEMA_VERSION` 3; `pending()` returns `Pending(cid, body, text)`
- [ ] 2.3 Chunk boundaries on `sections.outline` too (today `chunk.py` still splits on a fenced `#` line) — deferred

## 3. The related tier (tests first)

- [x] 3.1 Tests: related fills the page after text rows and is not counted; an identifier gets no related tier; other phrasings widen only the related tier; blank/repeated phrasings dropped; the reranker orders the related tier; a question about what a person owns finds the owned decisions
- [x] 3.2 `fuzzy.rank` (phrasing legs, graph leg, rerank), `graph_leg.rank`, `rerank.py` (bge-reranker-v2-m3, MPS when present), `Retrieval._text_page` wiring, `find(text: str | list[str])`
- [x] 3.3 Suite never loads the reranker: autouse stub of `rerank.score` in `tests/conftest.py`
- [x] 3.4 Take the rerank off the event loop: candidates on the loop, the model call in a joined thread; test that another verb completes during a slow rerank
- [x] 3.5 D6: the context header is embedded (Alex); D7: `related` entries carry `dir`
- [x] 3.6 No fill (and no rerank) when the exact rows already fill the page

## 4. Rows carry passages and neighbours (tests first)

- [x] 4.1 Test: a row's first passage names the section `read` opens; `related` names the parent project with `contained_in`
- [x] 4.2 `Passage`, `Neighbour` on `EntityRow`; `snippet` dropped from `find` rows; tool-list snapshot regenerated (7,935 → 7,978 B)
- [x] 4.3 Trim the page: a second passage only from another section, 160-char passages without leading headings, neighbours on the first ten rows (8,851 -> 7,415 B mean)
- [x] 4.4 `intro` routes and the `find` description name passages, related entities and the list form of `text` (tool list 8,294 B)

## 5. Models and assets

- [x] 5.1 `embed.py`: `BAAI/bge-m3` via `anyembed.LocalEmbedder` (1024-d, no query instruction)
- [x] 5.2 `scripts/prefetch_assets.py` bakes the reranker
- [x] 5.3 Shelf: `anyembed` v0.2.0 gains `LlamaCppEmbedder` and `EmbeddingCache` (local commit on `work/anyembed-llamacpp`, needs a tag); a2kay holds verbatim copies until then. `anyrerank` deferred
- [x] 5.5 Embedder: bge-m3 GGUF Q8_0 on llama.cpp; entities embedded first; embedding cache beside the index
- [ ] 5.4 Image build verified (Dockerfile gets a compiler for llama.cpp; the offline smoke loads both models — run locally, the image build is not) — deferred

## 6. Done

- [x] 6.1 `make check` green
- [x] 6.2 Re-record `docs/research/retrieval-eval-baseline.md` with the shipped pipeline
- [x] 6.3 `openspec validate find-fuzzy-tier --strict`; archive
